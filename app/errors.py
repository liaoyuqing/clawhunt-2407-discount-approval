"""领域错误与 HTTP 状态映射。"""

from __future__ import annotations


class DomainError(Exception):
    """业务错误基类：携带稳定的 code 与 HTTP 状态码，由接口层统一映射为 JSON。"""

    default_status = 422
    default_code = "DOMAIN_ERROR"

    def __init__(self, message: str, code: str | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.status = status or self.default_status


class TierConfigInvalid(DomainError):
    """档位配置不满足 0 <= rep < supervisor < site_manager <= 5000。"""

    default_code = "TIER_CONFIG_INVALID_BOUNDS"


class DiscountExceedsMax(DomainError):
    """让利超过会所负责人权限，报价不允许提交。"""

    default_code = "QUOTE_DISCOUNT_EXCEEDS_MAX"


class QuoteConcessionInvalid(DomainError):
    """让利 bps 不在 0..10000 的合法区间。"""

    default_code = "QUOTE_CONCESSION_BPS_INVALID"


class NoApproverAvailable(DomainError):
    """跳过/请假上升后审批链为空，无法完成审批。"""

    default_code = "NO_APPROVER_AVAILABLE"


class Forbidden(DomainError):
    """提交人角色或数据范围不满足该操作。"""

    default_code = "FORBIDDEN_ROLE"
    default_status = 403


class ActorMissing(DomainError):
    """请求未携带会话 token（X-Session-Token）。"""

    default_code = "ACTOR_REQUIRED"
    default_status = 401


class ActorUnknown(DomainError):
    """会话 token 未知/失效，或 token 对应的用户在身份模块中不存在。"""

    default_code = "ACTOR_UNKNOWN"
    default_status = 401


class TierConfigStale(DomainError):
    """配置并发写入：expected_version 与库中版本不一致。"""

    default_code = "TIER_CONFIG_STALE"
    default_status = 409