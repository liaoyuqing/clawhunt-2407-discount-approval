"""create table sales_discount_tiers with tier bounds

Revision ID: 0001_sdt
Revises:
Create Date: 2026-12-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_sdt"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sales_discount_tiers",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=False),
        sa.Column("rep_max_bps", sa.Integer(), nullable=False),
        sa.Column("supervisor_max_bps", sa.Integer(), nullable=False),
        sa.Column("site_manager_max_bps", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_by", sa.String(length=64), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("org_id", "site_id", name="uq_sales_discount_tiers_org_site"),
        sa.CheckConstraint("rep_max_bps >= 0", name="ck_sdt_rep_min"),
        sa.CheckConstraint("rep_max_bps < supervisor_max_bps", name="ck_sdt_rep_lt_supervisor"),
        sa.CheckConstraint(
            "supervisor_max_bps < site_manager_max_bps",
            name="ck_sdt_supervisor_lt_site_manager",
        ),
        sa.CheckConstraint("site_manager_max_bps <= 5000", name="ck_sdt_site_manager_max"),
    )


def downgrade() -> None:
    op.drop_table("sales_discount_tiers")
