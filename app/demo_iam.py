"""虚构的 S2-IAM 演示数据：两个 site、六个用户，仅用于本地运行与测试。

接入真实 IAM 时替换 build_demo_iam()，判定与路由代码不变。
"""

from __future__ import annotations

from .iam import IamUser, MemoryIam

ORG_ID = "org-demo-001"
SITE_A = "site-hz-01"
SITE_B = "site-hz-02"


def build_demo_iam() -> MemoryIam:
    users = [
        IamUser("u-rep-01", "顾问甲", "rep", SITE_A),
        IamUser("u-rep-02", "顾问乙", "rep", SITE_A),
        IamUser("u-sup-01", "主管甲", "supervisor", SITE_A),
        IamUser("u-sup-02", "主管乙", "supervisor", SITE_B),
        IamUser("u-sm-01", "会所负责人甲", "site_manager", SITE_A),
        IamUser("u-sm-02", "会所负责人乙", "site_manager", SITE_B),
    ]
    # 顾问的直属主管；主管的直属主管是该 site 的会所负责人。
    supervisor_map = {
        "u-rep-01": "u-sup-01",
        "u-rep-02": "u-sup-01",
        "u-sup-01": "u-sm-01",
        "u-sup-02": "u-sm-02",
    }
    site_manager_map = {SITE_A: "u-sm-01", SITE_B: "u-sm-02"}
    return MemoryIam(users, supervisor_map, site_manager_map)
