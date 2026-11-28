"""HTTP layer of the commission rule-set module.

Every route is mounted under /api/admin/commission.  Request/response shapes stay
in app.schemas, the state machine lives in app.services; these handlers only do
dependency wiring, paging parameters and status codes.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.rule_sets import (
    PageMeta,
    ReorderRequest,
    RuleItemCreate,
    RuleItemOut,
    RuleItemUpdate,
    RuleSetCreate,
    RuleSetListResponse,
    RuleSetOut,
    VersionCreate,
    VersionDetailOut,
    VersionListResponse,
    VersionOut,
)
from app.services import lifecycle, rules
from app.services.iam import CurrentPrincipal, Principal

router = APIRouter(prefix="/api/admin/commission", tags=["commission-rule-sets"])

SessionDep = Annotated[Session, Depends(get_db)]


def _page(total: int, limit: int, offset: int) -> PageMeta:
    return PageMeta(total=total, limit=limit, offset=offset)


@router.get("/rule-sets", response_model=RuleSetListResponse, summary="List commission rule sets")
def list_rule_sets(
    db: SessionDep,
    principal: CurrentPrincipal,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    scope: Annotated[str | None, Query(pattern="^(group|site)$")] = None,
    site_id: Annotated[str | None, Query(max_length=64)] = None,
) -> RuleSetListResponse:
    """Each row carries the effective version number and date plus the number of
    versions waiting for approval."""
    items, total = rules.list_rule_sets(
        db, principal, limit=limit, offset=offset, scope=scope, site_id=site_id
    )
    return RuleSetListResponse(items=items, page=_page(total, limit, offset))


@router.post(
    "/rule-sets",
    response_model=RuleSetOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a rule set (group-wide or for one site)",
)
def create_rule_set(payload: RuleSetCreate, db: SessionDep, principal: CurrentPrincipal) -> RuleSetOut:
    rule_set = rules.create_rule_set(db, principal, payload)
    return RuleSetOut.model_validate(rule_set)


@router.get(
    "/rule-sets/{rule_set_id}/versions",
    response_model=VersionListResponse,
    summary="List the versions of one rule set",
)
def list_versions(
    rule_set_id: uuid.UUID,
    db: SessionDep,
    principal: CurrentPrincipal,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VersionListResponse:
    items, total, _ = rules.list_versions(db, principal, rule_set_id, limit=limit, offset=offset)
    return VersionListResponse(items=items, page=_page(total, limit, offset))


@router.post(
    "/rule-sets/{rule_set_id}/versions",
    response_model=VersionOut,
    status_code=status.HTTP_201_CREATED,
    summary="Open a new draft version (optionally copying another version)",
    responses={
        409: {
            "description": "the rule set already has a draft or pending_approval version",
            "content": {
                "application/json": {
                    "example": {
                        "error": {
                            "code": "VERSION_OPEN_EXISTS",
                            "message": "rule set already has a version waiting to be finished",
                            "context": {"open_version_no": 3, "open_version_status": "draft"},
                        }
                    }
                }
            },
        }
    },
)
def create_version(
    rule_set_id: uuid.UUID, payload: VersionCreate, db: SessionDep, principal: CurrentPrincipal
) -> VersionOut:
    result = rules.create_version(db, principal, rule_set_id, payload)
    return VersionOut.model_validate(result)


@router.get("/versions/{version_id}", response_model=VersionDetailOut, summary="Version detail with all rule rows")
def get_version(version_id: uuid.UUID, db: SessionDep, principal: CurrentPrincipal) -> VersionDetailOut:
    return VersionDetailOut.model_validate(rules.get_version_detail(db, principal, version_id))


@router.post(
    "/versions/{version_id}/items",
    response_model=RuleItemOut,
    status_code=status.HTTP_201_CREATED,
    summary="Append a rule row to a draft version",
    responses={
        409: {"description": "the version is not a draft"},
        422: {"description": "the rule body failed JSON Schema validation; field paths are returned"},
    },
)
def create_item(
    version_id: uuid.UUID, payload: RuleItemCreate, db: SessionDep, principal: CurrentPrincipal
) -> RuleItemOut:
    return RuleItemOut.model_validate(rules.add_item(db, principal, version_id, payload))


@router.patch("/items/{item_id}", response_model=RuleItemOut, summary="Update one rule row of a draft version")
def update_item(
    item_id: uuid.UUID, payload: RuleItemUpdate, db: SessionDep, principal: CurrentPrincipal
) -> RuleItemOut:
    return RuleItemOut.model_validate(rules.patch_item(db, principal, item_id, payload))


@router.delete("/items/{item_id}", status_code=status.HTTP_200_OK, summary="Soft delete one rule row of a draft version")
def delete_item(item_id: uuid.UUID, db: SessionDep, principal: CurrentPrincipal) -> dict:
    return rules.delete_item(db, principal, item_id)


@router.post(
    "/versions/{version_id}/items/reorder",
    summary="Rewrite the priority of several rule rows in one call",
)
def reorder_items(
    version_id: uuid.UUID, payload: ReorderRequest, db: SessionDep, principal: CurrentPrincipal
) -> dict:
    return rules.reorder_items(db, principal, version_id, payload)


# --------------------------------------------------------------------- auxiliary
# Not part of the order's endpoint list; needed to reach the active state that
# AC1 exercises and to keep the open-slot invariant usable end to end.


@router.post("/versions/{version_id}/submit", response_model=VersionOut, summary="(aux) draft -> pending_approval")
def submit_version(version_id: uuid.UUID, db: SessionDep, principal: CurrentPrincipal) -> VersionOut:
    return VersionOut.model_validate(lifecycle.submit_for_approval(db, principal, version_id))


@router.post("/versions/{version_id}/approve", response_model=VersionOut, summary="(aux) pending_approval -> active")
def approve_version(version_id: uuid.UUID, db: SessionDep, principal: CurrentPrincipal) -> VersionOut:
    return VersionOut.model_validate(lifecycle.approve(db, principal, version_id))


@router.delete("/versions/{version_id}", status_code=status.HTTP_200_OK, summary="(aux) discard a draft version")
def discard_version(version_id: uuid.UUID, db: SessionDep, principal: CurrentPrincipal) -> dict:
    return lifecycle.discard(db, principal, version_id)
