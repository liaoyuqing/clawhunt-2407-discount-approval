"""运行配置：可调项与凭据只从环境变量读取，不写入代码、仓库或日志。"""

from __future__ import annotations

import os
from dataclasses import dataclass

#: 本地开发的 SQLite 回退值；生产用 DATABASE_URL 指向 PostgreSQL 16。
DEFAULT_DATABASE_URL = "sqlite:///./sales_discount.db"
#: 单租户部署的默认组织标识（虚构值）。
DEFAULT_ORG_ID = "org-demo-001"


@dataclass(frozen=True)
class Settings:
    database_url: str
    org_id: str

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            database_url=os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
            org_id=os.environ.get("SALES_ORG_ID", DEFAULT_ORG_ID),
        )
