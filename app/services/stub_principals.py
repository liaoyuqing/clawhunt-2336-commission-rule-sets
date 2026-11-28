"""Fixtures for the S2-IAM stub.

These tokens exist so the interface tests (and a local demo) can authenticate
without the real identity service.  They are fictional fixtures, not secrets:
they grant nothing outside a locally started instance, and the README says so.
"""
from __future__ import annotations

ORG = "org-demo-0001"

DEFAULT_PRINCIPALS: dict[str, dict] = {
    # group level: may create/edit group-wide rule sets and any site rule set
    "stub-group-admin": {
        "sub": "user-group-admin",
        "name": "Group Admin (fixture)",
        "org_id": ORG,
        "roles": ["group_admin"],
        "site_ids": [],
        "permissions": ["commission.rule.edit", "commission.rule.read"],
    },
    # site level: only the sites listed in site_ids
    "stub-site-admin-a": {
        "sub": "user-site-admin-a",
        "name": "Site Admin A (fixture)",
        "org_id": ORG,
        "roles": ["site_admin"],
        "site_ids": ["site-shanghai-01"],
        "permissions": ["commission.rule.edit", "commission.rule.read"],
    },
    "stub-site-admin-b": {
        "sub": "user-site-admin-b",
        "name": "Site Admin B (fixture)",
        "org_id": ORG,
        "roles": ["site_admin"],
        "site_ids": ["site-shenzhen-01"],
        "permissions": ["commission.rule.edit", "commission.rule.read"],
    },
    # authenticated but without commission.rule.edit
    "stub-reader": {
        "sub": "user-reader",
        "name": "Read Only (fixture)",
        "org_id": ORG,
        "roles": ["auditor"],
        "site_ids": [],
        "permissions": ["commission.rule.read"],
    },
}

#: the site that owns the demo data
DEMO_SITE = "site-shanghai-01"
