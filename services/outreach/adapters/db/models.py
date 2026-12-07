"""SQLAlchemy 2.x ORM models for DB-007 (outreach-service)."""

from __future__ import annotations

from sqlalchemy import Index, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for SVC-007 DB-007 tables."""


class OutreachDraftRow(Base):
    """Cold outreach draft row (`outreach_drafts`, DB-007, Tech PRD §9.2)."""

    __tablename__ = "outreach_drafts"
    __table_args__ = (Index("ix_outreach_drafts_tracked_application_id", "tracked_application_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tracked_application_id: Mapped[str] = mapped_column(String(36), nullable=False)
    contacts_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    draft_message: Mapped[str] = mapped_column(Text, nullable=False)
    sent_manually_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class ProcessedEventRow(Base):
    """Idempotency ledger for consumed events (`processed_events`)."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    processed_at: Mapped[str] = mapped_column(String(40), nullable=False)


class OutreachIdempotencyRow(Base):
    """Idempotency cache for API-014 `POST /v1/outreach/discover` (`outreach_idempotency`)."""

    __tablename__ = "outreach_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    outreach_id: Mapped[str] = mapped_column(String(36), nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
