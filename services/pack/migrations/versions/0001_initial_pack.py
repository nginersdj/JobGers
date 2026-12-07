"""Initial DB-003 schema: application_packs, ai_usage_records, processed_events, pack_idempotency.

Revision ID: 0001_initial_pack
Revises:
Create Date: 2026-12-07 07:30:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_pack"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create DB-003 tables, unique constraints, and indexes."""
    op.create_table(
        "application_packs",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("job_listing_id", sa.String(length=36), nullable=False),
        sa.Column("version_num", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default=sa.text("'Drafting'")
        ),
        sa.Column(
            "selected_bullet_ids_json",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column("resume_tex_source", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("cover_letter_text", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column(
            "recommended_skills_json",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
        sa.Column("guidance_prompt", sa.String(length=300), nullable=True),
        sa.Column("pdf_blob_path", sa.String(length=512), nullable=True),
        sa.Column("llm_provider_used", sa.String(length=128), nullable=False),
        sa.Column("token_cost_usd", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.UniqueConstraint(
            "job_listing_id", "version_num", name="uq_application_packs_job_version"
        ),
    )
    op.create_index(
        "ix_application_packs_job_version",
        "application_packs",
        ["job_listing_id", "version_num"],
        unique=False,
    )

    op.create_table(
        "ai_usage_records",
        sa.Column("id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("pack_id", sa.String(length=36), nullable=True),
        sa.Column("task", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default=sa.text("0.0")),
        sa.Column("recorded_at", sa.String(length=40), nullable=False),
    )
    op.create_index(
        "ix_ai_usage_recorded_at",
        "ai_usage_records",
        ["recorded_at"],
        unique=False,
    )

    op.create_table(
        "processed_events",
        sa.Column("event_id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("processed_at", sa.String(length=40), nullable=False),
    )

    op.create_table(
        "pack_idempotency",
        sa.Column("idempotency_key", sa.String(length=128), primary_key=True, nullable=False),
        sa.Column("pack_id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )


def downgrade() -> None:
    """Drop DB-003 tables and indexes."""
    op.drop_table("pack_idempotency")
    op.drop_table("processed_events")
    op.drop_index("ix_ai_usage_recorded_at", table_name="ai_usage_records")
    op.drop_table("ai_usage_records")
    op.drop_index("ix_application_packs_job_version", table_name="application_packs")
    op.drop_table("application_packs")
