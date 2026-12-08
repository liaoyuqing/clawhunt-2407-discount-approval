"""会话层：身份只能来自服务端签发的 token，不能被请求头冒充。"""

from __future__ import annotations

from app.demo_iam import SITE_A

from .conftest import auth_headers


def test_missing_token_is_401(client):
    """没有 token 时接口拒绝服务，且不透露任何身份信息。"""
    response = client.get("/api/sales/discount-tiers", params={"site_id": SITE_A})
    assert response.status_code == 401
    body = response.json()
    assert body["code"] == "ACTOR_REQUIRED"
    assert "X-Session-Token" in body["message"]


def test_forged_token_is_401(client):
    """伪造的 token 不在服务端会话表里，一律 401，哪怕附带合法用户的身份头。"""
    response = client.get(
        "/api/sales/discount-tiers",
        params={"site_id": SITE_A},
        headers={"X-Session-Token": "forged-token", "X-Actor-Id": "u-sm-01"},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "ACTOR_UNKNOWN"


def test_identity_header_claiming_someone_else_is_403(client):
    """持顾问 token 却在头里声称自己是会所负责人 -> 403，不能提权。"""
    headers = auth_headers(client, "u-rep-01")
    headers["X-Actor-Id"] = "u-sm-01"
    response = client.put(
        "/api/sales/discount-tiers",
        json={
            "site_id": SITE_A,
            "rep_max_bps": 600,
            "supervisor_max_bps": 1100,
            "site_manager_max_bps": 1600,
        },
        headers=headers,
    )
    assert response.status_code == 403
    assert response.json()["code"] == "ACTOR_MISMATCH"


def test_session_cannot_be_obtained_for_unknown_user(client):
    """登录入口只签发已存在用户的 token。"""
    response = client.post("/api/session", json={"user_id": "u-nobody"})
    assert response.status_code == 401
    assert response.json()["code"] == "ACTOR_UNKNOWN"
