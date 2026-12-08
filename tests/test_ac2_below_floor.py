"""AC2：below_floor=true 且让利 3% 时路由到会所负责人。"""

from __future__ import annotations

from app.demo_iam import SITE_A, build_demo_iam
from app.domain import Quote, Requester, TierConfig, resolve_approval_route

from .conftest import post_route

DEFAULTS = TierConfig()


def test_below_floor_at_three_percent_routes_to_site_manager():
    route = resolve_approval_route(
        Quote(concession_bps=300, below_floor=True),
        Requester(user_id="u-rep-01", role="rep"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )
    assert route.tier == "site_manager"
    assert route.effective_tier == "site_manager"
    assert route.auto_approved is False
    assert [item.role for item in route.approver_chain] == ["supervisor", "site_manager"]
    assert [item.user_id for item in route.approver_chain] == ["u-sup-01", "u-sm-01"]
    assert any("低于底价" in reason for reason in route.route_reasons)
    assert any("3.00%" in reason for reason in route.route_reasons)


def test_same_three_percent_without_below_floor_stays_in_rep_tier():
    """反向对照：同样的 300 bps，未低于底价时仍由顾问自动通过。"""
    route = resolve_approval_route(
        Quote(concession_bps=300, below_floor=False),
        Requester(user_id="u-rep-01", role="rep"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )
    assert route.tier == "rep"
    assert route.auto_approved is True
    assert route.approver_chain == ()


def test_http_below_floor_three_percent(client):
    response = post_route(client, concession_bps=300, below_floor=True)
    assert response.status_code == 200
    body = response.json()
    assert body["tier"] == "site_manager"
    assert body["effective_tier"] == "site_manager"
    assert [item["role"] for item in body["approver_chain"]] == ["supervisor", "site_manager"]
    assert any("低于底价" in reason for reason in body["route_reasons"])


def test_below_floor_overrides_supervisor_tier(client):
    """below_floor 为真时，即使让利落在主管档也上升到会所负责人。"""
    response = post_route(client, concession_bps=800, below_floor=True)
    body = response.json()
    assert body["tier"] == "site_manager"
    assert [item["role"] for item in body["approver_chain"]] == ["supervisor", "site_manager"]
