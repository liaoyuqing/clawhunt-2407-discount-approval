"""AC1：让利恰为 500/501/1000/1001/1500/1501 bps 的六个边界用例。

前五个断言档位与审批链；1501 断言被拒绝并返回 QUOTE_DISCOUNT_EXCEEDS_MAX。
"""

from __future__ import annotations

import pytest

from app.demo_iam import SITE_A, build_demo_iam
from app.domain import Quote, Requester, TierConfig, resolve_approval_route
from app.errors import DiscountExceedsMax

from .conftest import post_route

DEFAULTS = TierConfig()


@pytest.mark.parametrize(
    ("bps", "expected_tier", "expected_roles"),
    [
        (500, "rep", []),
        (501, "supervisor", ["supervisor"]),
        (1000, "supervisor", ["supervisor"]),
        (1001, "site_manager", ["supervisor", "site_manager"]),
        (1500, "site_manager", ["supervisor", "site_manager"]),
    ],
)
def test_boundary_bps_tier_and_chain(bps, expected_tier, expected_roles):
    route = resolve_approval_route(
        Quote(concession_bps=bps),
        Requester(user_id="u-rep-01", role="rep"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )
    assert route.tier == expected_tier
    assert route.effective_tier == expected_tier
    assert [item.role for item in route.approver_chain] == expected_roles
    assert route.auto_approved is (expected_tier == "rep")


def test_rep_tier_is_auto_approved_and_recorded():
    route = resolve_approval_route(
        Quote(concession_bps=500),
        Requester(user_id="u-rep-01", role="rep"),
        DEFAULTS,
        build_demo_iam(),
        lead_owner_id="u-rep-01",
        site_id=SITE_A,
    )
    assert route.auto_approved is True
    assert route.approver_chain == ()
    assert any("顾问权限内" in reason for reason in route.route_reasons)


def test_boundary_1501_is_rejected_with_stable_code():
    with pytest.raises(DiscountExceedsMax) as excinfo:
        resolve_approval_route(
            Quote(concession_bps=1501),
            Requester(user_id="u-rep-01", role="rep"),
            DEFAULTS,
            build_demo_iam(),
            lead_owner_id="u-rep-01",
            site_id=SITE_A,
        )
    assert excinfo.value.code == "QUOTE_DISCOUNT_EXCEEDS_MAX"
    assert excinfo.value.status == 422
    assert "15.01%" in excinfo.value.message


def test_http_boundary_1501_returns_422_with_code(client):
    response = post_route(client, concession_bps=1501)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "QUOTE_DISCOUNT_EXCEEDS_MAX"
    assert "15.01%" in body["message"]


def test_http_boundary_1500_routes_to_site_manager(client):
    response = post_route(client, concession_bps=1500)
    assert response.status_code == 200
    body = response.json()
    assert body["tier"] == "site_manager"
    assert [item["role"] for item in body["approver_chain"]] == ["supervisor", "site_manager"]
    assert [item["user_id"] for item in body["approver_chain"]] == ["u-sup-01", "u-sm-01"]
    assert body["tier_snapshot"]["supervisor_max_bps"] == 1000
