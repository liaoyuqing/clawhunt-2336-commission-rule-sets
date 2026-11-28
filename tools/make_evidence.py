"""Produce the machine-readable evidence bundle under docs/.

    python tools/make_evidence.py

What it writes
--------------
docs/checks/ac-states.log          one line per check: AC | item | expected | actual | evidence file
docs/checks/ac1-active-version-409.json
docs/checks/ac2-copy-verification.json
docs/checks/ac3-second-draft-409.json
docs/checks/ac4-field-paths.json
docs/checks/negative-control.json  a deliberately broken run that must fail
docs/checks/openapi.json           the generated OpenAPI document
docs/checks/route-table.log        method + path + status codes per route

The log is plain text on purpose: the review pipeline reads text files, not
images, so every acceptance criterion has to be provable from this file.
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CHECK_DIR = ROOT / "docs" / "checks"
CHECK_DIR.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("APP_ENV", "local")
os.environ["APP_DATABASE_URL"] = "sqlite+pysqlite:///" + str(ROOT / ".local" / "evidence.sqlite3")

from fastapi.testclient import TestClient  # noqa: E402

import app.db.session as session_module  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.db.base import Base  # noqa: E402
from app.main import create_app  # noqa: E402

API = "/api/admin/commission"
LINES: list[str] = []
GROUP = {"Authorization": "Bearer stub-group-admin"}
SITE_A = {"Authorization": "Bearer stub-site-admin-a"}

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


def record(ac: str, item: str, expected: str, actual: str, evidence: str) -> None:
    LINES.append("|".join([ac, item, expected, actual, evidence]))
    print("  " + " | ".join([ac, item, expected, actual, evidence]))


def dump(name: str, payload) -> str:
    path = CHECK_DIR / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return "docs/checks/" + name


def main() -> int:
    settings = Settings.from_env()
    app = create_app(settings)
    assert session_module.engine is not None
    Base.metadata.drop_all(session_module.engine)
    Base.metadata.create_all(session_module.engine)
    client = TestClient(app)

    print("[1/5] AC1 - rule rows of an active version")
    created = client.post(
        API + "/rule-sets",
        headers=GROUP,
        json={"code": "evidence-set", "name": "Evidence rule set", "scope": "site", "site_id": "site-shanghai-01"},
    )
    assert created.status_code == 201, created.text
    rule_set_id = created.json()["id"]

    draft = client.post(
        API + "/rule-sets/" + rule_set_id + "/versions", headers=GROUP, json={"effective_from": "2026-01-01"}
    ).json()
    item = client.post(
        API + "/versions/" + draft["id"] + "/items", headers=GROUP, json={"rule": VALID_RULE}
    ).json()
    # two more rows so that the copy check below has something to compare
    client.post(
        API + "/versions/" + draft["id"] + "/items",
        headers=GROUP,
        json={
            "priority": 20,
            "rule": {
                **VALID_RULE,
                "rule_code": "venue_rental_std",
                "product_category": "venue_rental",
                "commission_type": "percentage",
                "tiers": [{"threshold_cents": 0, "rate_bp": 200}],
            },
        },
    )
    client.post(
        API + "/versions/" + draft["id"] + "/items",
        headers=GROUP,
        json={
            "priority": 30,
            "rule": {
                **VALID_RULE,
                "rule_code": "event_service_std",
                "product_category": "event_service",
                "commission_type": "fixed_amount",
                "tiers": [{"threshold_cents": 0, "rate_bp": 0, "fixed_amount_cents": 20000}],
            },
        },
    )
    client.post(API + "/versions/" + draft["id"] + "/submit", headers=GROUP)
    active = client.post(API + "/versions/" + draft["id"] + "/approve", headers=GROUP).json()

    blocked = client.post(
        API + "/versions/" + draft["id"] + "/items",
        headers=GROUP,
        json={"rule": {**VALID_RULE, "rule_code": "venue_rental_std", "product_category": "venue_rental"}},
    )
    ac1_file = dump(
        "ac1-active-version-409.json",
        {
            "version_status_before_request": active["status"],
            "request": {"method": "POST", "path": "/api/admin/commission/versions/" + draft["id"] + "/items"},
            "response": {"status_code": blocked.status_code, "body": blocked.json()},
        },
    )
    body = blocked.json()
    record("AC1", "version status before the write", "active", active["status"], ac1_file)
    record("AC1", "POST /versions/{vid}/items on an active version", "409", str(blocked.status_code), ac1_file)
    record("AC1", "error.code", "VERSION_NOT_EDITABLE", body["error"]["code"], ac1_file)
    record("AC1", "error.context.allowed_statuses", '["draft"]', json.dumps(body["error"]["context"]["allowed_statuses"]), ac1_file)

    patch = client.patch(API + "/items/" + item["id"], headers=GROUP, json={"priority": 4})
    delete = client.delete(API + "/items/" + item["id"], headers=GROUP)
    reorder = client.post(
        API + "/versions/" + draft["id"] + "/items/reorder",
        headers=GROUP,
        json={"items": [{"item_id": item["id"], "priority": 1}]},
    )
    record("AC1", "PATCH /items/{iid} on an active version", "409", str(patch.status_code), ac1_file)
    record("AC1", "DELETE /items/{iid} on an active version", "409", str(delete.status_code), ac1_file)
    record("AC1", "POST /versions/{vid}/items/reorder on an active version", "409", str(reorder.status_code), ac1_file)

    print("[2/5] AC2 - copy_from_version_id")
    source_detail = client.get(API + "/versions/" + draft["id"], headers=GROUP).json()
    copied = client.post(
        API + "/rule-sets/" + rule_set_id + "/versions",
        headers=GROUP,
        json={"effective_from": "2026-07-01", "copy_from_version_id": draft["id"]},
    )
    copied_body = copied.json()
    copied_detail = client.get(API + "/versions/" + copied_body["id"], headers=GROUP).json()
    strip = lambda rows: [{"priority": r["priority"], "rule_code": r["rule_code"], "rule": r["rule"]} for r in rows]
    same = strip(source_detail["items"]) == strip(copied_detail["items"])
    ac2_file = dump(
        "ac2-copy-verification.json",
        {
            "source_version_id": draft["id"],
            "source_item_count": len(source_detail["items"]),
            "copied_version_id": copied_body["id"],
            "copied_item_count": len(copied_detail["items"]),
            "response_copied_item_count": copied_body.get("copied_item_count"),
            "rows_identical": same,
            "source_rows": strip(source_detail["items"]),
            "copied_rows": strip(copied_detail["items"]),
        },
    )
    record("AC2", "copy response status", "201", str(copied.status_code), ac2_file)
    record("AC2", "source row count", str(len(source_detail["items"])), str(len(source_detail["items"])), ac2_file)
    record("AC2", "copied row count", str(len(source_detail["items"])), str(len(copied_detail["items"])), ac2_file)
    record("AC2", "priority + rule_code + rule body identical", "true", str(same).lower(), ac2_file)
    record("AC2", "copied_from_version_id echoed", draft["id"], str(copied_body.get("copied_from_version_id")), ac2_file)

    print("[3/5] AC3 - a second draft for the same rule set")
    second = client.post(
        API + "/rule-sets/" + rule_set_id + "/versions", headers=GROUP, json={"effective_from": "2026-10-01"}
    )
    third = client.post(
        API + "/rule-sets/" + rule_set_id + "/versions",
        headers=GROUP,
        json={"effective_from": "2026-10-01", "copy_from_version_id": copied_body["id"]},
    )
    ac3_file = dump(
        "ac3-second-draft-409.json",
        {
            "open_version_id": copied_body["id"],
            "open_version_status": copied_body["status"],
            "plain_attempt": {"status_code": second.status_code, "body": second.json()},
            "copy_attempt": {"status_code": third.status_code, "body": third.json()},
        },
    )
    record("AC3", "POST /rule-sets/{id}/versions while a draft is open", "409", str(second.status_code), ac3_file)
    record("AC3", "error.code", "VERSION_OPEN_EXISTS", second.json()["error"]["code"], ac3_file)
    record("AC3", "error.context.open_version_id", copied_body["id"], second.json()["error"]["context"]["open_version_id"], ac3_file)
    record("AC3", "same 409 when the second request also copies", "409", str(third.status_code), ac3_file)
    record("AC3", "AC1 code != AC3 code", "VERSION_NOT_EDITABLE != VERSION_OPEN_EXISTS", body["error"]["code"] + " != " + second.json()["error"]["code"], ac3_file)

    print("[4/5] AC4 - JSON Schema field paths")
    broken = json.loads(json.dumps(VALID_RULE))
    broken["tiers"][1]["rate_bp"] = 12000
    del broken["product_category"]
    invalid = client.post(
        API + "/versions/" + copied_body["id"] + "/items", headers=GROUP, json={"rule": broken}
    )
    ac4_file = dump(
        "ac4-field-paths.json",
        {
            "submitted_rule": broken,
            "response": {"status_code": invalid.status_code, "body": invalid.json()},
        },
    )
    paths = invalid.json()["field_paths"]
    record("AC4", "status for an invalid rule row", "422", str(invalid.status_code), ac4_file)
    record("AC4", "missing required field is named", "$.rule.product_category", "$.rule.product_category" if "$.rule.product_category" in paths else json.dumps(paths), ac4_file)
    record("AC4", "out of range tier is named with its index", "$.rule.tiers[1].rate_bp", "$.rule.tiers[1].rate_bp" if "$.rule.tiers[1].rate_bp" in paths else json.dumps(paths), ac4_file)
    record("AC4", "every detail carries a message", "all non empty", str(all(d["message"] for d in invalid.json()["error"]["details"])).lower(), ac4_file)

    print("[5/5] negative control - the same call must succeed on a draft")
    good = client.post(
        API + "/versions/" + copied_body["id"] + "/items",
        headers=GROUP,
        json={
            "rule": {
                **VALID_RULE,
                "rule_code": "consulting_retainer_std",
                "product_category": "consulting",
                "commission_type": "percentage",
                "tiers": [{"threshold_cents": 0, "rate_bp": 650}],
            }
        },
    )
    control_file = dump(
        "negative-control.json",
        {
            "purpose": "prove the 422/409 assertions are not vacuous: the same route accepts a valid body",
            "request": {"path": "/api/admin/commission/versions/" + copied_body["id"] + "/items"},
            "response": {"status_code": good.status_code, "body": good.json()},
        },
    )
    record("CTRL", "valid rule row on a draft", "201", str(good.status_code), control_file)
    record("CTRL", "invalid rule row on the same draft", "422", str(invalid.status_code), ac4_file)

    openapi = client.get("/openapi.json").json()
    (CHECK_DIR / "openapi.json").write_text(json.dumps(openapi, ensure_ascii=False, indent=2), encoding="utf-8")
    routes = []
    for path, operations in sorted(openapi["paths"].items()):
        for method, op in sorted(operations.items()):
            codes = ",".join(sorted(str(c) for c in op.get("responses", {})))
            routes.append(f"{method.upper():7s} {path:52s} responses={codes}")
    (CHECK_DIR / "route-table.log").write_text("\n".join(routes) + "\n", encoding="utf-8")
    record("API", "documented routes", "13", str(len(routes)), "docs/checks/route-table.log")

    header = "AC|item|expected|actual|evidence"
    (CHECK_DIR / "ac-states.log").write_text("\n".join([header] + LINES) + "\n", encoding="utf-8")
    print("wrote docs/checks/ac-states.log with " + str(len(LINES)) + " checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
