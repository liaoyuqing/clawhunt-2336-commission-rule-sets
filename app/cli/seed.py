"""Create the schema and load a small, entirely fictional demo data set.

    python -m app.cli.seed

Used by the README walkthrough and by the OpenAPI screenshot step so the demo
instance has one active rule set with two rule rows.
"""
from __future__ import annotations

import datetime as dt
import os
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.models import (
    OPEN_SLOT_VALUE,
    CommissionRuleItem,
    CommissionRuleSet,
    CommissionRuleSetVersion,
    RuleSetScope,
    VersionStatus,
)
import app.db.session as session_module
from app.db.session import configure
from app.services.validator import payload_hash

ORG = "org-demo-0001"
SITE = "site-shanghai-01"


RULES = [
    {
        "rule_code": "membership_fee_std",
        "product_category": "membership",
        "commission_type": "tiered_percentage",
        "settlement_cycle": "monthly",
        "min_order_amount_cents": 100000,
        "max_commission_cents": 5000000,
        "tiers": [
            {"threshold_cents": 0, "rate_bp": 300},
            {"threshold_cents": 5000000, "rate_bp": 500},
            {"threshold_cents": 20000000, "rate_bp": 800},
        ],
        "applicable_role_codes": ["sales_rep", "sales_lead"],
        "effective_quarter": "2026-Q1",
    },
    {
        "rule_code": "venue_rental_std",
        "product_category": "venue_rental",
        "commission_type": "percentage",
        "settlement_cycle": "per_order",
        "min_order_amount_cents": 0,
        "max_commission_cents": 2000000,
        "tiers": [{"threshold_cents": 0, "rate_bp": 200}],
        "applicable_role_codes": ["sales_rep"],
        "effective_quarter": "2026-Q1",
    },
]


def seed(db: Session) -> dict:
    existing = db.scalars(
        select(CommissionRuleSet).where(CommissionRuleSet.code == "sales_commission_2026")
    ).first()
    if existing is not None:
        return {"rule_set_id": str(existing.id), "created": False}

    rule_set = CommissionRuleSet(
        code="sales_commission_2026",
        name="2026 sales commission",
        description="Demo rule set (fictional data)",
        scope=RuleSetScope.SITE.value,
        org_id=ORG,
        site_id=SITE,
        created_by="user-seed",
    )
    db.add(rule_set)
    db.flush()

    active = CommissionRuleSetVersion(
        rule_set_id=rule_set.id,
        version_no=1,
        status=VersionStatus.ACTIVE.value,
        open_slot=None,
        effective_from=dt.date(2026, 1, 1),
        note="initial version",
        org_id=ORG,
        site_id=SITE,
        created_by="user-seed",
        published_at=dt.datetime.now(dt.timezone.utc),
        published_by="user-seed",
    )
    db.add(active)
    db.flush()

    for index, rule in enumerate(RULES, start=1):
        db.add(
            CommissionRuleItem(
                version_id=active.id,
                priority=index,
                rule_code=rule["rule_code"],
                payload=rule,
                payload_hash=payload_hash(rule),
                org_id=ORG,
                site_id=SITE,
                created_by="user-seed",
            )
        )
    db.commit()
    return {"rule_set_id": str(rule_set.id), "version_id": str(active.id), "created": True}


def main() -> None:
    configure()
    assert session_module.engine is not None
    Base.metadata.create_all(session_module.engine)
    assert session_module.SessionLocal is not None
    with session_module.SessionLocal() as db:
        print(seed(db))


if __name__ == "__main__":
    main()
