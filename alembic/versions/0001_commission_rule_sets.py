"""commission rule sets, versions and rule rows

Revision ID: 0001_commission
Revises:
Create Date: 2026-11-28

Written for PostgreSQL 16 and kept portable to SQLite (used by the local run and
by the interface tests).  The unique constraint on (rule_set_id, open_slot) is
the database level guarantee that a rule set never has two draft or
pending_approval versions at the same time; rows in any other status store NULL
and NULLs are distinct.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001_commission"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "commission_rule_set",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("description", sa.String(length=512), nullable=True),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_rule_set_org_scope", "commission_rule_set", ["org_id", "scope"])
    op.create_index("ix_rule_set_code", "commission_rule_set", ["org_id", "code"])
    op.create_index("ix_commission_rule_set_org_id", "commission_rule_set", ["org_id"])
    op.create_index("ix_commission_rule_set_site_id", "commission_rule_set", ["site_id"])

    op.create_table(
        "commission_rule_set_version",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "rule_set_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("commission_rule_set.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("open_slot", sa.String(length=16), nullable=True),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("note", sa.String(length=512), nullable=True),
        sa.Column("copied_from_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.String(length=64), nullable=True),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("rule_set_id", "open_slot", name="uq_version_rule_set_open_slot"),
        sa.UniqueConstraint("rule_set_id", "version_no", name="uq_version_rule_set_version_no"),
    )
    op.create_index("ix_version_status_effective", "commission_rule_set_version", ["status", "effective_from"])
    op.create_index("ix_commission_rule_set_version_org_id", "commission_rule_set_version", ["org_id"])
    op.create_index("ix_commission_rule_set_version_site_id", "commission_rule_set_version", ["site_id"])

    op.create_table(
        "commission_rule_item",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "version_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("commission_rule_set_version.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("org_id", sa.String(length=64), nullable=False),
        sa.Column("site_id", sa.String(length=64), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("version_id", "rule_code", name="uq_item_version_rule_code"),
    )
    op.create_index("ix_item_version_priority", "commission_rule_item", ["version_id", "priority"])
    op.create_index("ix_commission_rule_item_org_id", "commission_rule_item", ["org_id"])
    op.create_index("ix_commission_rule_item_site_id", "commission_rule_item", ["site_id"])


def downgrade() -> None:
    op.drop_table("commission_rule_item")
    op.drop_table("commission_rule_set_version")
    op.drop_table("commission_rule_set")
