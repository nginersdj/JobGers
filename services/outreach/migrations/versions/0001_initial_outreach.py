"""Initial DB-007 schema: outreach_drafts, processed_events, outreach_idempotency.

Revision ID: 0001_initial_outreach
Revises:
Create Date: 2026-12-07 13:45:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_outreach"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create DB-007 tables and indexes."""
    op.create_table(
        "outreach_drafts",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("tracked_application_id", sa.String(length=36), nullable=False),
        sa.Column("contacts_json", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("draft_message", sa.Text(), nullable=False),
        sa.Column("sent_manually_at", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index(
        "ix_outreach_drafts_tracked_application_id",
        "outreach_drafts",
        ["tracked_application_id"],
        unique=False,
    )

    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("processed_at", sa.String(length=40), nullable=False),
    )

    op.create_table(
        "outreach_idempotency",
        sa.Column("idempotency_key", sa.String(length=128), primary_key=True, nullable=False),
        sa.Column("outreach_id", sa.String(length=36), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )


def downgrade() -> None:
    """Drop DB-007 tables and indexes."""
    op.drop_table("outreach_idempotency")
    op.drop_table("processed_events")
    op.drop_index("ix_outreach_drafts_tracked_application_id", table_name="outreach_drafts")
    op.drop_table("outreach_drafts")
