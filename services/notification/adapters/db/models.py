"""SQLAlchemy 2.x ORM models for DB-006 (notification-service)."""

from __future__ import annotations

from sqlalchemy import Index, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for DB-006 tables."""


class NotificationRow(Base):
    """In-product notification banner table (`notifications`)."""

    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_active_order", "is_dismissed", "is_read", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_event_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    com_type: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    target_route: Mapped[str] = mapped_column(String(512), nullable=False)
    is_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_dismissed: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)


class DedupWindowRow(Base):
    """Frequency-cap deduplication table (`dedup_windows`) for COM-001..COM-005."""

    __tablename__ = "dedup_windows"
    __table_args__ = (Index("ix_dedup_windows_com_type", "com_type"),)

    dedup_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    com_type: Mapped[str] = mapped_column(String(16), nullable=False)
    notification_id: Mapped[str] = mapped_column(String(36), nullable=False)
    window_expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    batch_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )


class ProcessedEventRow(Base):
    """Idempotency ledger for consumed events (`processed_events`)."""

    __tablename__ = "processed_events"

    event_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    processed_at: Mapped[str] = mapped_column(String(40), nullable=False)
