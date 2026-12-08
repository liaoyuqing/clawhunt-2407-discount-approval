"""折扣三档权限判定与审批路由的核心逻辑。

本模块是纯函数实现：只使用入参（报价、提交人、档位配置、IAM 端口），
不做数据库读写、不做网络调用、不计算任何金额。让利 bps 与 below_floor
均由报价计算引擎给出，本服务只做判定与路由。
"""

from __future__ import annotations

from dataclasses import dataclass

from .errors import (
    DiscountExceedsMax,
    NoApproverAvailable,
    QuoteConcessionInvalid,
    TierConfigInvalid,
)
from .iam import IamPort

ROLE_REP = "rep"
ROLE_SUPERVISOR = "supervisor"
ROLE_SITE_MANAGER = "site_manager"

ROLE_LABELS: dict[str, str] = {
    ROLE_REP: "招商顾问",
    ROLE_SUPERVISOR: "招商主管",
    ROLE_SITE_MANAGER: "会所负责人",
}

#: 审批层级由低到高；rep 档不需要审批，不在此列。
APPROVAL_LEVELS: tuple[str, ...] = (ROLE_SUPERVISOR, ROLE_SITE_MANAGER)

#: 配置上限：任何一档都不得超过 50%。
MAX_BPS_LIMIT = 5000

#: 需求给定的默认档位：顾问 5%、主管 10%、会所负责人 15%。
DEFAULT_REP_MAX_BPS = 500
DEFAULT_SUPERVISOR_MAX_BPS = 1000
DEFAULT_SITE_MANAGER_MAX_BPS = 1500


def bps_to_percent(bps: int) -> str:
    """把 bps 渲染成百分比文本，供中文说明使用：300 -> 3.00%。"""
    return f"{bps / 100:.2f}%"


@dataclass(frozen=True)
class TierConfig:
    """档位配置（sales_discount_tiers 一行的业务视图）。"""

    rep_max_bps: int = DEFAULT_REP_MAX_BPS
    supervisor_max_bps: int = DEFAULT_SUPERVISOR_MAX_BPS
    site_manager_max_bps: int = DEFAULT_SITE_MANAGER_MAX_BPS

    def validate(self) -> None:
        """校验 0 <= rep < supervisor < site_manager <= 5000，不满足抛 TierConfigInvalid。"""
        pairs = (
            ("rep_max_bps", self.rep_max_bps),
            ("supervisor_max_bps", self.supervisor_max_bps),
            ("site_manager_max_bps", self.site_manager_max_bps),
        )
        for name, value in pairs:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TierConfigInvalid(f"{name} 必须为整数（收到 {value!r}）")
            if value < 0:
                raise TierConfigInvalid(f"{name} 不能为负数（收到 {value}）")
        rep = self.rep_max_bps
        sup = self.supervisor_max_bps
        sm = self.site_manager_max_bps
        if rep >= sup:
            raise TierConfigInvalid(
                f"rep_max_bps 必须小于 supervisor_max_bps（收到 rep={rep}、supervisor={sup}）"
            )
        if sup >= sm:
            raise TierConfigInvalid(
                f"supervisor_max_bps 必须小于 site_manager_max_bps（收到 supervisor={sup}、site_manager={sm}）"
            )
        if sm > MAX_BPS_LIMIT:
            raise TierConfigInvalid(f"site_manager_max_bps 不能超过 {MAX_BPS_LIMIT}（收到 {sm}）")

    def tier_of(self, concession_bps: int) -> str:
        """仅按让利 bps 判定档位；超过会所负责人权限时抛 DiscountExceedsMax。"""
        if concession_bps <= self.rep_max_bps:
            return ROLE_REP
        if concession_bps <= self.supervisor_max_bps:
            return ROLE_SUPERVISOR
        if concession_bps <= self.site_manager_max_bps:
            return ROLE_SITE_MANAGER
        raise DiscountExceedsMax(
            f"让利 {bps_to_percent(concession_bps)} 超过会所负责人权限 "
            f"{bps_to_percent(self.site_manager_max_bps)}，不允许提交"
        )


@dataclass(frozen=True)
class Quote:
    """报价判定输入：让利 bps 与是否低于底价，均由计算引擎给出。"""

    concession_bps: int
    below_floor: bool = False


@dataclass(frozen=True)
class Requester:
    """提交人：user_id 与在身份模块中的角色。"""

    user_id: str
    role: str


@dataclass(frozen=True)
class Approver:
    """审批链上的一级审批人；acting_for 非空表示其代请假的原审批人审批。"""

    user_id: str
    role: str
    role_label: str
    display_name: str
    acting_for: str | None = None


@dataclass(frozen=True)
class Route:
    """路由结果。

    tier 为让利档位（由 bps 与 below_floor 决定）；effective_tier 为跳过/请假上升后
    实际最高审批层级，二者在无跳过时相同。
    """

    tier: str
    effective_tier: str
    auto_approved: bool
    approver_chain: tuple[Approver, ...]
    route_reasons: tuple[str, ...]


def _check_concession(concession_bps: int) -> int:
    if isinstance(concession_bps, bool) or not isinstance(concession_bps, int):
        raise QuoteConcessionInvalid(f"concession_bps 必须为整数（收到 {concession_bps!r}）")
    if concession_bps < 0 or concession_bps > 10000:
        raise QuoteConcessionInvalid(
            f"concession_bps 必须在 0..10000 之间（收到 {concession_bps}）"
        )
    return concession_bps


def _classify(concession_bps: int, below_floor: bool, tiers: TierConfig) -> tuple[str, list[str]]:
    """判定 tier 并生成中文判定说明。

    判定顺序与需求原文对齐：
      1) 硬门禁：让利 > site_manager_max_bps 时 tier_of 抛 DiscountExceedsMax，先于档位与底价判定；
      2) below_floor=true → 一律会所负责人（原文「≤ site_manager_max_bps 或 below_floor=true」）；
      3) 未低于底价时才按 bps 落档，顾问权限内（bps ≤ rep_max_bps）自动通过。
    """
    # 1) 硬门禁在前：超过会所负责人上限的报价不允许提交，不产生审批链。
    tiers.tier_of(concession_bps)
    pct = bps_to_percent(concession_bps)
    rep_max = tiers.rep_max_bps
    supervisor_max = tiers.supervisor_max_bps
    site_manager_max = tiers.site_manager_max_bps
    reasons: list[str] = []

    # 2) below_floor 优先于档位判定：低于底价一律上升到会所负责人，
    #    即使让利仍在顾问权限内（AC2 的 300 bps 用例即验证这条路径）。
    if below_floor:
        if concession_bps <= rep_max:
            reasons.append(
                f"让利 {pct}，未超出顾问权限 {bps_to_percent(rep_max)}，但报价低于底价"
            )
        elif concession_bps <= supervisor_max:
            reasons.append(f"让利 {pct}，超出顾问权限 {bps_to_percent(rep_max)}")
            reasons.append(f"未超出主管权限 {bps_to_percent(supervisor_max)}")
        else:
            reasons.append(f"让利 {pct}，超出主管权限 {bps_to_percent(supervisor_max)}")
            reasons.append(f"未超出会所负责人权限 {bps_to_percent(site_manager_max)}")
        reasons.append("报价低于底价（below_floor=true），须会所负责人审批")
        return ROLE_SITE_MANAGER, reasons

    # 3) 只有「让利 ≤ 顾问上限 且 未低于底价」才自动通过。
    if concession_bps <= rep_max:
        reasons.append(f"让利 {pct}，未超出顾问权限 {bps_to_percent(rep_max)}")
        reasons.append("未低于底价")
        reasons.append("顾问权限内，自动通过并记录")
        return ROLE_REP, reasons
    if concession_bps <= supervisor_max:
        reasons.append(f"让利 {pct}，超出顾问权限 {bps_to_percent(rep_max)}")
        reasons.append(f"未超出主管权限 {bps_to_percent(supervisor_max)}")
        return ROLE_SUPERVISOR, reasons
    reasons.append(f"让利 {pct}，超出主管权限 {bps_to_percent(supervisor_max)}")
    reasons.append(f"未超出会所负责人权限 {bps_to_percent(site_manager_max)}")
    return ROLE_SITE_MANAGER, reasons


def _level_approver(level: str, lead_owner_id: str, site_id: str, iam: IamPort):
    """取某层级的审批人：主管取线索负责人的直属主管，会所负责人取 site 的 site_manager。"""
    if level == ROLE_SUPERVISOR:
        user_id = iam.direct_supervisor_of(lead_owner_id)
    else:
        user_id = iam.site_manager_of(site_id)
    if not user_id:
        return None
    return iam.get_user(user_id)


def _escalate(pending: list[str], index: int, level: str, reasons: list[str]) -> None:
    """上升一级：把 level 的上一级插到其后（已在待审批链中则不重复插）。"""
    position = APPROVAL_LEVELS.index(level)
    if position + 1 >= len(APPROVAL_LEVELS):
        return
    upper = APPROVAL_LEVELS[position + 1]
    if upper in pending[index + 1:]:
        return
    pending.insert(index + 1, upper)
    reasons.append(f"上升一级至{ROLE_LABELS[upper]}")


def _build_chain(
    tier: str,
    requester: Requester,
    lead_owner_id: str,
    site_id: str,
    iam: IamPort,
    reasons: list[str],
) -> tuple[list[Approver], str]:
    """按档位生成审批链，逐级处理「提交人自审跳过」「请假代理」「请假上升」。"""
    if tier == ROLE_SUPERVISOR:
        pending: list[str] = [ROLE_SUPERVISOR]
    else:
        pending = [ROLE_SUPERVISOR, ROLE_SITE_MANAGER]

    chain: list[Approver] = []
    index = 0
    while index < len(pending):
        level = pending[index]
        user = _level_approver(level, lead_owner_id, site_id, iam)
        label = ROLE_LABELS[level]
        if user is None:
            reasons.append(f"身份模块未返回{label}，跳过该级")
            _escalate(pending, index, level, reasons)
            index += 1
            continue
        if user.user_id == requester.user_id:
            reasons.append(
                f"提交人即{label}（{user.display_name}），跳过该级（不能自己审批自己）"
            )
            _escalate(pending, index, level, reasons)
            index += 1
            continue
        if user.on_leave:
            delegate = iam.get_user(user.delegate_id) if user.delegate_id else None
            if delegate is not None and delegate.user_id != requester.user_id:
                chain.append(
                    Approver(
                        user_id=delegate.user_id,
                        role=level,
                        role_label=label,
                        display_name=delegate.display_name,
                        acting_for=user.user_id,
                    )
                )
                reasons.append(
                    f"{label}（{user.display_name}）请假，由代理人{delegate.display_name}审批"
                )
                index += 1
                continue
            reasons.append(f"{label}（{user.display_name}）请假且无可用代理人，跳过该级")
            _escalate(pending, index, level, reasons)
            index += 1
            continue
        # 正常情况下审批人身份就是该层级；若身份模块里此人角色更高（例如线索负责人
        # 本人就是主管，其直属主管是 site_manager），按真实角色上报，避免链路末级
        # 角色与实际审批人不符。
        actual_role = user.role if user.role in APPROVAL_LEVELS else level
        chain.append(
            Approver(
                user_id=user.user_id,
                role=actual_role,
                role_label=ROLE_LABELS[actual_role],
                display_name=user.display_name,
            )
        )
        reasons.append(
            f"第{len(chain)}级审批人：{ROLE_LABELS[actual_role]}（{user.display_name}）"
        )
        index += 1

    # 同一人不应在审批链上出现两次（例如主管同时被配成会所负责人）。
    deduped: list[Approver] = []
    seen: set[str] = set()
    for approver in chain:
        if approver.user_id in seen:
            reasons.append(
                f"{approver.role_label}（{approver.display_name}）已在审批链中，去重"
            )
            continue
        seen.add(approver.user_id)
        deduped.append(approver)
    effective_tier = deduped[-1].role if deduped else tier
    return deduped, effective_tier


def resolve_approval_route(
    quote: Quote,
    requester: Requester,
    tiers: TierConfig,
    iam: IamPort,
    *,
    lead_owner_id: str,
    site_id: str,
) -> Route:
    """判定让利档位并给出审批链。

    让利超过 site_manager_max_bps 时抛 DiscountExceedsMax（不允许提交，不产生审批链）；
    跳过与请假上升后审批链为空时抛 NoApproverAvailable。
    """
    tiers.validate()
    if requester.role not in ROLE_LABELS:
        raise QuoteConcessionInvalid(f"未知的提交人角色 {requester.role!r}")
    concession = _check_concession(quote.concession_bps)
    # 超上限是硬门禁：先判上限（tier_of 内），再判档位与底价。
    tier, reasons = _classify(concession, quote.below_floor, tiers)

    if tier == ROLE_REP:
        return Route(
            tier=ROLE_REP,
            effective_tier=ROLE_REP,
            auto_approved=True,
            approver_chain=(),
            route_reasons=tuple(reasons),
        )

    chain, effective_tier = _build_chain(tier, requester, lead_owner_id, site_id, iam, reasons)
    if not chain:
        raise NoApproverAvailable("跳过提交人与请假等级后审批链为空，需人工指派审批人")
    return Route(
        tier=tier,
        effective_tier=effective_tier,
        auto_approved=False,
        approver_chain=tuple(chain),
        route_reasons=tuple(reasons),
    )