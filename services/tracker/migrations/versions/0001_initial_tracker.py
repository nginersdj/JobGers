"""Initial DB-004 schema: tracked_applications (+ FTS5), outbox, processed, idempotency.

Revision ID: 0001_initial_tracker
Revises:
Create Date: 2026-12-07 12:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from services.tracker.adapters.db.models import FTS5_DDL_STATEMENTS

revision: str = "0001_initial_tracker"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create DB-004 tables, indexes, and FTS5 virtual table + triggers."""
    op.create_table(
        "tracked_applications",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("job_listing_id", sa.String(length=36), nullable=True),
        sa.Column("application_pack_id", sa.String(length=36), nullable=True),
        sa.Column("company", sa.String(length=150), nullable=False),
        sa.Column("role_title", sa.String(length=200), nullable=False),
        sa.Column("job_url", sa.Text(), nullable=True),
        sa.Column("applied_at", sa.String(length=40), nullable=False),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default=sa.text("'Applied'")
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("timeline_json", sa.Text(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("last_status_change_at", sa.String(length=40), nullable=False),
    )
    op.create_index(
        "ix_tracked_applications_company_role",
        "tracked_applications",
        ["company", "role_title"],
        unique=False,
    )
    op.create_index(
        "ix_tracked_applications_status_last_change",
        "tracked_applications",
        ["status", "last_status_change_at"],
        unique=False,
    )

    for stmt in FTS5_DDL_STATEMENTS:
        op.execute(stmt)

    op.create_table(
        "outbox_events",
        sa.Column("event_id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("correlation_id", sa.String(length=36), nullable=False),
        sa.Column("occurred_at", sa.String(length=40), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default=sa.text("'pending'")
        ),
    )

    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("processed_at", sa.String(length=40), nullable=False),
    )

    op.create_table(
        "application_idempotency",
        sa.Column("idempotency_key", sa.String(length=128), primary_key=True, nullable=False),
        sa.Column("application_id", sa.String(length=36), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )


def downgrade() -> None:
    """Drop DB-004 tables, indexes, triggers, and FTS5 virtual table."""
    op.drop_table("application_idempotency")
    op.drop_table("processed_events")
    op.drop_table("outbox_events")
    op.execute("DROP TRIGGER IF EXISTS tracked_applications_fts_au")
    op.execute("DROP TRIGGER IF EXISTS tracked_applications_fts_ad")
    op.execute("DROP TRIGGER IF EXISTS tracked_applications_fts_ai")
    op.execute("DROP TABLE IF EXISTS tracked_applications_fts")
    op.drop_index("ix_tracked_applications_status_last_change", table_name="tracked_applications")
    op.drop_index("ix_tracked_applications_company_role", table_name="tracked_applications")
    op.drop_table("tracked_applications")
