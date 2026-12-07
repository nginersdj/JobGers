"""SQLAlchemy 2.x ORM models and SQLite FTS5 virtual table DDL for DB-004."""

from __future__ import annotations

from sqlalchemy import DDL, Index, Integer, String, Text, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

FTS5_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS tracked_applications_fts USING fts5(
        company,
        role_title,
        notes,
        content='tracked_applications',
        content_rowid='rowid'
    )
    """.strip(),
    """
    CREATE TRIGGER IF NOT EXISTS tracked_applications_fts_ai
    AFTER INSERT ON tracked_applications BEGIN
        INSERT INTO tracked_applications_fts(rowid, company, role_title, notes)
        VALUES (new.rowid, new.company, new.role_title, new.notes);
    END
    """.strip(),
    """
    CREATE TRIGGER IF NOT EXISTS tracked_applications_fts_ad
    AFTER DELETE ON tracked_applications BEGIN
        INSERT INTO tracked_applications_fts(
            tracked_applications_fts, rowid, company, role_title, notes
        )
        VALUES ('delete', old.rowid, old.company, old.role_title, old.notes);
    END
    """.strip(),
    """
    CREATE TRIGGER IF NOT EXISTS tracked_applications_fts_au
    AFTER UPDATE ON tracked_applications BEGIN
        INSERT INTO tracked_applications_fts(
            tracked_applications_fts, rowid, company, role_title, notes
        )
        VALUES ('delete', old.rowid, old.company, old.role_title, old.notes);
        INSERT INTO tracked_applications_fts(rowid, company, role_title, notes)
        VALUES (new.rowid, new.company, new.role_title, new.notes);
    END
    """.strip(),
)


class Base(DeclarativeBase):
    """Declarative base for SVC-004 DB-004 tables."""


class TrackedApplicationRow(Base):
    """Confirmed application row (`tracked_applications`, DB-004, BR-004)."""

    __tablename__ = "tracked_applications"
    __table_args__ = (
        Index("ix_tracked_applications_company_role", "company", "role_title"),
        Index(
            "ix_tracked_applications_status_last_change",
            "status",
            "last_status_change_at",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    job_listing_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    application_pack_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    company: Mapped[str] = mapped_column(String(150), nullable=False)
    role_title: Mapped[str] = mapped_column(String(200), nullable=False)
    job_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    applied_at: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Applied")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    timeline_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    last_status_change_at: Mapped[str] = mapped_column(String(40), nullable=False)


for _stmt in FTS5_DDL_STATEMENTS:
    event.listen(
        TrackedApplicationRow.__table__,
        "after_create",
        DDL(_stmt).execute_if(dialect="sqlite"),
    )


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


class ApplicationIdempotencyRow(Base):
    """Idempotency cache for API-009 `POST /v1/applications` (`application_idempotency`)."""

    __tablename__ = "application_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    application_id: Mapped[str] = mapped_column(String(36), nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
