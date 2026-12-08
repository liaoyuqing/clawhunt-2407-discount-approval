"""审批人请假/代理与身份模块缺数据时的落链规则。"""

from __future__ import annotations

import pytest

from app.demo_iam import SITE_A, build_demo_iam
from app.domain import Quote, Requester, TierConfig, resolve_approval_route
from app.errors import NoApproverAvailable

DEFAULTS = TierConfig()


def resolve(iam, *, bps: int = 800, requester=("u-rep-01", "rep"), lead_owner_id: str = "u-rep-01"):
    return resolve_approval_route(
        Quote(concession_bps=bps),
        Requester(user_id=requester[0], role=requester[1]),
        DEFAULTS,
        iam,
        lead_owner_id=lead_owner_id,
        site_id=SITE_A,
    )


def test_supervisor_on_leave_uses_delegate():
    route = resolve(build_demo_iam().with_leave("u-sup-01", "u-rep-02"))
    assert [item.user_id for item in route.approver_chain] == ["u-rep-02"]
    assert route.approver_chain[0].role == "supervisor"
    assert route.approver_chain[0].acting_for == "u-sup-01"
    assert any("代理人" in reason for reason in route.route_reasons)


def test_supervisor_on_leave_without_delegate_escalates():
    route = resolve(build_demo_iam().with_leave("u-sup-01"))
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]
    assert route.effective_tier == "site_manager"
    assert any("无可用代理人" in reason for reason in route.route_reasons)


def test_delegate_equal_to_requester_falls_back_to_escalation():
    """代理人恰好是提交人时不能自审，按无代理处理并上升一级。"""
    route = resolve(build_demo_iam().with_leave("u-sup-01", "u-rep-01"))
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]


def test_site_manager_on_leave_without_delegate_drops_that_level():
    route = resolve(build_demo_iam().with_leave("u-sm-01"), bps=1500)
    assert [item.user_id for item in route.approver_chain] == ["u-sup-01"]
    assert route.effective_tier == "supervisor"


def test_missing_supervisor_in_identity_module_skips_level():
    route = resolve(build_demo_iam().without_supervisor("u-rep-01"))
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]
    assert any("身份模块未返回" in reason for reason in route.route_reasons)


def test_missing_site_manager_degrades_to_existing_level():
    route = resolve(build_demo_iam().without_site_manager(SITE_A), bps=1500)
    assert [item.user_id for item in route.approver_chain] == ["u-sup-01"]
    assert route.effective_tier == "supervisor"


def test_empty_chain_raises_no_approver_available():
    """主管提交、主管级跳过上升后连会所负责人也查不到：链为空，必须报错而不是放行。"""
    iam = build_demo_iam().without_site_manager(SITE_A)
    with pytest.raises(NoApproverAvailable) as excinfo:
        resolve(iam, bps=800, requester=("u-sup-01", "supervisor"))
    assert excinfo.value.code == "NO_APPROVER_AVAILABLE"
    assert excinfo.value.status == 422
