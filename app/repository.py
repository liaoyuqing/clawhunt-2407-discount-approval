"""sales_discount_tiers 的读写封装。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .errors import TierConfigStale
from .models import SalesDiscountTier, utc_now


def get_active_tier(session: Session, org_id: str, site_id: str) -> SalesDiscountTier | None:
    """取未软删除的那一行；没有则返回 None，由调用方回退到默认档位。"""
    stmt = select(SalesDiscountTier).where(
        SalesDiscountTier.org_id == org_id,
        SalesDiscountTier.site_id == site_id,
        SalesDiscountTier.deleted_at.is_(None),
    )
    return session.scalars(stmt).first()


def upsert_tier(
    session: Session,
    *,
    org_id: str,
    site_id: str,
    values: dict[str, int],
    actor_id: str,
    expected_version: int | None = None,
) -> SalesDiscountTier:
    """按 (org_id, site_id) 新增或更新一行并提交。

    expected_version 为乐观锁：新建行时传 0 或 None；更新时须与库中 version 相等，
    否则抛 TierConfigStale（HTTP 409）。成功更新后 version +1。
    """
    row = get_active_tier(session, org_id, site_id)
    if row is None:
        if expected_version not in (None, 0):
            raise TierConfigStale(
                f"该 site 尚无档位配置行，expected_version 应为 0（收到 {expected_version}）"
            )
        row = SalesDiscountTier(
            org_id=org_id,
            site_id=site_id,
            created_by=actor_id,
            updated_by=actor_id,
            version=1,
            **values,
        )
        session.add(row)
    else:
        if expected_version is not None and expected_version != row.version:
            raise TierConfigStale(
                f"档位配置已被并发修改（当前 version={row.version}，请求 expected_version={expected_version}），"
                "请重新读取后再提交"
            )
        for field, value in values.items():
            setattr(row, field, value)
        row.version = row.version + 1
        row.updated_by = actor_id
        row.updated_at = utc_now()
    session.commit()
    session.refresh(row)
    return row


def count_rows(session: Session) -> int:
    """测试与运维用：当前行数（含软删除）。"""
    return int(session.scalar(select(func.count()).select_from(SalesDiscountTier)) or 0)