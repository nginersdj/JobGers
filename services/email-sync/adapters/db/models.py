"""SQLAlchemy 2.x ORM models for DB-005 (SVC-005 email-sync-service)."""

from __future__ import annotations

from sqlalchemy import Float, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for SVC-005 DB-005 tables."""


class EmailConnectionRow(Base):
    """Read-only email connection metadata (`email_connections`, DB-005, SEC-002)."""

    __tablename__ = "email_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    adapter_type: Mapped[str] = mapped_column(String(24), nullable=False, default="imap")
    email_address: Mapped[str] = mapped_column(String(320), nullable=False)
    imap_host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Connected")
    last_checked_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class EmailScanEventRow(Base):
    """Scanned email classification & review record (`email_scan_events`, DB-005)."""

    __tablename__ = "email_scan_events"
    __table_args__ = (
        UniqueConstraint("provider_message_id", name="uq_email_scan_events_provider_message_id"),
        Index("ix_email_scan_events_match_status_received_at", "match_status", "received_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    provider_message_id: Mapped[str] = mapped_column(String(512), nullable=False)
    sender: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False)
    received_at: Mapped[str] = mapped_column(String(40), nullable=False)
    snippet: Mapped[str] = mapped_column(String(400), nullable=False)
    detected_status: Mapped[str | None] = mapped_column(String(24), nullable=True)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    match_status: Mapped[str] = mapped_column(String(24), nullable=False)
    matched_application_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    candidate_company: Mapped[str | None] = mapped_column(String(150), nullable=True)
    candidate_app_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")


class OutboxEventRow(Base):
    """Transactional outbox table (`outbox_events`, ADR-005)."""

    __tablename__ = "outbox_events"

    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(120), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(36), nullable=False)
    occurred_at: Mapped[str] = mapped_column(String(40), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")


class ProcessedEventRow(Base):
    """Idempotency ledger for consumed events (`processed_events`)."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    processed_at: Mapped[str] = mapped_column(String(40), nullable=False)
