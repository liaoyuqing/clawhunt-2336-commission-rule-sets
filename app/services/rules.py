"""Business logic for commission rule sets and their versions.

The two 409 responses that this module produces are deliberately different and
carry different machine codes, because they come from different causes:

* VERSION_NOT_EDITABLE - the version exists but is not a draft (an active
  version, for instance): rule rows of a published version are immutable.
* VERSION_OPEN_EXISTS - a new draft cannot be opened because the rule set
  already has one draft or pending_approval version.

Both are 409 by contract, but the caller has to react differently, so the code
and the "context" object tell them apart.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Sequence

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.errors import ApiError, conflict, forbidden, not_found, validation_error
from app.db.models import (
    OPEN_SLOT_VALUE,
    OPEN_STATUSES,
    CommissionRuleItem,
    CommissionRuleSet,
    CommissionRuleSetVersion,
    RuleSetScope,
    VersionStatus,
)
from app.services.iam import Principal
from app.services.validator import payload_hash, validate_rule

PERMISSION_EDIT = "commission.rule.edit"
PERMISSION_READ = "commission.rule.read"


# --------------------------------------------------------------------------- helpers


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _require_read(principal: Principal) -> None:
    if PERMISSION_READ not in principal.permissions and PERMISSION_EDIT not in principal.permissions:
        raise forbidden(
            "IAM_PERMISSION_DENIED",
            "principal lacks permission " + PERMISSION_READ,
            context={"required_permission": PERMISSION_READ, "subject": principal.subject},
        )


def _require_edit(principal: Principal) -> None:
    if PERMISSION_EDIT not in principal.permissions:
        raise forbidden(
            "IAM_PERMISSION_DENIED",
            "principal lacks permission " + PERMISSION_EDIT,
            context={"required_permission": PERMISSION_EDIT, "subject": principal.subject},
        )


def _site_visible(principal: Principal, rule_set: CommissionRuleSet) -> bool:
    if rule_set.org_id != principal.org_id:
        return False
    if principal.is_group_level:
        return True
    if rule_set.scope == RuleSetScope.GROUP.value:
        return True
    return rule_set.site_id in principal.site_ids


def _writable(principal: Principal, rule_set: CommissionRuleSet) -> bool:
    """Group-wide rule sets need a group level role; a site rule set needs that site."""
    if rule_set.scope == RuleSetScope.GROUP.value:
        return principal.is_group_level
    return principal.is_group_level or rule_set.site_id in principal.site_ids


def _assert_writable(principal: Principal, rule_set: CommissionRuleSet) -> None:
    if not _writable(principal, rule_set):
        raise forbidden(
            "IAM_SCOPE_DENIED",
            "principal may not modify this rule set",
            context={
                "rule_set_scope": rule_set.scope,
                "rule_set_site_id": rule_set.site_id,
                "principal_site_ids": list(principal.site_ids),
                "principal_roles": list(principal.roles),
            },
        )


def _get_rule_set(db: Session, rule_set_id: uuid.UUID, principal: Principal) -> CommissionRuleSet:
    rule_set = db.get(CommissionRuleSet, rule_set_id)
    if rule_set is None or rule_set.deleted_at is not None or not _site_visible(principal, rule_set):
        raise not_found("RULE_SET_NOT_FOUND", "commission rule set not found")
    return rule_set


def _get_version(db: Session, version_id: uuid.UUID, principal: Principal) -> CommissionRuleSetVersion:
    version = db.get(CommissionRuleSetVersion, version_id)
    if version is None or version.deleted_at is not None:
        raise not_found("VERSION_NOT_FOUND", "rule set version not found")
    rule_set = db.get(CommissionRuleSet, version.rule_set_id)
    if rule_set is None or not _site_visible(principal, rule_set):
        raise not_found("VERSION_NOT_FOUND", "rule set version not found")
    return version


def _assert_draft(version: CommissionRuleSetVersion) -> None:
    """Rule rows may only be changed while the version is a draft."""
    if version.status != VersionStatus.DRAFT.value:
        raise conflict(
            "VERSION_NOT_EDITABLE",
            "rule rows can only be changed on a draft version; version "
            + str(version.version_no)
            + " is "
            + version.status,
            context={
                "version_id": str(version.id),
                "version_no": version.version_no,
                "status": version.status,
                "allowed_statuses": [VersionStatus.DRAFT.value],
            },
        )


def _active_version(db: Session, rule_set_id: uuid.UUID) -> CommissionRuleSetVersion | None:
    stmt = (
        select(CommissionRuleSetVersion)
        .where(
            CommissionRuleSetVersion.rule_set_id == rule_set_id,
            CommissionRuleSetVersion.status == VersionStatus.ACTIVE.value,
            CommissionRuleSetVersion.deleted_at.is_(None),
        )
        .order_by(CommissionRuleSetVersion.effective_from.desc(), CommissionRuleSetVersion.version_no.desc())
    )
    return db.scalars(stmt).first()


def _open_version(db: Session, rule_set_id: uuid.UUID) -> CommissionRuleSetVersion | None:
    stmt = select(CommissionRuleSetVersion).where(
        CommissionRuleSetVersion.rule_set_id == rule_set_id,
        CommissionRuleSetVersion.open_slot == OPEN_SLOT_VALUE,
        CommissionRuleSetVersion.deleted_at.is_(None),
    )
    return db.scalars(stmt).first()


def _item_count(db: Session, version_id: uuid.UUID) -> int:
    return int(
        db.scalar(
            select(func.count(CommissionRuleItem.id)).where(
                CommissionRuleItem.version_id == version_id,
                CommissionRuleItem.deleted_at.is_(None),
            )
        )
        or 0
    )


def _next_version_no(db: Session, rule_set_id: uuid.UUID) -> int:
    current = db.scalar(
        select(func.max(CommissionRuleSetVersion.version_no)).where(
            CommissionRuleSetVersion.rule_set_id == rule_set_id
        )
    )
    return int(current or 0) + 1


def _next_priority(db: Session, version_id: uuid.UUID) -> int:
    current = db.scalar(
        select(func.max(CommissionRuleItem.priority)).where(
            CommissionRuleItem.version_id == version_id,
            CommissionRuleItem.deleted_at.is_(None),
        )
    )
    return int(current or 0) + 1


# --------------------------------------------------------------------------- rule sets


def list_rule_sets(
    db: Session,
    principal: Principal,
    *,
    limit: int = 20,
    offset: int = 0,
    scope: str | None = None,
    site_id: str | None = None,
) -> tuple[list[dict], int]:
    _require_read(principal)
    stmt = select(CommissionRuleSet).where(
        CommissionRuleSet.org_id == principal.org_id,
        CommissionRuleSet.deleted_at.is_(None),
    )
    if not principal.is_group_level:
        stmt = stmt.where(
            (CommissionRuleSet.scope == RuleSetScope.GROUP.value)
            | (CommissionRuleSet.site_id.in_(principal.site_ids or ("",)))
        )
    if scope:
        stmt = stmt.where(CommissionRuleSet.scope == scope)
    if site_id:
        stmt = stmt.where(CommissionRuleSet.site_id == site_id)

    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        db.scalars(stmt.order_by(CommissionRuleSet.created_at.desc()).limit(limit).offset(offset)).all()
    )

    results: list[dict] = []
    for rule_set in rows:
        active = _active_version(db, rule_set.id)
        pending = int(
            db.scalar(
                select(func.count(CommissionRuleSetVersion.id)).where(
                    CommissionRuleSetVersion.rule_set_id == rule_set.id,
                    CommissionRuleSetVersion.status == VersionStatus.PENDING_APPROVAL.value,
                    CommissionRuleSetVersion.deleted_at.is_(None),
                )
            )
            or 0
        )
        version_count = int(
            db.scalar(
                select(func.count(CommissionRuleSetVersion.id)).where(
                    CommissionRuleSetVersion.rule_set_id == rule_set.id,
                    CommissionRuleSetVersion.deleted_at.is_(None),
                )
            )
            or 0
        )
        results.append(
            {
                "id": rule_set.id,
                "code": rule_set.code,
                "name": rule_set.name,
                "scope": rule_set.scope,
                "site_id": rule_set.site_id,
                "version_count": version_count,
                "active_version_no": active.version_no if active else None,
                "active_version_id": active.id if active else None,
                "effective_from": active.effective_from if active else None,
                "pending_approval_count": pending,
                "updated_at": rule_set.updated_at,
            }
        )
    return results, total


def create_rule_set(db: Session, principal: Principal, payload: Any) -> CommissionRuleSet:
    _require_edit(principal)
    if payload.scope == RuleSetScope.GROUP.value:
        if not principal.is_group_level:
            raise forbidden(
                "IAM_SCOPE_DENIED",
                "a group-wide rule set requires a group level role",
                context={"required": "group level role", "principal_roles": list(principal.roles)},
            )
        site_id = None
    else:
        if not payload.site_id:
            raise validation_error(
                "site_id is required when scope=site",
                [{"path": "$.site_id", "message": "field required for scope=site", "kind": "request_schema"}],
            )
        site_id = payload.site_id
        if not principal.is_group_level and site_id not in principal.site_ids:
            raise forbidden(
                "IAM_SCOPE_DENIED",
                "a site rule set may only be created for the principal's own site",
                context={"requested_site_id": site_id, "principal_site_ids": list(principal.site_ids)},
            )

    duplicate = db.scalars(
        select(CommissionRuleSet).where(
            CommissionRuleSet.org_id == principal.org_id,
            CommissionRuleSet.code == payload.code,
            CommissionRuleSet.deleted_at.is_(None),
        )
    ).first()
    if duplicate is not None:
        raise conflict(
            "RULE_SET_CODE_EXISTS",
            "a rule set with this code already exists in the organisation",
            context={"existing_rule_set_id": str(duplicate.id), "code": payload.code},
        )

    rule_set = CommissionRuleSet(
        code=payload.code,
        name=payload.name,
        description=payload.description,
        scope=payload.scope,
        org_id=principal.org_id,
        site_id=site_id,
        created_by=principal.subject,
    )
    db.add(rule_set)
    try:
        db.commit()
    except IntegrityError as exc:  # pragma: no cover - guarded by the duplicate check
        db.rollback()
        raise conflict("RULE_SET_CODE_EXISTS", "duplicate rule set code") from exc
    db.refresh(rule_set)
    return rule_set


# --------------------------------------------------------------------------- versions


def list_versions(
    db: Session, principal: Principal, rule_set_id: uuid.UUID, *, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int, CommissionRuleSet]:
    _require_read(principal)
    rule_set = _get_rule_set(db, rule_set_id, principal)
    stmt = select(CommissionRuleSetVersion).where(
        CommissionRuleSetVersion.rule_set_id == rule_set.id,
        CommissionRuleSetVersion.deleted_at.is_(None),
    )
    total = int(db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    versions = list(
        db.scalars(
            stmt.order_by(CommissionRuleSetVersion.version_no.desc()).limit(limit).offset(offset)
        ).all()
    )
    items = []
    for version in versions:
        items.append(_version_dict(db, version))
    return items, total, rule_set


def _version_dict(db: Session, version: CommissionRuleSetVersion) -> dict:
    return {
        "id": version.id,
        "rule_set_id": version.rule_set_id,
        "version_no": version.version_no,
        "status": version.status,
        "effective_from": version.effective_from,
        "effective_to": version.effective_to,
        "note": version.note,
        "copied_from_version_id": version.copied_from_version_id,
        "item_count": _item_count(db, version.id),
        "created_at": version.created_at,
        "created_by": version.created_by,
        "updated_at": version.updated_at,
    }


def create_version(db: Session, principal: Principal, rule_set_id: uuid.UUID, payload: Any) -> dict:
    _require_edit(principal)
    rule_set = _get_rule_set(db, rule_set_id, principal)
    _assert_writable(principal, rule_set)

    existing_open = _open_version(db, rule_set.id)
    if existing_open is not None:
        raise conflict(
            "VERSION_OPEN_EXISTS",
            "rule set already has a version waiting to be finished (version "
            + str(existing_open.version_no)
            + ", "
            + existing_open.status
            + ")",
            context={
                "rule_set_id": str(rule_set.id),
                "open_version_id": str(existing_open.id),
                "open_version_no": existing_open.version_no,
                "open_version_status": existing_open.status,
                "hint": "finish or discard the open version before creating a new draft",
            },
        )

    source: CommissionRuleSetVersion | None = None
    if payload.copy_from_version_id is not None:
        source = _get_version(db, payload.copy_from_version_id, principal)
        if source.rule_set_id != rule_set.id:
            raise validation_error(
                "copy_from_version_id must belong to the same rule set",
                [
                    {
                        "path": "$.copy_from_version_id",
                        "message": "version belongs to another rule set",
                        "kind": "reference",
                    }
                ],
            )
        if source.status not in {s.value for s in VersionStatus}:
            raise conflict("VERSION_NOT_COPYABLE", "source version cannot be copied")

    version = CommissionRuleSetVersion(
        rule_set_id=rule_set.id,
        version_no=_next_version_no(db, rule_set.id),
        status=VersionStatus.DRAFT.value,
        open_slot=OPEN_SLOT_VALUE,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
        note=payload.note,
        copied_from_version_id=source.id if source else None,
        org_id=rule_set.org_id,
        site_id=rule_set.site_id,
        created_by=principal.subject,
    )
    db.add(version)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        # The unique constraint on (rule_set_id, open_slot) is the authority:
        # two concurrent requests cannot both win, even if both passed the
        # check above.
        raise conflict(
            "VERSION_OPEN_EXISTS",
            "rule set already has a version waiting to be finished",
            context={"rule_set_id": str(rule_set.id)},
        ) from exc

    copied = 0
    if source is not None:
        source_items = db.scalars(
            select(CommissionRuleItem)
            .where(
                CommissionRuleItem.version_id == source.id,
                CommissionRuleItem.deleted_at.is_(None),
            )
            .order_by(CommissionRuleItem.priority)
        ).all()
        for item in source_items:
            db.add(
                CommissionRuleItem(
                    version_id=version.id,
                    priority=item.priority,
                    rule_code=item.rule_code,
                    payload=item.payload,
                    payload_hash=item.payload_hash,
                    org_id=item.org_id,
                    site_id=item.site_id,
                    created_by=principal.subject,
                )
            )
            copied += 1

    db.commit()
    db.refresh(version)
    result = _version_dict(db, version)
    result["copied_item_count"] = copied
    return result


def get_version_detail(db: Session, principal: Principal, version_id: uuid.UUID) -> dict:
    _require_read(principal)
    version = _get_version(db, version_id, principal)
    rule_set = db.get(CommissionRuleSet, version.rule_set_id)
    items = db.scalars(
        select(CommissionRuleItem)
        .where(CommissionRuleItem.version_id == version.id, CommissionRuleItem.deleted_at.is_(None))
        .order_by(CommissionRuleItem.priority, CommissionRuleItem.created_at)
    ).all()
    return {
        "version": _version_dict(db, version),
        "rule_set": {
            "id": rule_set.id,
            "code": rule_set.code,
            "name": rule_set.name,
            "description": rule_set.description,
            "scope": rule_set.scope,
            "org_id": rule_set.org_id,
            "site_id": rule_set.site_id,
            "created_at": rule_set.created_at,
            "created_by": rule_set.created_by,
            "updated_at": rule_set.updated_at,
        },
        "items": [_item_dict(item) for item in items],
    }


def _item_dict(item: CommissionRuleItem) -> dict:
    return {
        "id": item.id,
        "version_id": item.version_id,
        "priority": item.priority,
        "rule_code": item.rule_code,
        "rule": item.payload,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


# --------------------------------------------------------------------------- rule rows


def _validated_payload(rule: dict, *, prefix: str = "$.rule") -> tuple[dict, str]:
    problems = validate_rule(rule)
    if problems:
        raise validation_error(
            "rule row failed JSON Schema validation",
            [
                {
                    "path": prefix + problem["path"][1:],
                    "message": problem["message"],
                    "kind": problem["kind"],
                    "schema_path": problem["schema_path"],
                }
                for problem in problems
            ],
        )
    return rule, payload_hash(rule)


def add_item(db: Session, principal: Principal, version_id: uuid.UUID, payload: Any) -> dict:
    _require_edit(principal)
    version = _get_version(db, version_id, principal)
    rule_set = db.get(CommissionRuleSet, version.rule_set_id)
    _assert_writable(principal, rule_set)
    _assert_draft(version)

    rule, rule_hash = _validated_payload(payload.rule)
    rule_code = rule["rule_code"]
    duplicate = db.scalars(
        select(CommissionRuleItem).where(
            CommissionRuleItem.version_id == version.id,
            CommissionRuleItem.rule_code == rule_code,
            CommissionRuleItem.deleted_at.is_(None),
        )
    ).first()
    if duplicate is not None:
        raise conflict(
            "RULE_ITEM_CODE_EXISTS",
            "this version already has a rule row with rule_code " + rule_code,
            context={"rule_code": rule_code, "existing_item_id": str(duplicate.id)},
        )

    item = CommissionRuleItem(
        version_id=version.id,
        priority=payload.priority if payload.priority is not None else _next_priority(db, version.id),
        rule_code=rule_code,
        payload=rule,
        payload_hash=rule_hash,
        org_id=version.org_id,
        site_id=version.site_id,
        created_by=principal.subject,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return _item_dict(item)


def patch_item(db: Session, principal: Principal, item_id: uuid.UUID, payload: Any) -> dict:
    _require_edit(principal)
    item = db.get(CommissionRuleItem, item_id)
    if item is None or item.deleted_at is not None:
        raise not_found("RULE_ITEM_NOT_FOUND", "rule row not found")
    version = _get_version(db, item.version_id, principal)
    rule_set = db.get(CommissionRuleSet, version.rule_set_id)
    _assert_writable(principal, rule_set)
    _assert_draft(version)

    if payload.rule is not None:
        rule, rule_hash = _validated_payload(payload.rule)
        if rule["rule_code"] != item.rule_code:
            raise validation_error(
                "rule_code cannot be changed on an existing rule row",
                [{"path": "$.rule.rule_code", "message": "rule_code is immutable", "kind": "immutable"}],
            )
        item.payload = rule
        item.payload_hash = rule_hash
    if payload.priority is not None:
        clash = db.scalars(
            select(CommissionRuleItem).where(
                CommissionRuleItem.version_id == version.id,
                CommissionRuleItem.priority == payload.priority,
                CommissionRuleItem.id != item.id,
                CommissionRuleItem.deleted_at.is_(None),
            )
        ).first()
        if clash is not None and payload.rule is None:
            # swapping priorities is the normal case; let the caller pick a free
            # slot instead of silently keeping two rows on the same number
            raise conflict(
                "RULE_ITEM_PRIORITY_TAKEN",
                "another rule row already uses this priority",
                context={"priority": payload.priority, "existing_item_id": str(clash.id)},
            )
        item.priority = payload.priority
    db.commit()
    db.refresh(item)
    return _item_dict(item)


def delete_item(db: Session, principal: Principal, item_id: uuid.UUID) -> dict:
    _require_edit(principal)
    item = db.get(CommissionRuleItem, item_id)
    if item is None or item.deleted_at is not None:
        raise not_found("RULE_ITEM_NOT_FOUND", "rule row not found")
    version = _get_version(db, item.version_id, principal)
    rule_set = db.get(CommissionRuleSet, version.rule_set_id)
    _assert_writable(principal, rule_set)
    _assert_draft(version)

    if _item_count(db, version.id) <= 1:
        raise conflict(
            "VERSION_LAST_ITEM",
            "a version must keep at least one rule row; delete the version instead",
            context={"version_id": str(version.id)},
        )

    item.deleted_at = _now()  # soft delete
    db.commit()
    return {"deleted_item_id": str(item.id), "version_id": str(version.id), "deleted_at": item.deleted_at}


def reorder_items(db: Session, principal: Principal, version_id: uuid.UUID, payload: Any) -> dict:
    _require_edit(principal)
    version = _get_version(db, version_id, principal)
    rule_set = db.get(CommissionRuleSet, version.rule_set_id)
    _assert_writable(principal, rule_set)
    _assert_draft(version)

    requested = [entry.item_id for entry in payload.items]
    if len(set(requested)) != len(requested):
        raise validation_error(
            "item_id appears more than once in the reorder request",
            [{"path": "$.items", "message": "duplicate item_id", "kind": "request_schema"}],
        )

    existing = {
        item.id: item
        for item in db.scalars(
            select(CommissionRuleItem).where(
                CommissionRuleItem.version_id == version.id,
                CommissionRuleItem.deleted_at.is_(None),
            )
        ).all()
    }
    missing = [str(i) for i in requested if i not in existing]
    if missing:
        raise not_found("RULE_ITEM_NOT_FOUND", "rule rows not found in this version: " + ", ".join(missing))

    priorities = [entry.priority for entry in payload.items]
    if len(set(priorities)) != len(priorities):
        raise validation_error(
            "priority values must be unique inside one reorder request",
            [{"path": "$.items", "message": "duplicate priority", "kind": "request_schema"}],
        )

    for entry in payload.items:
        existing[entry.item_id].priority = entry.priority
    db.commit()

    refreshed = db.scalars(
        select(CommissionRuleItem)
        .where(CommissionRuleItem.version_id == version.id, CommissionRuleItem.deleted_at.is_(None))
        .order_by(CommissionRuleItem.priority)
    ).all()
    return {"version_id": str(version.id), "items": [_item_dict(item) for item in refreshed]}
