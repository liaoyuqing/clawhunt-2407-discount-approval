"""测试夹具：先在临时 SQLite 上跑 Alembic 迁移，再装配应用。

这样每个用例都跑在「迁移产出的真实表结构」上，而不是 create_all。
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.api import create_app
from app.demo_iam import SITE_A, build_demo_iam
from app.models import SalesDiscountTier

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ORG_ID = "org-demo-001"


def alembic_config(url: str) -> Config:
    cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return cfg


def upgrade_database(url: str) -> None:
    """在指定库上执行 alembic upgrade head（连接串随 Config 显式传入）。"""
    command.upgrade(alembic_config(url), "head")


@pytest.fixture(scope="session")
def database_url(tmp_path_factory: pytest.TempPathFactory) -> str:
    path = tmp_path_factory.mktemp("db") / "test.db"
    url = "sqlite:///" + path.as_posix()
    upgrade_database(url)
    return url


@pytest.fixture()
def application(database_url: str):
    app = create_app(iam=build_demo_iam(), database_url=database_url, org_id=ORG_ID)
    yield app
    with app.state.session_factory() as session:
        session.execute(delete(SalesDiscountTier))
        session.commit()
    app.state.engine.dispose()


@pytest.fixture()
def client(application) -> Iterator[TestClient]:
    with TestClient(application) as test_client:
        yield test_client


def auth_headers(client: TestClient, user_id: str) -> dict[str, str]:
    """用演示登录入口换取会话 token；接口只认这个 token，不再认身份头。"""
    response = client.post("/api/session", json={"user_id": user_id})
    assert response.status_code == 200, response.text
    return {"X-Session-Token": response.json()["token"]}


def put_tiers(
    client: TestClient,
    *,
    actor_id: str = "u-sm-01",
    site_id: str = SITE_A,
    rep: int = 500,
    supervisor: int = 1000,
    site_manager: int = 1500,
    expected_version: int | None = None,
) -> Any:
    body: dict[str, Any] = {
        "site_id": site_id,
        "rep_max_bps": rep,
        "supervisor_max_bps": supervisor,
        "site_manager_max_bps": site_manager,
    }
    if expected_version is not None:
        body["expected_version"] = expected_version
    return client.put(
        "/api/sales/discount-tiers",
        json=body,
        headers=auth_headers(client, actor_id),
    )


def post_route(
    client: TestClient,
    *,
    actor_id: str = "u-rep-01",
    site_id: str = SITE_A,
    lead_owner_id: str = "u-rep-01",
    concession_bps: int = 300,
    below_floor: bool = False,
    requester_id: str | None = None,
) -> Any:
    body: dict[str, Any] = {
        "site_id": site_id,
        "lead_owner_id": lead_owner_id,
        "concession_bps": concession_bps,
        "below_floor": below_floor,
    }
    if requester_id is not None:
        body["requester_id"] = requester_id
    return client.post(
        "/api/sales/approval-routes",
        json=body,
        headers=auth_headers(client, actor_id),
    )