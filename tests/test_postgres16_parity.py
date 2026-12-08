"""可选：在真实 PostgreSQL 16 上复跑迁移后的关键路径。

由 scripts/pg16_run.py 注入 TEST_DATABASE_URL 后自动启用；未设置时整体跳过，
所以默认的 pytest 只依赖 SQLite，不需要任何外部服务。
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from app.api import create_app
from app.demo_iam import SITE_A, build_demo_iam
from app.models import SalesDiscountTier

PG_URL = os.environ.get("TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="未设置 TEST_DATABASE_URL（由 scripts/pg16_run.py 注入），跳过 PostgreSQL 16 复核",
)

ORG_ID = "org-demo-001"


def auth_headers(client: TestClient, user_id: str) -> dict[str, str]:
    """换取会话 token（演示登录入口）。"""
    response = client.post("/api/session", json={"user_id": user_id})
    assert response.status_code == 200, response.text
    return {"X-Session-Token": response.json()["token"]}


@pytest.fixture()
def pg_engine():
    engine = create_engine(PG_URL, pool_pre_ping=True)
    yield engine
    engine.dispose()


@pytest.fixture()
def pg_client():
    application = create_app(iam=build_demo_iam(), database_url=PG_URL, org_id=ORG_ID)
    with TestClient(application) as client:
        yield client
    with application.state.session_factory() as session:
        session.execute(text("TRUNCATE TABLE sales_discount_tiers"))
        session.commit()
    application.state.engine.dispose()


def test_server_reports_postgresql_16(pg_engine):
    with pg_engine.connect() as connection:
        version = connection.execute(text("select version()")).scalar_one()
    assert version.startswith("PostgreSQL 16"), version
    assert "PostgreSQL 16" in version


def test_boundaries_on_postgres(pg_client):
    for bps, tier, roles in (
        (500, "rep", []),
        (501, "supervisor", ["supervisor"]),
        (1000, "supervisor", ["supervisor"]),
        (1001, "site_manager", ["supervisor", "site_manager"]),
        (1500, "site_manager", ["supervisor", "site_manager"]),
    ):
        response = pg_client.post(
            "/api/sales/approval-routes",
            json={"site_id": SITE_A, "lead_owner_id": "u-rep-01", "concession_bps": bps},
            headers=auth_headers(pg_client, "u-rep-01"),
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["tier"] == tier
        assert [item["role"] for item in body["approver_chain"]] == roles


def test_1501_rejected_on_postgres(pg_client):
    response = pg_client.post(
        "/api/sales/approval-routes",
        json={"site_id": SITE_A, "lead_owner_id": "u-rep-01", "concession_bps": 1501},
        headers=auth_headers(pg_client, "u-rep-01"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "QUOTE_DISCOUNT_EXCEEDS_MAX"


def test_config_422_on_postgres(pg_client):
    response = pg_client.put(
        "/api/sales/discount-tiers",
        json={
            "site_id": SITE_A,
            "rep_max_bps": 1000,
            "supervisor_max_bps": 1000,
            "site_manager_max_bps": 1500,
        },
        headers=auth_headers(pg_client, "u-sm-01"),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "TIER_CONFIG_INVALID_BOUNDS"


def test_check_constraint_enforced_on_postgres(pg_client, pg_engine):
    with pg_engine.connect() as connection:
        with pytest.raises(IntegrityError):
            connection.execute(
                text(
                    "insert into sales_discount_tiers "
                    "(id, org_id, site_id, rep_max_bps, supervisor_max_bps, site_manager_max_bps, "
                    "version, created_at, created_by, updated_at, updated_by) "
                    "values (gen_random_uuid(), :org, :site, 1000, 1000, 1500, 1, now(), 'u-sm-01', now(), 'u-sm-01')"
                ),
                {"org": ORG_ID, "site": "site-hz-01"},
            )
        connection.rollback()