"""SQLAlchemy 2.x ORM models for DB-001 (data/profile/service.db)."""

from __future__ import annotations

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for SVC-001 DB-001 tables."""


class MasterProfileRow(Base):
    """Persistent row for MasterProfile (Tech PRD §9.2)."""

    __tablename__ = "master_profiles"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20), nullable=True)
    target_titles_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    preferred_locations_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    experience_level: Mapped[str] = mapped_column(String(16), nullable=False)
    min_salary_inr: Mapped[int | None] = mapped_column(Integer, nullable=True)
    exclusions_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    source_blob_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)

    bullets: Mapped[list[ResumeBulletRow]] = relationship(
        back_populates="profile",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ResumeBulletRow(Base):
    """Persistent row for canonical ResumeBullet (Tech PRD §9.2, BR-001)."""

    __tablename__ = "resume_bullets"
    __table_args__ = (
        Index(
            "ix_resume_bullets_profile_section_sort",
            "profile_id",
            "section_type",
            "sort_order",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("master_profiles.id", ondelete="CASCADE"),
        nullable=False,
    )
    section_type: Mapped[str] = mapped_column(String(24), nullable=False)
    org_or_title: Mapped[str] = mapped_column(String(200), nullable=False)
    date_range: Mapped[str | None] = mapped_column(String(60), nullable=True)
    content_text: Mapped[str] = mapped_column(String(1000), nullable=False)
    skills_tags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    profile: Mapped[MasterProfileRow] = relationship(back_populates="bullets")


class OutboxEventRow(Base):
    """Transactional outbox table for SVC-001 (ADR-005)."""

    __tablename__ = "outbox_events"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")


class UploadIdempotencyRow(Base):
    """Idempotency store for API-002 POST /v1/profile/resume/upload."""

    __tablename__ = "upload_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    bullets_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
