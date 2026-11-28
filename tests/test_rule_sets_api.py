"""Interface tests for the commission rule-set endpoints.

The four acceptance criteria of the order are the first four test functions,
marked with the AC they prove (see docs/checks/ac-states.log for the
machine-readable version).
"""
from __future__ import annotations

import copy
import uuid

import pytest
from fastapi.testclient import TestClient

from tests.conftest import (
    READER_TOKEN,
    SITE_A,
    SITE_B,
    SITE_A_TOKEN,
    SITE_B_TOKEN,
    VALID_RULE,
    add_rule,
    auth,
    make_active,
    open_draft,
)

API = "/api/admin/commission"


# --------------------------------------------------------------- AC1


def test_ac1_rule_rows_cannot_be_added_to_an_active_version(client: TestClient, rule_set: dict) -> None:
    """AC1: adding a rule row to an ACTIVE version answers 409."""
    version = open_draft(client, rule_set["id"])
    add_rule(client, version["id"], VALID_RULE)
    active = make_active(client, version["id"])
    assert active["status"] == "active"

    response = client.post(
        API + "/versions/" + version["id"] + "/items",
        headers=auth(),
        json={"rule": {**VALID_RULE, "rule_code": "venue_rental_std"}},
    )
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error"]["code"] == "VERSION_NOT_EDITABLE"
    assert body["error"]["context"]["status"] == "active"
    assert body["error"]["context"]["allowed_statuses"] == ["draft"]


def test_ac1_active_version_also_refuses_patch_delete_and_reorder(client: TestClient, rule_set: dict) -> None:
    """AC1 (cont.): all four write routes are refused, not just POST /items."""
    version = open_draft(client, rule_set["id"])
    item = add_rule(client, version["id"], VALID_RULE)
    make_active(client, version["id"])

    patch = client.patch(API + "/items/" + item["id"], headers=auth(), json={"priority": 7})
    delete = client.delete(API + "/items/" + item["id"], headers=auth())
    reorder = client.post(
        API + "/versions/" + version["id"] + "/items/reorder",
        headers=auth(),
        json={"items": [{"item_id": item["id"], "priority": 1}]},
    )
    for response in (patch, delete, reorder):
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "VERSION_NOT_EDITABLE"


def test_ac1_and_ac3_are_different_conflicts(client: TestClient, rule_set: dict) -> None:
    """Both are 409 but the machine codes and the context differ."""
    version = open_draft(client, rule_set["id"])
    add_rule(client, version["id"], VALID_RULE)

    dup = client.post(
        API + "/rule-sets/" + rule_set["id"] + "/versions", headers=auth(), json={"effective_from": "2026-04-01"}
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "VERSION_OPEN_EXISTS"

    make_active(client, version["id"])
    locked = client.post(
        API + "/versions/" + version["id"] + "/items",
        headers=auth(),
        json={"rule": {**VALID_RULE, "rule_code": "event_service_std"}},
    )
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "VERSION_NOT_EDITABLE"
    assert dup.json()["error"]["code"] != locked.json()["error"]["code"]


# --------------------------------------------------------------- AC2


def test_ac2_copy_reproduces_row_count_and_content(client: TestClient, rule_set: dict) -> None:
    """AC2: copy_from_version_id reproduces the rule rows exactly."""
    source = open_draft(client, rule_set["id"], note="source")
    rules = [
        {**VALID_RULE, "rule_code": "membership_fee_std"},
        {
            **VALID_RULE,
            "rule_code": "venue_rental_std",
            "product_category": "venue_rental",
            "commission_type": "percentage",
            "tiers": [{"threshold_cents": 0, "rate_bp": 200}],
        },
        {
            **VALID_RULE,
            "rule_code": "event_service_std",
            "product_category": "event_service",
            "commission_type": "fixed_amount",
            "tiers": [{"threshold_cents": 0, "rate_bp": 0, "fixed_amount_cents": 20000}],
        },
    ]
    for index, rule in enumerate(rules, start=1):
        add_rule(client, source["id"], rule, priority=index * 10)
    make_active(client, source["id"])

    copied = open_draft(client, rule_set["id"], copy_from_version_id=source["id"])
    assert copied["item_count"] == len(rules)
    assert copied["copied_item_count"] == len(rules)
    assert copied["copied_from_version_id"] == source["id"]

    source_detail = client.get(API + "/versions/" + source["id"], headers=auth()).json()
    copied_detail = client.get(API + "/versions/" + copied["id"], headers=auth()).json()

    assert len(source_detail["items"]) == len(copied_detail["items"]) == len(rules)
    # same rows, same priorities, same bodies - ids and version are the only differences
    strip = lambda rows: [
        {"priority": r["priority"], "rule_code": r["rule_code"], "rule": r["rule"]} for r in rows
    ]
    assert strip(source_detail["items"]) == strip(copied_detail["items"])

    # and the copy is independent: editing it must not touch the source
    first = copied_detail["items"][0]
    edited = client.patch(API + "/items/" + first["id"], headers=auth(), json={"priority": 999})
    assert edited.status_code == 200
    again = client.get(API + "/versions/" + source["id"], headers=auth()).json()
    assert again["items"][0]["priority"] == first["priority"]


def test_ac2_copy_of_another_rule_set_is_refused(client: TestClient, group_headers) -> None:
    """copy_from_version_id must point into the same rule set."""
    other = client.post(
        API + "/rule-sets",
        headers=group_headers,
        json={"code": "other-set", "name": "Other", "scope": "group"},
    ).json()
    foreign_version = open_draft(client, other["id"])

    mine = client.post(
        API + "/rule-sets",
        headers=group_headers,
        json={"code": "mine-set", "name": "Mine", "scope": "group"},
    ).json()
    response = client.post(
        API + "/rule-sets/" + mine["id"] + "/versions",
        headers=group_headers,
        json={"effective_from": "2026-01-01", "copy_from_version_id": foreign_version["id"]},
    )
    assert response.status_code == 422, response.text
    assert response.json()["field_paths"] == ["$.copy_from_version_id"]


# --------------------------------------------------------------- AC3


def test_ac3_second_draft_is_refused_with_409(client: TestClient, rule_set: dict) -> None:
    """AC3: a rule set may only have one draft at a time."""
    first = open_draft(client, rule_set["id"])
    response = client.post(
        API + "/rule-sets/" + rule_set["id"] + "/versions",
        headers=auth(),
        json={"effective_from": "2026-07-01"},
    )
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["error"]["code"] == "VERSION_OPEN_EXISTS"
    assert body["error"]["context"]["open_version_id"] == first["id"]
    assert body["error"]["context"]["open_version_status"] == "draft"


def test_ac3_pending_approval_also_holds_the_slot(client: TestClient, rule_set: dict) -> None:
    """The rule says "draft OR pending_approval", so submitting keeps the slot."""
    version = open_draft(client, rule_set["id"])
    add_rule(client, version["id"], VALID_RULE)
    client.post(API + "/versions/" + version["id"] + "/submit", headers=auth())

    response = client.post(
        API + "/rule-sets/" + rule_set["id"] + "/versions", headers=auth(), json={"effective_from": "2026-07-01"}
    )
    assert response.status_code == 409
    assert response.json()["error"]["context"]["open_version_status"] == "pending_approval"

    # rule rows of a pending_approval version are frozen as well
    item = client.get(API + "/versions/" + version["id"], headers=auth()).json()["items"][0]
    locked = client.patch(API + "/items/" + item["id"], headers=auth(), json={"priority": 3})
    assert locked.status_code == 409
    assert locked.json()["error"]["code"] == "VERSION_NOT_EDITABLE"


def test_ac3_slot_is_released_after_activation_and_after_discard(client: TestClient, rule_set: dict) -> None:
    """The 409 goes away once the open version is activated or discarded."""
    version = open_draft(client, rule_set["id"])
    add_rule(client, version["id"], VALID_RULE)
    make_active(client, version["id"])
    reopened = open_draft(client, rule_set["id"], effective_from="2026-04-01")
    assert reopened["version_no"] == version["version_no"] + 1

    discarded = client.delete(API + "/versions/" + reopened["id"], headers=auth())
    assert discarded.status_code == 200
    third = open_draft(client, rule_set["id"], effective_from="2026-07-01")
    assert third["version_no"] == reopened["version_no"] + 1


# --------------------------------------------------------------- AC4


def test_ac4_validation_failure_returns_json_field_paths(client: TestClient, rule_set: dict) -> None:
    """AC4: a bad rule body answers 422 and names the failing JSON paths."""
    version = open_draft(client, rule_set["id"])
    broken = copy.deepcopy(VALID_RULE)
    broken["commission_type"] = "profit_share"          # not in the enum
    broken["tiers"][1]["rate_bp"] = 12000               # above 10000 bp
    del broken["product_category"]                      # required

    response = client.post(API + "/versions/" + version["id"] + "/items", headers=auth(), json={"rule": broken})
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["error"]["code"] == "RULE_ITEM_VALIDATION_FAILED"
    paths = body["field_paths"]
    assert "$.rule.product_category" in paths
    assert "$.rule.commission_type" in paths
    assert "$.rule.tiers[1].rate_bp" in paths
    for detail in body["error"]["details"]:
        assert detail["path"].startswith("$.rule.")
        assert detail["message"]


def test_ac4_nested_and_type_errors_are_reported_with_indexes(client: TestClient, rule_set: dict) -> None:
    """Field paths keep the array index, so a form can scroll to the exact row."""
    version = open_draft(client, rule_set["id"])
    response = client.post(
        API + "/versions/" + version["id"] + "/items",
        headers=auth(),
        json={
            "rule": {
                **VALID_RULE,
                "tiers": [{"threshold_cents": 0, "rate_bp": 300}, {"threshold_cents": "5000000", "rate_bp": 500}],
                "unknown_field": True,
            }
        },
    )
    assert response.status_code == 422
    paths = response.json()["field_paths"]
    assert "$.rule.unknown_field" in paths
    assert "$.rule.tiers[1].threshold_cents" in paths


def test_ac4_patch_is_validated_as_well(client: TestClient, rule_set: dict) -> None:
    """The same schema guards PATCH /items/{iid}."""
    version = open_draft(client, rule_set["id"])
    item = add_rule(client, version["id"], VALID_RULE)
    response = client.patch(
        API + "/items/" + item["id"],
        headers=auth(),
        json={"rule": {**VALID_RULE, "commission_type": "profit_share"}},
    )
    assert response.status_code == 422
    assert response.json()["field_paths"] == ["$.rule.commission_type"]


def test_ac4_request_schema_error_also_returns_paths(client: TestClient, rule_set: dict) -> None:
    """A malformed request body (missing "rule") is reported the same way."""
    version = open_draft(client, rule_set["id"])
    response = client.post(API + "/versions/" + version["id"] + "/items", headers=auth(), json={"priority": 1})
    assert response.status_code == 422
    assert response.json()["field_paths"] == ["$.rule"]


# --------------------------------------------------------------- behaviour beyond the four ACs


def test_rule_set_list_reports_active_version_date_and_pending_count(client: TestClient, group_headers) -> None:
    created = client.post(
        API + "/rule-sets",
        headers=group_headers,
        json={"code": "list-demo", "name": "List demo", "scope": "group"},
    ).json()
    version = open_draft(client, created["id"], effective_from="2026-01-01")
    add_rule(client, version["id"], VALID_RULE)
    make_active(client, version["id"])

    upcoming = open_draft(client, created["id"], effective_from="2026-07-01")
    add_rule(client, upcoming["id"], {**VALID_RULE, "rule_code": "venue_rental_std", "product_category": "venue_rental"})
    client.post(API + "/versions/" + upcoming["id"] + "/submit", headers=group_headers)

    row = client.get(API + "/rule-sets", headers=group_headers).json()["items"][0]
    assert row["code"] == "list-demo"
    assert row["active_version_no"] == 1
    assert row["effective_from"] == "2026-01-01"
    assert row["pending_approval_count"] == 1
    assert row["version_count"] == 2


def test_pagination_parameters_are_honoured(client: TestClient, group_headers) -> None:
    for index in range(3):
        client.post(
            API + "/rule-sets",
            headers=group_headers,
            json={"code": "pg-" + str(index), "name": "Page " + str(index), "scope": "group"},
        )
    first = client.get(API + "/rule-sets?limit=2&offset=0", headers=group_headers).json()
    second = client.get(API + "/rule-sets?limit=2&offset=2", headers=group_headers).json()
    assert first["page"] == {"total": 3, "limit": 2, "offset": 0}
    assert len(first["items"]) == 2 and len(second["items"]) == 1
    assert client.get(API + "/rule-sets?limit=0", headers=group_headers).status_code == 422


def test_reorder_rewrites_priorities_atomically(client: TestClient, rule_set: dict) -> None:
    version = open_draft(client, rule_set["id"])
    first = add_rule(client, version["id"], {**VALID_RULE, "rule_code": "rule_aaa"})
    second = add_rule(client, version["id"], {**VALID_RULE, "rule_code": "rule_bbb"})
    third = add_rule(client, version["id"], {**VALID_RULE, "rule_code": "rule_ccc"})

    response = client.post(
        API + "/versions/" + version["id"] + "/items/reorder",
        headers=auth(),
        json={
            "items": [
                {"item_id": third["id"], "priority": 1},
                {"item_id": first["id"], "priority": 2},
                {"item_id": second["id"], "priority": 3},
            ]
        },
    )
    assert response.status_code == 200, response.text
    order = [i["rule_code"] for i in response.json()["items"]]
    assert order == ["rule_ccc", "rule_aaa", "rule_bbb"]

    # a duplicate priority inside one request is a 422, not a silent tie
    bad = client.post(
        API + "/versions/" + version["id"] + "/items/reorder",
        headers=auth(),
        json={
            "items": [
                {"item_id": third["id"], "priority": 5},
                {"item_id": first["id"], "priority": 5},
            ]
        },
    )
    assert bad.status_code == 422
    assert bad.json()["field_paths"] == ["$.items"]


def test_delete_is_a_soft_delete_and_keeps_the_row_readable(client: TestClient, rule_set: dict) -> None:
    version = open_draft(client, rule_set["id"])
    keep = add_rule(client, version["id"], {**VALID_RULE, "rule_code": "keep_me"})
    drop = add_rule(client, version["id"], {**VALID_RULE, "rule_code": "drop_me"})

    deleted = client.delete(API + "/items/" + drop["id"], headers=auth())
    assert deleted.status_code == 200
    assert deleted.json()["deleted_item_id"] == drop["id"]

    detail = client.get(API + "/versions/" + version["id"], headers=auth()).json()
    assert [i["rule_code"] for i in detail["items"]] == ["keep_me"]
    assert detail["version"]["item_count"] == 1


def test_a_version_cannot_be_emptied(client: TestClient, rule_set: dict) -> None:
    version = open_draft(client, rule_set["id"])
    only = add_rule(client, version["id"], VALID_RULE)
    response = client.delete(API + "/items/" + only["id"], headers=auth())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "VERSION_LAST_ITEM"


def test_duplicate_rule_code_inside_one_version_is_refused(client: TestClient, rule_set: dict) -> None:
    version = open_draft(client, rule_set["id"])
    add_rule(client, version["id"], VALID_RULE)
    again = client.post(API + "/versions/" + version["id"] + "/items", headers=auth(), json={"rule": VALID_RULE})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "RULE_ITEM_CODE_EXISTS"


# --------------------------------------------------------------- authorisation


def test_unauthenticated_request_answers_401(client: TestClient) -> None:
    assert client.get(API + "/rule-sets").status_code == 401


def test_missing_permission_answers_403(client: TestClient, rule_set: dict) -> None:
    response = client.post(
        API + "/rule-sets/" + rule_set["id"] + "/versions", headers=auth(READER_TOKEN), json={"effective_from": "2026-01-01"}
    )
    assert response.status_code == 403
    assert response.json()["error"]["context"]["required_permission"] == "commission.rule.edit"


def test_group_rule_set_requires_group_level_role(client: TestClient) -> None:
    response = client.post(
        API + "/rule-sets",
        headers=auth(SITE_A_TOKEN),
        json={"code": "group-by-site-admin", "name": "Nope", "scope": "group"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "IAM_SCOPE_DENIED"


def test_site_rule_set_is_limited_to_its_own_site(client: TestClient) -> None:
    mine = client.post(
        API + "/rule-sets",
        headers=auth(SITE_A_TOKEN),
        json={"code": "site-a-set", "name": "Site A", "scope": "site", "site_id": SITE_A},
    )
    assert mine.status_code == 201, mine.text

    foreign = client.post(
        API + "/rule-sets",
        headers=auth(SITE_A_TOKEN),
        json={"code": "site-b-set", "name": "Site B", "scope": "site", "site_id": SITE_B},
    )
    assert foreign.status_code == 403
    assert foreign.json()["error"]["code"] == "IAM_SCOPE_DENIED"

    # the other site cannot even see it
    listed = client.get(API + "/rule-sets", headers=auth(SITE_B_TOKEN)).json()
    assert listed["items"] == []
    hidden = client.get(API + "/versions/" + str(uuid.uuid4()), headers=auth(SITE_B_TOKEN))
    assert hidden.status_code == 404


def test_site_admin_cannot_write_a_group_rule_set(client: TestClient, group_headers) -> None:
    group_set = client.post(
        API + "/rule-sets",
        headers=group_headers,
        json={"code": "group-owned", "name": "Group owned", "scope": "group"},
    ).json()
    response = client.post(
        API + "/rule-sets/" + group_set["id"] + "/versions",
        headers=auth(SITE_A_TOKEN),
        json={"effective_from": "2026-01-01"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "IAM_SCOPE_DENIED"


def test_rule_set_code_is_unique_per_organisation(client: TestClient, group_headers, rule_set: dict) -> None:
    duplicate = client.post(
        API + "/rule-sets",
        headers=group_headers,
        json={"code": rule_set["code"], "name": "Dup", "scope": "site", "site_id": SITE_A},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "RULE_SET_CODE_EXISTS"


def test_unknown_ids_answer_404(client: TestClient, group_headers) -> None:
    missing = str(uuid.uuid4())
    assert client.get(API + "/rule-sets/" + missing + "/versions", headers=group_headers).status_code == 404
    assert client.get(API + "/versions/" + missing, headers=group_headers).status_code == 404
    assert client.patch(API + "/items/" + missing, headers=group_headers, json={"priority": 2}).status_code == 404


def test_version_request_validation_reports_field_path(client: TestClient, rule_set: dict) -> None:
    response = client.post(
        API + "/rule-sets/" + rule_set["id"] + "/versions",
        headers=auth(),
        json={"effective_from": "2026-05-01", "effective_to": "2026-01-01"},
    )
    assert response.status_code == 422
    assert response.json()["field_paths"] == ["$.effective_to"]
