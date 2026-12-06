"""Initial DB-006 schema: notifications, dedup_windows, processed_events.

Revision ID: 0001_initial_notification
Revises:
Create Date: 2026-12-06 15:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_notification"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create notifications, dedup_windows, and processed_events tables."""
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("source_event_id", sa.String(length=64), nullable=False),
        sa.Column("com_type", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("target_route", sa.String(length=512), nullable=False),
        sa.Column("is_read", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("is_dismissed", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.UniqueConstraint("source_event_id", name="uq_notifications_source_event_id"),
    )
    op.create_index(
        "ix_notifications_active_order",
        "notifications",
        ["is_dismissed", "is_read", "created_at"],
        unique=False,
    )

    op.create_table(
        "dedup_windows",
        sa.Column("dedup_key", sa.String(length=255), primary_key=True, nullable=False),
        sa.Column("com_type", sa.String(length=16), nullable=False),
        sa.Column("notification_id", sa.String(length=36), nullable=False),
        sa.Column("window_expires_at", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("batch_count", sa.Integer(), nullable=False, server_default=sa.text("1")),
    )
    op.create_index(
        "ix_dedup_windows_com_type",
        "dedup_windows",
        ["com_type"],
        unique=False,
    )

    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("processed_at", sa.String(length=40), nullable=False),
    )


def downgrade() -> None:
    """Drop DB-006 tables and indexes."""
    op.drop_table("processed_events")
    op.drop_index("ix_dedup_windows_com_type", table_name="dedup_windows")
    op.drop_table("dedup_windows")
    op.drop_index("ix_notifications_active_order", table_name="notifications")
    op.drop_table("notifications")
