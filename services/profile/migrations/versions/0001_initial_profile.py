"""Initial DB-001 schema for SVC-001 profile-service.

Revision ID: 0001_initial_profile
Revises:
Create Date: 2026-12-06 00:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_profile"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create master_profiles, resume_bullets, outbox_events, and upload_idempotency tables."""
    op.create_table(
        "master_profiles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("phone", sa.String(length=20), nullable=True),
        sa.Column("target_titles_json", sa.Text(), nullable=False),
        sa.Column("preferred_locations_json", sa.Text(), nullable=False),
        sa.Column("experience_level", sa.String(length=16), nullable=False),
        sa.Column("min_salary_inr", sa.Integer(), nullable=True),
        sa.Column("exclusions_json", sa.Text(), nullable=False),
        sa.Column("source_blob_path", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "resume_bullets",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("profile_id", sa.String(length=36), nullable=False),
        sa.Column("section_type", sa.String(length=24), nullable=False),
        sa.Column("org_or_title", sa.String(length=200), nullable=False),
        sa.Column("date_range", sa.String(length=60), nullable=True),
        sa.Column("content_text", sa.String(length=1000), nullable=False),
        sa.Column("skills_tags_json", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["profile_id"], ["master_profiles.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_resume_bullets_profile_section_sort",
        "resume_bullets",
        ["profile_id", "section_type", "sort_order"],
        unique=False,
    )

    op.create_table(
        "outbox_events",
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=120), nullable=False),
        sa.Column("correlation_id", sa.String(length=36), nullable=False),
        sa.Column("occurred_at", sa.String(length=40), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.PrimaryKeyConstraint("event_id"),
    )

    op.create_table(
        "upload_idempotency",
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("bullets_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint("idempotency_key"),
    )


def downgrade() -> None:
    """Drop DB-001 tables."""
    op.drop_table("upload_idempotency")
    op.drop_table("outbox_events")
    op.drop_index("ix_resume_bullets_profile_section_sort", table_name="resume_bullets")
    op.drop_table("resume_bullets")
    op.drop_table("master_profiles")
