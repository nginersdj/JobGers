"""Initial DB-005 schema: email_connections, email_scan_events, outbox, processed.

Revision ID: 0001_initial_email_sync
Revises:
Create Date: 2026-12-07 13:45:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_email_sync"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create DB-005 tables and indexes."""
    op.create_table(
        "email_connections",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "adapter_type", sa.String(length=24), nullable=False, server_default=sa.text("'imap'")
        ),
        sa.Column("email_address", sa.String(length=320), nullable=False),
        sa.Column("imap_host", sa.String(length=255), nullable=True),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default=sa.text("'Connected'")
        ),
        sa.Column("last_checked_at", sa.String(length=40), nullable=True),
    )

    op.create_table(
        "email_scan_events",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("provider_message_id", sa.String(length=512), nullable=False),
        sa.Column("sender", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=500), nullable=False),
        sa.Column("received_at", sa.String(length=40), nullable=False),
        sa.Column("snippet", sa.String(length=400), nullable=False),
        sa.Column("detected_status", sa.String(length=24), nullable=True),
        sa.Column("confidence_score", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("match_status", sa.String(length=24), nullable=False),
        sa.Column("matched_application_id", sa.String(length=36), nullable=True),
        sa.Column("candidate_company", sa.String(length=150), nullable=True),
        sa.Column(
            "candidate_app_ids_json", sa.Text(), nullable=False, server_default=sa.text("'[]'")
        ),
        sa.UniqueConstraint(
            "provider_message_id",
            name="uq_email_scan_events_provider_message_id",
        ),
    )
    op.create_index(
        "ix_email_scan_events_match_status_received_at",
        "email_scan_events",
        ["match_status", "received_at"],
        unique=False,
    )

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


def downgrade() -> None:
    """Drop DB-005 tables and indexes."""
    op.drop_table("processed_events")
    op.drop_table("outbox_events")
    op.drop_index("ix_email_scan_events_match_status_received_at", table_name="email_scan_events")
    op.drop_table("email_scan_events")
    op.drop_table("email_connections")
