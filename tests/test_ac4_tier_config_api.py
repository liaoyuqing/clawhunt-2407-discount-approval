"""AC4：配置 rep_max_bps >= supervisor_max_bps 时 PUT /api/sales/discount-tiers 返回 422。

同时覆盖配置接口的正常路径、越界值、角色与数据范围。
"""

from __future__ import annotations

import pytest

from app.demo_iam import SITE_A, SITE_B

from .conftest import auth_headers, post_route, put_tiers


def test_get_returns_defaults_before_any_write(client):
    response = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": SITE_A},
        headers=auth_headers(client, "u-rep-01"),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["rep_max_bps"] == 500
    assert body["supervisor_max_bps"] == 1000
    assert body["site_manager_max_bps"] == 1500
    assert body["source"] == "default"
    assert body["limits"]["max_bps"] == 5000


@pytest.mark.parametrize(
    ("rep", "supervisor", "site_manager"),
    [
        (1000, 1000, 1500),  # rep == supervisor
        (1000, 900, 1500),  # rep > supervisor
        (600, 500, 1500),  # rep > supervisor（更小量级）
        (500, 1500, 1500),  # supervisor == site_manager
        (500, 1500, 1400),  # supervisor > site_manager
    ],
)
def test_put_rejects_broken_tier_order_with_422(client, rep, supervisor, site_manager):
    response = put_tiers(client, rep=rep, supervisor=supervisor, site_manager=site_manager)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "TIER_CONFIG_INVALID_BOUNDS"
    assert body["path"] == "/api/sales/discount-tiers"


def test_put_422_keeps_previous_config_intact(client):
    assert put_tiers(client, rep=500, supervisor=1000, site_manager=1500).status_code == 200
    assert put_tiers(client, rep=1000, supervisor=1000, site_manager=1500).status_code == 422
    body = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": SITE_A},
        headers=auth_headers(client, "u-sm-01"),
    ).json()
    assert (body["rep_max_bps"], body["supervisor_max_bps"]) == (500, 1000)
    assert body["source"] == "table"


def test_put_by_site_manager_persists_and_is_readable(client):
    response = put_tiers(client, rep=600, supervisor=1100, site_manager=1600)
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "table"
    assert body["updated_by"] == "u-sm-01"
    assert body["rep_max_bps"] == 600

    read_back = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": SITE_A},
        headers=auth_headers(client, "u-rep-01"),
    ).json()
    assert read_back["supervisor_max_bps"] == 1100
    assert read_back["site_manager_max_bps"] == 1600


def test_put_is_upsert_not_duplicate_row(client):
    assert put_tiers(client, rep=500, supervisor=1000, site_manager=1500).status_code == 200
    assert put_tiers(client, rep=450, supervisor=950, site_manager=1450).status_code == 200
    body = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": SITE_A},
        headers=auth_headers(client, "u-sm-01"),
    ).json()
    assert body["rep_max_bps"] == 450


def test_new_config_takes_effect_on_routing(client):
    """改配置后 1600 bps 从「超上限」变成「会所负责人审批」。"""
    assert post_route(client, concession_bps=1600).status_code == 422
    assert put_tiers(client, rep=500, supervisor=1000, site_manager=2000).status_code == 200
    response = post_route(client, concession_bps=1600)
    assert response.status_code == 200
    assert response.json()["tier"] == "site_manager"


def test_put_rejected_for_rep_role(client):
    response = put_tiers(client, actor_id="u-rep-01", rep=500, supervisor=1000, site_manager=1500)
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN_ROLE"


def test_put_rejected_for_supervisor_role(client):
    response = put_tiers(client, actor_id="u-sup-01", rep=500, supervisor=1000, site_manager=1500)
    assert response.status_code == 403


def test_put_rejected_for_site_manager_of_another_site(client):
    """site-hz-02 的会所负责人不能改 site-hz-01 的档位（数据范围）。"""
    response = put_tiers(
        client,
        actor_id="u-sm-02",
        site_id=SITE_B,
        rep=500,
        supervisor=1000,
        site_manager=1500,
    )
    assert response.status_code == 200
    crossed = put_tiers(
        client,
        actor_id="u-sm-02",
        site_id=SITE_A,
        rep=500,
        supervisor=1000,
        site_manager=1500,
    )
    assert crossed.status_code == 403


@pytest.mark.parametrize(
    ("rep", "supervisor", "site_manager"),
    [
        (5000, 5001, 6000),  # 超出 5000 上限
        (-1, 1000, 1500),  # 负数
        (500, 1000, 6000),  # site_manager 超过 5000
    ],
)
def test_put_field_range_violations_are_422(client, rep, supervisor, site_manager):
    response = put_tiers(client, rep=rep, supervisor=supervisor, site_manager=site_manager)
    assert response.status_code == 422
    assert response.json()["code"] == "REQUEST_VALIDATION_ERROR"


def test_missing_session_token_is_401(client):
    response = client.get("/api/sales/discount-tiers", params={"site_id": SITE_A})
    assert response.status_code == 401
    assert response.json()["code"] == "ACTOR_REQUIRED"


def test_unknown_session_token_is_401(client):
    response = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": SITE_A},
        headers={"X-Session-Token": "forged-token-not-issued"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "ACTOR_UNKNOWN"


def test_healthz(client):
    assert client.get("/healthz").json() == {"status": "ok"}