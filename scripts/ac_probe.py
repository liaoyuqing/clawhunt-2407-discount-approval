"""逐条打印四条 AC 的实测值，供 docs/checks/ac-evidence.log 引用。

用法：python scripts/ac_probe.py
输出只包含虚构演示身份（u-rep-01 等），不含任何真实客户信息；
全程只读写临时 SQLite 库，不访问网络、不依赖外部服务。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402

from app.api import create_app  # noqa: E402
from app.demo_iam import SITE_A, build_demo_iam  # noqa: E402
from app.domain import Quote, Requester, TierConfig, resolve_approval_route  # noqa: E402
from tests.conftest import upgrade_database  # noqa: E402


def route(bps: int, *, below_floor: bool = False, requester: str = "u-rep-01", lead: str = "u-rep-01", iam=None):
    iam = iam or build_demo_iam()
    return resolve_approval_route(
        Quote(concession_bps=bps, below_floor=below_floor),
        Requester(user_id=requester, role=build_demo_iam().get_user(requester).role),
        TierConfig(),
        iam,
        lead_owner_id=lead,
        site_id=SITE_A,
    )


def main() -> int:
    print("== AC1 六个边界 bps ==")
    for bps in (500, 501, 1000, 1001, 1500, 1501):
        try:
            r = route(bps)
        except Exception as exc:  # noqa: BLE001
            print(f"AC1 bps={bps:>4} -> {type(exc).__name__} code={getattr(exc, 'code', '-')}")
            continue
        chain = [item.user_id for item in r.approver_chain]
        print(f"AC1 bps={bps:>4} -> tier={r.tier:<12} effective={r.effective_tier:<12} chain={chain} reasons={list(r.route_reasons)}")

    print("== AC2 低于底价 3% ==")
    r = route(300, below_floor=True)
    print(f"AC2 bps=300 below_floor=True -> tier={r.tier} chain={[i.user_id for i in r.approver_chain]} reasons={list(r.route_reasons)}")
    r = route(300, below_floor=False)
    print(f"AC2 对照 bps=300 below_floor=False -> tier={r.tier} auto={r.auto_approved} chain={[i.user_id for i in r.approver_chain]}")

    print("== AC3 主管为自己名下线索提交 ==")
    r = route(800, requester="u-sup-01", lead="u-sup-01")
    print(f"AC3 requester=u-sup-01 lead_owner=u-sup-01 -> tier={r.tier} effective={r.effective_tier} chain={[i.user_id for i in r.approver_chain]} reasons={list(r.route_reasons)}")

    print("== 审批人请假：有代理 / 无代理 / 代理也请假 ==")
    r = route(800, iam=build_demo_iam().with_leave("u-sup-01", "u-rep-02"))
    print(f"LEAVE 主管请假+代理 u-rep-02 -> chain={[i.user_id for i in r.approver_chain]} reasons={list(r.route_reasons)}")
    r = route(800, iam=build_demo_iam().with_leave("u-sup-01"))
    print(f"LEAVE 主管请假无代理 -> chain={[i.user_id for i in r.approver_chain]} effective={r.effective_tier} reasons={list(r.route_reasons)}")
    r = route(800, iam=build_demo_iam().with_leave("u-sup-01", "u-rep-02").with_leave("u-rep-02"))
    print(f"LEAVE 主管与代理均请假 -> chain={[i.user_id for i in r.approver_chain]} effective={r.effective_tier} reasons={list(r.route_reasons)}")

    print("== 身份来自会话 token（不再信任身份头） ==")
    workdir = Path(tempfile.mkdtemp())
    url = "sqlite:///" + (workdir / "probe.db").as_posix()
    upgrade_database(url)
    app = create_app(iam=build_demo_iam(), database_url=url)
    with TestClient(app) as client:
        anonymous = client.get("/api/sales/discount-tiers", params={"site_id": SITE_A})
        print(f"AUTH 无 token -> HTTP {anonymous.status_code} code={anonymous.json().get('code', '-')}")
        forged = client.get(
            "/api/sales/discount-tiers",
            params={"site_id": SITE_A},
            headers={"X-Session-Token": "forged-token"},
        )
        print(f"AUTH 伪造 token -> HTTP {forged.status_code} code={forged.json().get('code', '-')}")

        token = client.post("/api/session", json={"user_id": "u-sm-01"}).json()["token"]
        headers = {"X-Session-Token": token}
        print(f"AUTH 签发 token -> 长度 {len(token)} 字符（随机不透明串，不回显内容）")

        print("== AC4 配置越界 PUT ==")
        for rep, sup, sm in ((1000, 1000, 1500), (1000, 900, 1500), (500, 1500, 1400)):
            response = client.put(
                "/api/sales/discount-tiers",
                json={"site_id": SITE_A, "rep_max_bps": rep, "supervisor_max_bps": sup, "site_manager_max_bps": sm},
                headers=headers,
            )
            body = response.json()
            print(
                f"AC4 rep={rep} supervisor={sup} site_manager={sm} -> HTTP {response.status_code} "
                f"code={body.get('code', '-')}"
            )
        ok = client.put(
            "/api/sales/discount-tiers",
            json={
                "site_id": SITE_A,
                "rep_max_bps": 600,
                "supervisor_max_bps": 1100,
                "site_manager_max_bps": 1600,
                "expected_version": 0,
            },
            headers=headers,
        )
        print(f"AC4 合法配置 600/1100/1600 -> HTTP {ok.status_code} version={ok.json().get('version')} source={ok.json().get('source')}")

        print("== 并发版本保护 ==")
        second = client.put(
            "/api/sales/discount-tiers",
            json={
                "site_id": SITE_A,
                "rep_max_bps": 650,
                "supervisor_max_bps": 1150,
                "site_manager_max_bps": 1650,
                "expected_version": 1,
            },
            headers=headers,
        )
        print(f"CONC 600/1100/1600 基础上再改（expected_version=1）-> HTTP {second.status_code} version={second.json().get('version')}")
        stale = client.put(
            "/api/sales/discount-tiers",
            json={
                "site_id": SITE_A,
                "rep_max_bps": 700,
                "supervisor_max_bps": 1200,
                "site_manager_max_bps": 1700,
                "expected_version": 1,
            },
            headers=headers,
        )
        print(f"CONC 旧版本重放（expected_version=1）-> HTTP {stale.status_code} code={stale.json().get('code', '-')}")

    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
