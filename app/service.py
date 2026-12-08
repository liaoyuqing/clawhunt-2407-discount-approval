"""应用服务层：把接口入参、档位配置与领域判定串起来（不含 HTTP 细节）。"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from .domain import (
    ROLE_LABELS,
    ROLE_SITE_MANAGER,
    Quote,
    Requester,
    Route,
    TierConfig,
    resolve_approval_route,
)
from .errors import ActorUnknown, Forbidden
from .iam import IamPort, IamUser
from .models import SalesDiscountTier
from .repository import get_active_tier, upsert_tier
from .schemas import ApproverOut, RouteOut, TierConfigOut, TierSnapshot


def require_actor(iam: IamPort, actor_id: str) -> IamUser:
    """按已认证会话里的 user_id 取身份；不存在即 401。"""
    user = iam.get_user(actor_id)
    if user is None:
        raise ActorUnknown(f"会话身份 {actor_id} 在身份模块中不存在")
    return user


@dataclass(frozen=True)
class EffectiveTiers:
    """某 site 实际生效的档位：有配置行用表里的，否则回退默认值。"""

    tiers: TierConfig
    source: str
    row: SalesDiscountTier | None


def effective_tiers(session: Session, org_id: str, site_id: str) -> EffectiveTiers:
    row = get_active_tier(session, org_id, site_id)
    if row is None:
        return EffectiveTiers(TierConfig(), "default", None)
    tiers = TierConfig(row.rep_max_bps, row.supervisor_max_bps, row.site_manager_max_bps)
    return EffectiveTiers(tiers, "table", row)


def config_view(site_id: str, org_id: str, eff: EffectiveTiers) -> TierConfigOut:
    row = eff.row
    return TierConfigOut(
        site_id=site_id,
        org_id=org_id,
        rep_max_bps=eff.tiers.rep_max_bps,
        supervisor_max_bps=eff.tiers.supervisor_max_bps,
        site_manager_max_bps=eff.tiers.site_manager_max_bps,
        source=eff.source,  # type: ignore[arg-type]
        version=row.version if row is not None else 0,
        updated_at=row.updated_at.isoformat() if row is not None and row.updated_at else None,
        updated_by=row.updated_by if row is not None else None,
    )


def get_config(session: Session, iam: IamPort, org_id: str, site_id: str, actor_id: str) -> TierConfigOut:
    require_actor(iam, actor_id)
    return config_view(site_id, org_id, effective_tiers(session, org_id, site_id))


def update_config(
    session: Session,
    iam: IamPort,
    org_id: str,
    site_id: str,
    values: dict[str, int],
    actor_id: str,
    *,
    expected_version: int | None = None,
) -> TierConfigOut:
    """仅该 site 的会所负责人可改；先过角色与数据范围，再校验三档大小关系。"""
    actor = require_actor(iam, actor_id)
    site_manager_id = iam.site_manager_of(site_id)
    if actor.role != ROLE_SITE_MANAGER or site_manager_id != actor.user_id:
        role_label = ROLE_LABELS.get(actor.role, actor.role)
        raise Forbidden(f"仅该 site 的会所负责人可修改档位配置（{actor.display_name} 的角色为{role_label}）")
    tiers = TierConfig(
        values["rep_max_bps"],
        values["supervisor_max_bps"],
        values["site_manager_max_bps"],
    )
    tiers.validate()
    row = upsert_tier(
        session,
        org_id=org_id,
        site_id=site_id,
        values=values,
        actor_id=actor_id,
        expected_version=expected_version,
    )
    return config_view(site_id, org_id, EffectiveTiers(tiers, "table", row))


def route_view(route: Route, eff: EffectiveTiers) -> RouteOut:
    return RouteOut(
        tier=route.tier,
        tier_label=ROLE_LABELS[route.tier],
        effective_tier=route.effective_tier,
        effective_tier_label=ROLE_LABELS[route.effective_tier],
        auto_approved=route.auto_approved,
        approver_chain=[ApproverOut(**approver.__dict__) for approver in route.approver_chain],
        route_reasons=list(route.route_reasons),
        tier_snapshot=TierSnapshot(
            rep_max_bps=eff.tiers.rep_max_bps,
            supervisor_max_bps=eff.tiers.supervisor_max_bps,
            site_manager_max_bps=eff.tiers.site_manager_max_bps,
            source=eff.source,  # type: ignore[arg-type]
        ),
    )


def resolve_route(
    session: Session,
    iam: IamPort,
    org_id: str,
    *,
    site_id: str,
    lead_owner_id: str,
    requester_id: str,
    concession_bps: int,
    below_floor: bool,
) -> RouteOut:
    requester = require_actor(iam, requester_id)
    eff = effective_tiers(session, org_id, site_id)
    route = resolve_approval_route(
        Quote(concession_bps=concession_bps, below_floor=below_floor),
        Requester(user_id=requester.user_id, role=requester.role),
        eff.tiers,
        iam,
        lead_owner_id=lead_owner_id,
        site_id=site_id,
    )
    return route_view(route, eff)