"""ORM models for the commission rule-set module."""
from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, OrgScopeMixin, TimestampMixin, UuidPkMixin


class RuleSetScope(str, enum.Enum):
    """Group-wide rule sets apply to every site, site rule sets only to one."""

    GROUP = "group"
    SITE = "site"


class VersionStatus(str, enum.Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    ACTIVE = "active"
    ARCHIVED = "archived"


#: Statuses that occupy the single "open slot" of a rule set.  The database
#: enforces at most one of them per rule set through a unique constraint on
#: (rule_set_id, open_slot); every other status stores NULL, and NULLs are
#: distinct in both PostgreSQL and SQLite, so the slot is released on its own.
OPEN_STATUSES: frozenset[str] = frozenset(
    {VersionStatus.DRAFT.value, VersionStatus.PENDING_APPROVAL.value}
)
OPEN_SLOT_VALUE = "open"


class CommissionRuleSet(UuidPkMixin, OrgScopeMixin, TimestampMixin, Base):
    __tablename__ = "commission_rule_set"

    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str | None] = mapped_column(String(512), nullable=True)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default=RuleSetScope.SITE.value)

    versions: Mapped[list["CommissionRuleSetVersion"]] = relationship(
        back_populates="rule_set",
        cascade="all, delete-orphan",
        order_by="CommissionRuleSetVersion.version_no",
    )

    __table_args__ = (
        Index("ix_rule_set_org_scope", "org_id", "scope"),
        Index("ix_rule_set_code", "org_id", "code"),
    )


class CommissionRuleSetVersion(UuidPkMixin, OrgScopeMixin, TimestampMixin, Base):
    __tablename__ = "commission_rule_set_version"

    rule_set_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("commission_rule_set.id", ondelete="CASCADE"), nullable=False
    )
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    open_slot: Mapped[str | None] = mapped_column(String(16), nullable=True, default=None)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str | None] = mapped_column(String(512), nullable=True)
    copied_from_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[str | None] = mapped_column(String(64), nullable=True)

    rule_set: Mapped[CommissionRuleSet] = relationship(back_populates="versions")
    items: Mapped[list["CommissionRuleItem"]] = relationship(
        back_populates="version",
        cascade="all, delete-orphan",
        order_by="CommissionRuleItem.priority",
    )

    __table_args__ = (
        # One open (draft / pending_approval) version per rule set.
        UniqueConstraint("rule_set_id", "open_slot", name="uq_version_rule_set_open_slot"),
        UniqueConstraint("rule_set_id", "version_no", name="uq_version_rule_set_version_no"),
        Index("ix_version_status_effective", "status", "effective_from"),
    )


class CommissionRuleItem(UuidPkMixin, OrgScopeMixin, TimestampMixin, Base):
    __tablename__ = "commission_rule_item"

    version_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("commission_rule_set_version.id", ondelete="CASCADE"),
        nullable=False,
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    payload_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    version: Mapped[CommissionRuleSetVersion] = relationship(back_populates="items")

    __table_args__ = (
        UniqueConstraint("version_id", "rule_code", name="uq_item_version_rule_code"),
        Index("ix_item_version_priority", "version_id", "priority"),
    )
