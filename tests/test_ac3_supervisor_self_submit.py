"""AC3：主管为自己名下线索提交时跳过主管级，直接到会所负责人。"""

from __future__ import annotations

from app.demo_iam import SITE_A, build_demo_iam
from app.domain import Quote, Requester, TierConfig, resolve_approval_route

from .conftest import post_route

DEFAULTS = TierConfig()


def test_supervisor_submitting_for_team_lead_skips_supervisor_level():
    """主管替自己名下顾问的线索提交：主管级审批人就是他本人，必须跳过。"""
    route = resolve_approval_route(
        Quote(concession_bps=800),
        Requester(user_id="u-sup-01", role="supervisor"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )
    assert route.tier == "supervisor"
    assert route.effective_tier == "site_manager"
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]
    assert [item.role for item in route.approver_chain] == ["site_manager"]
    assert any("跳过该级" in reason for reason in route.route_reasons)
    assert any("上升一级" in reason for reason in route.route_reasons)


def test_supervisor_is_lead_owner_also_skips_supervisor_level():
    """线索负责人本人就是该主管时同样跳过，链路只剩会所负责人。"""
    route = resolve_approval_route(
        Quote(concession_bps=800),
        Requester(user_id="u-sup-01", role="supervisor"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-sup-01",
        site_id=SITE_A,
    )
    assert [item.user_id for item in route.approver_chain] == ["u-sm-01"]
    assert route.effective_tier == "site_manager"


def test_site_manager_self_submit_drops_own_level():
    """对称场景：会所负责人自己提交 15% 报价时，其本级也被跳过。"""
    route = resolve_approval_route(
        Quote(concession_bps=1500),
        Requester(user_id="u-sm-01", role="site_manager"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )
    assert [item.user_id for item in route.approver_chain] == ["u-sup-01"]
    assert route.effective_tier == "supervisor"


def test_http_supervisor_self_submit(client):
    response = post_route(
        client,
        actor_id="u-sup-01",
        lead_owner_id="u-rep-01",
        concession_bps=800,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["tier"] == "supervisor"
    assert body["effective_tier"] == "site_manager"
    assert body["effective_tier_label"] == "会所负责人"
    assert [item["user_id"] for item in body["approver_chain"]] == ["u-sm-01"]


def test_actor_mismatch_is_rejected(client):
    response = post_route(client, actor_id="u-rep-01", requester_id="u-sup-01", concession_bps=800)
    assert response.status_code == 403
    assert response.json()["code"] == "ACTOR_MISMATCH"
