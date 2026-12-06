"""Initial DB-002 schema: job_sources, job_listings (+ FTS5), outbox, processed, idempotency.

Revision ID: 0001_initial_discovery
Revises:
Create Date: 2026-12-06 16:45:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from services.discovery.adapters.db.models import FTS5_DDL_STATEMENTS

revision: str = "0001_initial_discovery"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create DB-002 tables, indexes, and FTS5 virtual table + triggers."""
    op.create_table(
        "job_sources",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("company_name", sa.String(length=120), nullable=False),
        sa.Column("source_url", sa.String(length=2048), nullable=False),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default=sa.text("'Active'")
        ),
        sa.Column(
            "consecutive_failures",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("last_checked_at", sa.String(length=40), nullable=True),
        sa.UniqueConstraint("source_url", name="uq_job_sources_source_url"),
    )

    op.create_table(
        "job_listings",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column(
            "source_id",
            sa.String(length=36),
            sa.ForeignKey("job_sources.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("dedup_url_hash", sa.String(length=64), nullable=False),
        sa.Column("dedup_composite_key", sa.String(length=512), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("company", sa.String(length=150), nullable=False),
        sa.Column("location_india", sa.String(length=120), nullable=False),
        sa.Column("salary_inr_min", sa.Integer(), nullable=True),
        sa.Column("salary_inr_max", sa.Integer(), nullable=True),
        sa.Column("job_url", sa.Text(), nullable=False),
        sa.Column("description_text", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default=sa.text("'New'")),
        sa.Column("first_seen_at", sa.String(length=40), nullable=False),
        sa.Column("archived_at", sa.String(length=40), nullable=True),
    )
    op.create_index(
        "ix_job_listings_url_hash_first_seen",
        "job_listings",
        ["dedup_url_hash", "first_seen_at"],
        unique=False,
    )
    op.create_index(
        "ix_job_listings_composite_first_seen",
        "job_listings",
        ["dedup_composite_key", "first_seen_at"],
        unique=False,
    )
    op.create_index(
        "ix_job_listings_status_first_seen",
        "job_listings",
        ["status", "first_seen_at"],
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
        "source_idempotency",
        sa.Column("idempotency_key", sa.String(length=128), primary_key=True, nullable=False),
        sa.Column("source_id", sa.String(length=36), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )


def downgrade() -> None:
    """Drop DB-002 tables, indexes, triggers, and FTS5 virtual table."""
    op.drop_table("source_idempotency")
    op.drop_table("processed_events")
    op.drop_table("outbox_events")
    op.execute("DROP TRIGGER IF EXISTS job_listings_fts_au")
    op.execute("DROP TRIGGER IF EXISTS job_listings_fts_ad")
    op.execute("DROP TRIGGER IF EXISTS job_listings_fts_ai")
    op.execute("DROP TABLE IF EXISTS job_listings_fts")
    op.drop_index("ix_job_listings_status_first_seen", table_name="job_listings")
    op.drop_index("ix_job_listings_composite_first_seen", table_name="job_listings")
    op.drop_index("ix_job_listings_url_hash_first_seen", table_name="job_listings")
    op.drop_table("job_listings")
    op.drop_table("job_sources")
