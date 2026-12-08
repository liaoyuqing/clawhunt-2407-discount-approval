"""审批人请假时的代理人（proxy）规则：有代理用代理，无代理或被代理人也请假则上升一级。"""

from __future__ import annotations

from app.demo_iam import SITE_A, build_demo_iam
from app.domain import Quote, Requester, TierConfig, resolve_approval_route

DEFAULTS = TierConfig()


def resolve(iam, *, bps: int = 800, requester_id: str = "u-rep-01"):
    return resolve_approval_route(
        Quote(concession_bps=bps),
        Requester(user_id=requester_id, role="rep"),
        DEFAULTS,
        iam,
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )


def test_supervisor_on_leave_with_proxy_uses_proxy():
    """主管请假且设置了代理人：链上出现代理人，不出现主管本人。"""
    route = resolve(build_demo_iam().with_leave("u-sup-01", "u-rep-02"))
    chain = [item.user_id for item in route.approver_chain]
    assert chain == ["u-rep-02"]
    assert "u-sup-01" not in chain
    assert route.approver_chain[0].role == "supervisor"
    assert route.approver_chain[0].acting_for == "u-sup-01"
    assert any("请假，由代理人（顾问乙）代审" in reason for reason in route.route_reasons)


def test_supervisor_on_leave_without_proxy_escalates_to_site_manager():
    """主管请假且未设置代理人：上升一级到会所负责人。"""
    route = resolve(build_demo_iam().with_leave("u-sup-01"))
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]
    assert route.effective_tier == "site_manager"
    assert any("无代理人，上升一级" in reason for reason in route.route_reasons)
    assert any("上升一级至会所负责人" in reason for reason in route.route_reasons)


def test_proxy_also_on_leave_escalates_again_without_loop():
    """代理人也请假：继续上升一级，且不会在主管级与代理之间死循环。"""
    iam = build_demo_iam().with_leave("u-sup-01", "u-rep-02").with_leave("u-rep-02")
    route = resolve(iam)
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]
    assert route.effective_tier == "site_manager"
    assert any("代理人也请假，上升一级" in reason for reason in route.route_reasons)
    assert len(route.route_reasons) < 20
