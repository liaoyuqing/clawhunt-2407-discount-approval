"""S2-IAM（身份、角色与数据范围）端口及其内存实现。

路由逻辑只依赖 IamPort 协议；接入真实 IAM 时替换实现即可，判定代码不动。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Mapping, Protocol


@dataclass(frozen=True)
class IamUser:
    """身份模块返回的最小用户视图。"""

    user_id: str
    display_name: str
    role: str  # rep | supervisor | site_manager
    site_id: str
    on_leave: bool = False
    proxy_user_id: str | None = None


class IamPort(Protocol):
    """本服务需要的三个只读能力。"""

    def get_user(self, user_id: str) -> IamUser | None:
        """按 user_id 取用户；不存在返回 None。"""

    def direct_supervisor_of(self, user_id: str) -> str | None:
        """线索负责人在身份模块中的直属主管 user_id。"""

    def site_manager_of(self, site_id: str) -> str | None:
        """某 site 的会所负责人 user_id。"""


class MemoryIam:
    """内存实现，用于单元测试与本地联调；只读，不承载任何身份写操作。"""

    def __init__(
        self,
        users: Iterable[IamUser],
        supervisor_map: Mapping[str, str],
        site_manager_map: Mapping[str, str],
    ) -> None:
        self._users: dict[str, IamUser] = {u.user_id: u for u in users}
        self._supervisors: dict[str, str] = dict(supervisor_map)
        self._site_managers: dict[str, str] = dict(site_manager_map)

    def get_user(self, user_id: str) -> IamUser | None:
        return self._users.get(user_id)

    def direct_supervisor_of(self, user_id: str) -> str | None:
        return self._supervisors.get(user_id)

    def site_manager_of(self, site_id: str) -> str | None:
        return self._site_managers.get(site_id)

    def with_leave(self, user_id: str, proxy_user_id: str | None = None) -> "MemoryIam":
        """生成一份「某审批人请假」的新快照，proxy_user_id 为其设置的代理人。"""
        user = self._users.get(user_id)
        if user is None:
            raise KeyError(user_id)
        users = dict(self._users)
        users[user_id] = replace(user, on_leave=True, proxy_user_id=proxy_user_id)
        return MemoryIam(users.values(), self._supervisors, self._site_managers)

    def without_supervisor(self, user_id: str) -> "MemoryIam":
        """生成一份「身份模块里查不到该顾问直属主管」的新快照。"""
        supervisors = dict(self._supervisors)
        supervisors.pop(user_id, None)
        return MemoryIam(self._users.values(), supervisors, self._site_managers)

    def without_site_manager(self, site_id: str) -> "MemoryIam":
        """生成一份「该 site 未配置会所负责人」的新快照。"""
        site_managers = dict(self._site_managers)
        site_managers.pop(site_id, None)
        return MemoryIam(self._users.values(), self._supervisors, site_managers)
