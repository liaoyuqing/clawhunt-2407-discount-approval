"""一条命令复现全部证据：pytest -> AC 实测脚本 -> 打印关键文件 sha256。

只依赖本地临时 SQLite 与内存 IAM：全程离线、不访问网络、不需要任何外部服务。
fresh clone 后执行本脚本即可重新生成 docs/checks 下的同类输出。

用法：python scripts/verify_all.py
"""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

#: 参与计算指纹的文件：核心判定规则、会话层、迁移与档位默认值所在模块。
FINGERPRINT_FILES = (
    "app/domain.py",
    "app/session.py",
    "app/service.py",
    "app/api.py",
    "app/repository.py",
    "migrations/versions/0001_sales_discount_tiers.py",
    "migrations/versions/0002_sdt_version.py",
)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def run(step: str, argv: list[str]) -> int:
    print(f"== {step} ==")
    # 只回显命令本身，不打印解释器绝对路径（避免把本机路径写进证据日志）。
    print("$ python " + " ".join(argv[1:]))
    completed = subprocess.run(argv, cwd=PROJECT_ROOT)
    print(f"{step} EXIT = {completed.returncode}")
    return completed.returncode


def main() -> int:
    print("# 复现命令：python scripts/verify_all.py（离线，无外部服务）")
    # 不在命令行再传 -q：pyproject 的 addopts 已含 -q，叠加会变成 -qq 而吞掉汇总行。
    status = run("pytest", [sys.executable, "-m", "pytest"])
    if status != 0:
        print("RESULT: FAILED（pytest 未通过）")
        return status
    status = run("ac_probe", [sys.executable, "scripts/ac_probe.py"])
    if status != 0:
        print("RESULT: FAILED（AC 实测脚本未通过）")
        return status

    print("== 关键文件 sha256 ==")
    for relative in FINGERPRINT_FILES:
        path = PROJECT_ROOT / relative
        print(f"sha256 {sha256_of(path)}  {relative}")

    # 默认档位表（需求给定的三档上限），与 app/domain.py 中的常量同源。
    sys.path.insert(0, str(PROJECT_ROOT))
    from app.domain import TierConfig  # noqa: PLC0415

    default = TierConfig()
    print(
        "tier_table default "
        f"rep_max_bps={default.rep_max_bps} "
        f"supervisor_max_bps={default.supervisor_max_bps} "
        f"site_manager_max_bps={default.site_manager_max_bps}"
    )
    print("RESULT: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())