"""接口层请求/响应模型（Pydantic v2）。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .domain import MAX_BPS_LIMIT


class TierLimits(BaseModel):
    """配置项的结构上限，供前端渲染输入框约束。"""

    max_bps: int = MAX_BPS_LIMIT


class SessionIn(BaseModel):
    """POST /api/session 请求体：仅演示用的登录入口。"""

    model_config = ConfigDict(extra="forbid")

    user_id: str = Field(min_length=1, max_length=64)


class SessionOut(BaseModel):
    """会话签发结果：token 为不透明随机串，token_type 固定为 opaque。"""

    user_id: str
    token: str
    token_type: Literal["opaque"] = "opaque"


class TierConfigIn(BaseModel):
    """PUT 请求体：单字段范围在这里先挡一次，交叉大小关系由领域层判定。"""

    model_config = ConfigDict(extra="forbid")

    site_id: str = Field(min_length=1, max_length=64)
    rep_max_bps: int = Field(ge=0, le=MAX_BPS_LIMIT)
    supervisor_max_bps: int = Field(ge=0, le=MAX_BPS_LIMIT)
    site_manager_max_bps: int = Field(ge=0, le=MAX_BPS_LIMIT)
    expected_version: int | None = Field(
        default=None,
        ge=0,
        description="乐观锁版本：与库中 version 不一致时返回 409 TIER_CONFIG_STALE；新建行传 0",
    )


class TierConfigOut(BaseModel):
    """GET/PUT 响应：实际生效档位 + 数据来源。"""

    site_id: str
    org_id: str
    rep_max_bps: int
    supervisor_max_bps: int
    site_manager_max_bps: int
    source: Literal["default", "table"]
    version: int = 0
    updated_at: str | None = None
    updated_by: str | None = None
    limits: TierLimits = Field(default_factory=TierLimits)


class TierSnapshot(BaseModel):
    """路由结果里附带本次判定采用的档位快照。"""

    rep_max_bps: int
    supervisor_max_bps: int
    site_manager_max_bps: int
    source: Literal["default", "table"]


class ApproverOut(BaseModel):
    user_id: str
    role: str
    role_label: str
    display_name: str
    acting_for: str | None = None


class RouteRequest(BaseModel):
    """路由判定请求：报价字段由计算引擎产出，本服务只判定。"""

    model_config = ConfigDict(extra="forbid")

    site_id: str = Field(min_length=1, max_length=64)
    lead_owner_id: str = Field(min_length=1, max_length=64)
    requester_id: str | None = Field(default=None, max_length=64)
    concession_bps: int = Field(ge=0, le=10000)
    below_floor: bool = False


class RouteOut(BaseModel):
    tier: str
    tier_label: str
    effective_tier: str
    effective_tier_label: str
    auto_approved: bool
    approver_chain: list[ApproverOut]
    route_reasons: list[str]
    tier_snapshot: TierSnapshot