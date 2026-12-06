"""SQLAlchemy 2.x ORM models and SQLite FTS5 virtual table DDL for DB-002."""

from __future__ import annotations

from sqlalchemy import DDL, ForeignKey, Index, Integer, String, Text, event
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

FTS5_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS job_listings_fts USING fts5(
        title,
        company,
        location_india,
        content='job_listings',
        content_rowid='rowid'
    )
    """.strip(),
    """
    CREATE TRIGGER IF NOT EXISTS job_listings_fts_ai AFTER INSERT ON job_listings BEGIN
        INSERT INTO job_listings_fts(rowid, title, company, location_india)
        VALUES (new.rowid, new.title, new.company, new.location_india);
    END
    """.strip(),
    """
    CREATE TRIGGER IF NOT EXISTS job_listings_fts_ad AFTER DELETE ON job_listings BEGIN
        INSERT INTO job_listings_fts(job_listings_fts, rowid, title, company, location_india)
        VALUES ('delete', old.rowid, old.title, old.company, old.location_india);
    END
    """.strip(),
    """
    CREATE TRIGGER IF NOT EXISTS job_listings_fts_au AFTER UPDATE ON job_listings BEGIN
        INSERT INTO job_listings_fts(job_listings_fts, rowid, title, company, location_india)
        VALUES ('delete', old.rowid, old.title, old.company, old.location_india);
        INSERT INTO job_listings_fts(rowid, title, company, location_india)
        VALUES (new.rowid, new.title, new.company, new.location_india);
    END
    """.strip(),
)


class Base(DeclarativeBase):
    """Declarative base for SVC-002 DB-002 tables."""


class JobSourceRow(Base):
    """Watched job source row (`job_sources`, DB-002)."""

    __tablename__ = "job_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    company_name: Mapped[str] = mapped_column(String(120), nullable=False)
    source_url: Mapped[str] = mapped_column(String(2048), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="Active")
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_checked_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class JobListingRow(Base):
    """Deduplicated job listing row (`job_listings`, DB-002)."""

    __tablename__ = "job_listings"
    __table_args__ = (
        Index("ix_job_listings_url_hash_first_seen", "dedup_url_hash", "first_seen_at"),
        Index("ix_job_listings_composite_first_seen", "dedup_composite_key", "first_seen_at"),
        Index("ix_job_listings_status_first_seen", "status", "first_seen_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("job_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    dedup_url_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    dedup_composite_key: Mapped[str] = mapped_column(String(512), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    company: Mapped[str] = mapped_column(String(150), nullable=False)
    location_india: Mapped[str] = mapped_column(String(120), nullable=False)
    salary_inr_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_inr_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    job_url: Mapped[str] = mapped_column(Text, nullable=False)
    description_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="New")
    first_seen_at: Mapped[str] = mapped_column(String(40), nullable=False)
    archived_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


for _stmt in FTS5_DDL_STATEMENTS:
    event.listen(
        JobListingRow.__table__,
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


class SourceIdempotencyRow(Base):
    """Idempotency cache for API-004 `POST /v1/sources` (`source_idempotency`)."""

    __tablename__ = "source_idempotency"

    idempotency_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(36), nullable=False)
    response_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
