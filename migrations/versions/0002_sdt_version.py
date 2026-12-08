"""add version column for optimistic locking

Revision ID: 0002_sdt_version
Revises: 0001_sdt
Create Date: 2026-12-08

新增 sales_discount_tiers.version：PUT 配置时的乐观锁版本号。
存量行统一回填为 1，之后每次成功更新 +1。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_sdt_version"
down_revision = "0001_sdt"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sales_discount_tiers",
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    with op.batch_alter_table("sales_discount_tiers") as batch_op:
        batch_op.drop_column("version")
