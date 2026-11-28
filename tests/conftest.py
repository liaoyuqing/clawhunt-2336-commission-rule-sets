"""Test fixtures.

The interface tests run against SQLite in-memory by default so that a reviewer
needs nothing but Python; set TEST_DATABASE_URL to a PostgreSQL 16 instance to
run the very same suite against the deployment engine.
"""
from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("APP_ENV", "local")

from app.core.config import Settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.db.session import configure, engine as bound_engine  # noqa: E402
from app.main import create_app  # noqa: E402

GROUP_TOKEN = "stub-group-admin"
SITE_A_TOKEN = "stub-site-admin-a"
SITE_B_TOKEN = "stub-site-admin-b"
READER_TOKEN = "stub-reader"

ORG = "org-demo-0001"
SITE_A = "site-shanghai-01"
SITE_B = "site-shenzhen-01"

VALID_RULE = {
    "rule_code": "membership_fee_std",
    "product_category": "membership",
    "commission_type": "tiered_percentage",
    "settlement_cycle": "monthly",
    "min_order_amount_cents": 100000,
    "max_commission_cents": 5000000,
    "tiers": [
        {"threshold_cents": 0, "rate_bp": 300},
        {"threshold_cents": 5000000, "rate_bp": 500},
    ],
    "applicable_role_codes": ["sales_rep"],
    "effective_quarter": "2026-Q1",
}


def _database_url() -> str:
    """TEST_DATABASE_URL wins (point it at PostgreSQL 16); otherwise memory.

    The in-memory database is kept alive for the whole session by a StaticPool
    (see app/db/session.py), so no temporary file is written to the working
    directory during a test run.
    """
    return os.environ.get("TEST_DATABASE_URL") or "sqlite+pysqlite://"


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        database_url=_database_url(),
        echo_sql=False,
        app_env="local",
        draft_stale_days=14,
    )


@pytest.fixture()
def client(settings: Settings) -> Iterator[TestClient]:
    import app.db.session as session_module

    # create_app() binds the engine for this configuration; the schema is built
    # afterwards so that it lands on the very engine the requests will use.
    app = create_app(settings)
    assert session_module.engine is not None
    Base.metadata.drop_all(session_module.engine)
    Base.metadata.create_all(session_module.engine)
    with TestClient(app) as test_client:
        yield test_client


def auth(token: str = GROUP_TOKEN) -> dict[str, str]:
    return {"Authorization": "Bearer " + token}


@pytest.fixture()
def group_headers() -> dict[str, str]:
    return auth(GROUP_TOKEN)


@pytest.fixture()
def rule_set(client: TestClient, group_headers: dict[str, str]) -> dict:
    response = client.post(
        "/api/admin/commission/rule-sets",
        headers=group_headers,
        json={"code": "sc-2026-q1", "name": "2026 Q1 sales commission", "scope": "site", "site_id": SITE_A},
    )
    assert response.status_code == 201, response.text
    return response.json()


def open_draft(client: TestClient, rule_set_id: str, headers: dict[str, str] | None = None, **extra) -> dict:
    body = {"effective_from": "2026-01-01", **extra}
    response = client.post(
        "/api/admin/commission/rule-sets/" + rule_set_id + "/versions",
        headers=headers or auth(),
        json=body,
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_rule(client: TestClient, version_id: str, rule: dict, headers: dict[str, str] | None = None, **extra) -> dict:
    body = {"rule": rule, **extra}
    response = client.post(
        "/api/admin/commission/versions/" + version_id + "/items",
        headers=headers or auth(),
        json=body,
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_active(client: TestClient, version_id: str, headers: dict[str, str] | None = None) -> dict:
    """Push a draft all the way to active through the auxiliary endpoints."""
    headers = headers or auth()
    submitted = client.post("/api/admin/commission/versions/" + version_id + "/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    approved = client.post("/api/admin/commission/versions/" + version_id + "/approve", headers=headers)
    assert approved.status_code == 200, approved.text
    return approved.json()
