"""配置并发：expected_version 乐观锁，版本不一致返回 409 TIER_CONFIG_STALE。"""

from __future__ import annotations

from .conftest import put_tiers

VALUES = {"rep": 500, "supervisor": 1000, "site_manager": 1500}


def test_second_put_with_same_version_is_409(client):
    """同一版本被并发提交两次：第一次成功，第二次 409，且库里仍是第一次的结果。"""
    created = put_tiers(client, expected_version=0, **VALUES)
    assert created.status_code == 200
    assert created.json()["version"] == 1

    first = put_tiers(client, rep=600, supervisor=1100, site_manager=1600, expected_version=1)
    assert first.status_code == 200
    assert first.json()["version"] == 2

    stale = put_tiers(client, rep=700, supervisor=1200, site_manager=1700, expected_version=1)
    assert stale.status_code == 409
    assert stale.json()["code"] == "TIER_CONFIG_STALE"

    current = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": "site-hz-01"},
        headers={"X-Session-Token": _token(client, "u-sm-01")},
    ).json()
    assert current["rep_max_bps"] == 600
    assert current["version"] == 2


def test_version_increments_on_each_successful_update(client):
    """版本号单调递增：新建为 1，之后每次成功更新 +1。"""
    assert put_tiers(client, expected_version=0, **VALUES).json()["version"] == 1
    for expected in (1, 2, 3):
        response = put_tiers(
            client,
            rep=500 + expected,
            supervisor=1000 + expected,
            site_manager=1500 + expected,
            expected_version=expected,
        )
        assert response.status_code == 200
        assert response.json()["version"] == expected + 1


def _token(client, user_id: str) -> str:
    response = client.post("/api/session", json={"user_id": user_id})
    assert response.status_code == 200, response.text
    return response.json()["token"]
