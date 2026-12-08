"""迁移验收：表结构、审计列、唯一约束与两级 CHECK 约束真实存在于库里。"""

from __future__ import annotations

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.models import SalesDiscountTier

from .conftest import alembic_config, upgrade_database

EXPECTED_COLUMNS = {
    "id",
    "org_id",
    "site_id",
    "rep_max_bps",
    "supervisor_max_bps",
    "site_manager_max_bps",
    "version",
    "created_at",
    "created_by",
    "updated_at",
    "updated_by",
    "deleted_at",
}

EXPECTED_CHECKS = {
    "ck_sdt_rep_min",
    "ck_sdt_rep_lt_supervisor",
    "ck_sdt_supervisor_lt_site_manager",
    "ck_sdt_site_manager_max",
}


@pytest.fixture()
def migrated_engine(tmp_path):
    url = "sqlite:///" + (tmp_path / "migrated.db").as_posix()
    upgrade_database(url)
    engine = create_engine(url)
    yield engine, url
    engine.dispose()


def test_upgrade_head_creates_expected_schema(migrated_engine):
    engine, _ = migrated_engine
    inspector = inspect(engine)
    assert "sales_discount_tiers" in inspector.get_table_names()

    columns = {column["name"] for column in inspector.get_columns("sales_discount_tiers")}
    assert columns == EXPECTED_COLUMNS

    checks = {check["name"] for check in inspector.get_check_constraints("sales_discount_tiers")}
    assert checks == EXPECTED_CHECKS

    # SQLite 把表内唯一约束汇报为 unique constraint，PostgreSQL 汇报为唯一索引，
    # 两种形态都接受，但列必须恰好是 (org_id, site_id)。
    unique_sets = [
        item["column_names"]
        for item in inspector.get_unique_constraints("sales_discount_tiers")
    ] + [
        index["column_names"]
        for index in inspector.get_indexes("sales_discount_tiers")
        if index.get("unique")
    ]
    assert ["org_id", "site_id"] in unique_sets, "缺少 (org_id, site_id) 唯一约束"


def test_database_rejects_rep_not_less_than_supervisor(application):
    with application.state.session_factory() as session:
        session.add(
            SalesDiscountTier(
                org_id="org-demo-001",
                site_id="site-hz-01",
                rep_max_bps=1000,
                supervisor_max_bps=1000,
                site_manager_max_bps=1500,
                created_by="u-sm-01",
                updated_by="u-sm-01",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_database_rejects_site_manager_above_limit(application):
    with application.state.session_factory() as session:
        session.add(
            SalesDiscountTier(
                org_id="org-demo-001",
                site_id="site-hz-01",
                rep_max_bps=500,
                supervisor_max_bps=1000,
                site_manager_max_bps=5001,
                created_by="u-sm-01",
                updated_by="u-sm-01",
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_downgrade_then_upgrade_roundtrip(tmp_path):
    url = "sqlite:///" + (tmp_path / "roundtrip.db").as_posix()
    cfg = alembic_config(url)
    upgrade_database(url)
    command.downgrade(cfg, "base")
    engine = create_engine(url)
    try:
        assert "sales_discount_tiers" not in inspect(engine).get_table_names()
        with engine.connect() as connection:
            assert connection.execute(text("select 1")).scalar_one() == 1
    finally:
        engine.dispose()
    upgrade_database(url)
    engine = create_engine(url)
    try:
        assert "sales_discount_tiers" in inspect(engine).get_table_names()
    finally:
        engine.dispose()