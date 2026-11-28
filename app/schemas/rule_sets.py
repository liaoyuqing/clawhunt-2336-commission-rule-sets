"""Request / response models for the commission rule-set endpoints."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RuleSetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    name: str = Field(min_length=1, max_length=128)
    description: str | None = Field(default=None, max_length=512)
    scope: Literal["group", "site"]
    site_id: str | None = Field(default=None, max_length=64, description="required when scope=site")

    @field_validator("site_id")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None


class RuleSetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    name: str
    description: str | None
    scope: str
    org_id: str
    site_id: str | None
    created_at: datetime
    created_by: str
    updated_at: datetime


class RuleSetListItem(BaseModel):
    """Row of GET /api/admin/commission/rule-sets."""

    id: uuid.UUID
    code: str
    name: str
    scope: str
    site_id: str | None
    version_count: int
    #: version number of the currently effective version, null when none is active
    active_version_no: int | None
    active_version_id: uuid.UUID | None
    #: effective date of the currently effective version
    effective_from: date | None
    #: number of versions waiting for approval (draft does not count)
    pending_approval_count: int
    updated_at: datetime


class PageMeta(BaseModel):
    total: int
    limit: int
    offset: int


class RuleSetListResponse(BaseModel):
    items: list[RuleSetListItem]
    page: PageMeta


class VersionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    effective_from: date
    effective_to: date | None = None
    note: str | None = Field(default=None, max_length=512)
    copy_from_version_id: uuid.UUID | None = None

    @field_validator("effective_to")
    @classmethod
    def _order(cls, value: date | None, info) -> date | None:
        start = info.data.get("effective_from")
        if value is not None and start is not None and value < start:
            raise ValueError("effective_to must not be earlier than effective_from")
        return value


class VersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    rule_set_id: uuid.UUID
    version_no: int
    status: str
    effective_from: date
    effective_to: date | None
    note: str | None
    copied_from_version_id: uuid.UUID | None
    item_count: int = 0
    #: how many rows were duplicated when this draft was created (0 otherwise)
    copied_item_count: int = 0
    created_at: datetime
    created_by: str
    updated_at: datetime


class VersionListResponse(BaseModel):
    items: list[VersionOut]
    page: PageMeta


class RuleItemCreate(BaseModel):
    """A rule row is a free-form JSON object validated against the JSON Schema."""

    model_config = ConfigDict(extra="forbid")

    priority: int | None = Field(default=None, ge=1, le=9999)
    #: the rule body itself; validated against commission-rule-item.schema.json
    rule: dict[str, Any]


class RuleItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: int | None = Field(default=None, ge=1, le=9999)
    rule: dict[str, Any] | None = None


class ReorderEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    priority: int = Field(ge=1, le=9999)


class ReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ReorderEntry] = Field(min_length=1, max_length=200)


class RuleItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_id: uuid.UUID
    priority: int
    rule_code: str
    rule: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class VersionDetailOut(BaseModel):
    version: VersionOut
    rule_set: RuleSetOut
    items: list[RuleItemOut]
