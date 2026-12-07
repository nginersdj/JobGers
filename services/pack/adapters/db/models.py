"""SQLAlchemy 2.x ORM models for DB-003 (SVC-003 pack-service)."""

from __future__ import annotations

from sqlalchemy import Float, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for SVC-003 DB-003 tables."""


class ApplicationPackRow(Base):
    """Versioned tailored Application Pack row (`application_packs`, DB-003)."""

    __tablename__ = "application_packs"
    __table_args__ = (
        UniqueConstraint("job_listing_id", "version_num", name="uq_application_packs_job_version"),
        Index("ix_application_packs_job_version", "job_listing_id", "version_num"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_listing_id: Mapped[str] = mapped_column(String(36), nullable=False)
    version_num: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Drafting")
    selected_bullet_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    resume_tex_source: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover_letter_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    recommended_skills_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    guidance_prompt: Mapped[str | None] = mapped_column(String(300), nullable=True)
    pdf_blob_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    llm_provider_used: Mapped[str] = mapped_column(String(128), nullable=False)
    token_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class AiUsageRecordRow(Base):
    """Per-call LLM token/cost log (`ai_usage_records`, DB-003, DEC-027)."""

    __tablename__ = "ai_usage_records"
    __table_args__ = (Index("ix_ai_usage_recorded_at", "recorded_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    pack_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    task: Mapped[str] = mapped_column(String(64), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    recorded_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ProcessedEventRow(Base):
    """Idempotency ledger for consumed events (`processed_events`, DB-003)."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    processed_at: Mapped[str] = mapped_column(String(40), nullable=False)


class PackIdempotencyRow(Base):
    """Idempotency cache for API-007 pack generation (`pack_idempotency`, DB-003)."""

    __tablename__ = "pack_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    pack_id: Mapped[str] = mapped_column(String(36), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
