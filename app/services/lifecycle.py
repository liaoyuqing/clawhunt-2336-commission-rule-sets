"""Version state transitions.

The order only asks for the configuration endpoints (draft creation and rule
row editing), but a draft is useless unless something can move it forward, and
the acceptance criteria need an ACTIVE version to be refused.  These two
transitions are therefore implemented here, and marked in the README as
auxiliary endpoints outside the order's endpoint list.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import conflict, forbidden, not_found
from app.db.models import (
    OPEN_SLOT_VALUE,
    CommissionRuleItem,
    CommissionRuleSet,
    CommissionRuleSetVersion,
    VersionStatus,
)
from app.services.iam import Principal
from app.services.rules import _active_version, _get_version, _require_edit, _site_visible, _version_dict


def submit_for_approval(db: Session, principal: Principal, version_id: uuid.UUID) -> dict:
    """draft -> pending_approval (keeps the rule set's open slot occupied)."""
    _require_edit(principal)
    version = _get_version(db, version_id, principal)
    if version.status != VersionStatus.DRAFT.value:
        raise conflict(
            "VERSION_NOT_EDITABLE",
            "only a draft version can be submitted for approval; this one is " + version.status,
            context={"version_id": str(version.id), "status": version.status},
        )
    if not db.scalars(
        select(CommissionRuleItem).where(
            CommissionRuleItem.version_id == version.id, CommissionRuleItem.deleted_at.is_(None)
        )
    ).first():
        raise conflict(
            "VERSION_EMPTY",
            "cannot submit a version without rule rows",
            context={"version_id": str(version.id)},
        )
    version.status = VersionStatus.PENDING_APPROVAL.value
    version.open_slot = OPEN_SLOT_VALUE
    db.commit()
    db.refresh(version)
    return _version_dict(db, version)


def approve(db: Session, principal: Principal, version_id: uuid.UUID) -> dict:
    """pending_approval -> active.

    The previously active version of the same rule set becomes archived, and the
    new one releases the open slot so a fresh draft can be created.
    """
    _require_edit(principal)
    version = _get_version(db, version_id, principal)
    if version.status != VersionStatus.PENDING_APPROVAL.value:
        raise conflict(
            "VERSION_NOT_APPROVABLE",
            "only a pending_approval version can be approved; this one is " + version.status,
            context={"version_id": str(version.id), "status": version.status},
        )
    if not principal.is_group_level:
        raise forbidden(
            "IAM_SCOPE_DENIED",
            "approving a version requires a group level role",
            context={"principal_roles": list(principal.roles)},
        )
    today = date.today()
    if version.effective_from > today:
        raise conflict(
            "VERSION_EFFECTIVE_IN_FUTURE",
            "the version cannot be activated before its effective date",
            context={
                "effective_from": version.effective_from.isoformat(),
                "today": today.isoformat(),
            },
        )

    previous = _active_version(db, version.rule_set_id)
    if previous is not None and previous.id != version.id:
        previous.status = VersionStatus.ARCHIVED.value
        previous.open_slot = None
        if previous.effective_to is None:
            previous.effective_to = version.effective_from

    version.status = VersionStatus.ACTIVE.value
    version.open_slot = None
    version.published_at = datetime.now(timezone.utc)
    version.published_by = principal.subject
    db.commit()
    db.refresh(version)
    return _version_dict(db, version)


def discard(db: Session, principal: Principal, version_id: uuid.UUID) -> dict:
    """Drop a draft (or pending_approval) version and free the open slot."""
    _require_edit(principal)
    version = _get_version(db, version_id, principal)
    if version.status not in {VersionStatus.DRAFT.value, VersionStatus.PENDING_APPROVAL.value}:
        raise conflict(
            "VERSION_NOT_DISCARDABLE",
            "only a draft or pending_approval version can be discarded; this one is " + version.status,
            context={"version_id": str(version.id), "status": version.status},
        )
    version.deleted_at = datetime.now(timezone.utc)
    version.open_slot = None
    db.commit()
    return {"discarded_version_id": str(version.id), "rule_set_id": str(version.rule_set_id)}
