"""最小会话层（演示实现）：用服务端签发的随机 token 取代客户端自报身份。

生产环境应由平台统一登录 / S2-IAM 签发并校验会话，本文件只为演示与测试提供一个
「不可枚举、服务端可反查」的身份载体，使接口层不再直接信任任何身份请求头。

- POST /api/session 用 user_id 换取 token（仅演示，生产由统一登录替代）；
- 后续请求用 X-Session-Token 头携带 token，服务端内存表反查 user_id；
- 缺失 token -> 401 ACTOR_REQUIRED；伪造/失效 token -> 401 ACTOR_UNKNOWN；
- X-Actor-Id 只作为「与已认证会话身份不一致时 403」的对照，不再作为身份来源。
"""

from __future__ import annotations

import secrets

from .errors import ActorMissing, ActorUnknown

SESSION_HEADER = "X-Session-Token"
"""携带会话 token 的请求头名。"""

_TOKEN_BYTES = 24
"""token 的随机字节数：token_urlsafe(24) 约 32 个字符，不可枚举。"""


class SessionStore:
    """进程内 token -> user_id 表（演示实现；生产替换为统一会话服务）。"""

    def __init__(self) -> None:
        self._sessions: dict[str, str] = {}

    def issue(self, user_id: str) -> str:
        """为 user_id 签发一个不透明随机 token。"""
        token = secrets.token_urlsafe(_TOKEN_BYTES)
        self._sessions[token] = user_id
        return token

    def resolve(self, token: str | None) -> str:
        """把 token 换成 user_id；缺失与未知分别抛 401。"""
        if not token:
            raise ActorMissing(f"缺少 {SESSION_HEADER} 请求头（先调用 POST /api/session 换取 token）")
        user_id = self._sessions.get(token)
        if user_id is None:
            raise ActorUnknown(f"{SESSION_HEADER} 无效或已过期，请重新登录")
        return user_id

    def revoke(self, token: str) -> None:
        self._sessions.pop(token, None)

    def __len__(self) -> int:
        return len(self._sessions)
