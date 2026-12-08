"""档位配置表模型：每个 site 一行，含统一审计列与软删除。"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """所有业务表的声明基类。"""


class SalesDiscountTier(Base):
    """sales_discount_tiers：site 维度的三档让利权限。"""

    __tablename__ = "sales_discount_tiers"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    org_id: Mapped[str] = mapped_column(String(64), nullable=False)
    site_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rep_max_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    supervisor_max_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    site_manager_max_bps: Mapped[int] = mapped_column(Integer, nullable=False)
    #: 乐观锁版本：每次成功更新 +1，PUT 可用 expected_version 做并发保护。
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        UniqueConstraint("org_id", "site_id", name="uq_sales_discount_tiers_org_site"),
        CheckConstraint("rep_max_bps >= 0", name="ck_sdt_rep_min"),
        CheckConstraint("rep_max_bps < supervisor_max_bps", name="ck_sdt_rep_lt_supervisor"),
        CheckConstraint(
            "supervisor_max_bps < site_manager_max_bps", name="ck_sdt_supervisor_lt_site_manager"
        ),
        CheckConstraint("site_manager_max_bps <= 5000", name="ck_sdt_site_manager_max"),
    )

    def as_tier_values(self) -> dict[str, int]:
        return {
            "rep_max_bps": self.rep_max_bps,
            "supervisor_max_bps": self.supervisor_max_bps,
            "site_manager_max_bps": self.site_manager_max_bps,
        }