"""Async SQLite WAL + FTS5 repository implementation for DB-002 (discovery-service)."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError
from jobgers_shared.outbox import OutboxEvent
from sqlalchemy import and_, delete, event, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.discovery.adapters.db.models import (
    JobListingRow,
    JobSourceRow,
    OutboxEventRow,
    ProcessedEventRow,
    SourceIdempotencyRow,
)
from services.discovery.domain.dedup import canonicalize_url
from services.discovery.domain.entities import (
    VALID_SOURCE_TYPES,
    JobListing,
    JobListingStatus,
    JobPage,
    JobSource,
    JobSourcePage,
    JobSourceStatus,
    SourceType,
)


def create_sqlite_engine(db_path: str | Path) -> AsyncEngine:
    """Create an async SQLite WAL engine with foreign keys and busy timeout enabled."""
    raw_path = str(db_path)
    if raw_path == ":memory:":
        url = "sqlite+aiosqlite:///:memory:"
    else:
        resolved = Path(raw_path).expanduser().resolve()
        resolved.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite+aiosqlite:///{resolved}"

    engine = create_async_engine(url, echo=False)

    @event.listens_for(engine.sync_engine, "connect")
    def _configure_sqlite_pragmas(dbapi_conn: Any, _connection_record: Any) -> None:
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA busy_timeout=5000;")
        cursor.close()

    return engine


def _format_iso_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_iso_utc(raw: str) -> datetime:
    parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _encode_cursor(payload: dict[str, str]) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _decode_cursor(cursor: str, required_keys: tuple[str, ...]) -> dict[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Cursor payload must be an object.")
        obj = cast(dict[str, Any], data)
        result: dict[str, str] = {}
        for key in required_keys:
            val = obj.get(key)
            if not isinstance(val, str) or not val:
                raise ValueError(f"Missing cursor key '{key}'.")
            result[key] = val
        return result
    except Exception as exc:
        raise DomainError(
            "INVALID_CURSOR",
            "Invalid pagination cursor.",
            status_code=400,
        ) from exc


def _build_fts_query(q: str) -> str | None:
    """Extract safe alphanumeric FTS5 prefix tokens (`\"tok\"*`) preventing syntax errors."""
    tokens = re.findall(r"[A-Za-z0-9]+", q)
    if not tokens:
        return None
    return " ".join(f'"{tok}"*' for tok in tokens)


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _row_to_source(row: JobSourceRow) -> JobSource:
    return JobSource(
        id=row.id,
        source_type=cast(SourceType, row.source_type),
        company_name=row.company_name,
        source_url=row.source_url,
        status=cast(JobSourceStatus, row.status),
        consecutive_failures=row.consecutive_failures,
        last_error=row.last_error,
        last_checked_at=(
            _parse_iso_utc(row.last_checked_at) if row.last_checked_at is not None else None
        ),
    )


def _row_to_listing(row: JobListingRow) -> JobListing:
    return JobListing(
        id=row.id,
        source_id=row.source_id,
        dedup_url_hash=row.dedup_url_hash,
        dedup_composite_key=row.dedup_composite_key,
        title=row.title,
        company=row.company,
        location_india=row.location_india,
        salary_inr_min=row.salary_inr_min,
        salary_inr_max=row.salary_inr_max,
        job_url=row.job_url,
        description_text=row.description_text,
        status=cast(JobListingStatus, row.status),
        first_seen_at=_parse_iso_utc(row.first_seen_at),
        archived_at=_parse_iso_utc(row.archived_at) if row.archived_at is not None else None,
    )


def _outbox_row_from_event(evt: OutboxEvent) -> OutboxEventRow:
    return OutboxEventRow(
        event_id=evt.event_id,
        event_type=evt.event_type,
        correlation_id=evt.correlation_id,
        occurred_at=_format_iso_utc(evt.occurred_at),
        payload_json=json.dumps(evt.payload),
        attempt_count=evt.attempt_count,
        status="pending",
    )


def _source_to_json(source: JobSource) -> str:
    return json.dumps(
        {
            "id": source.id,
            "source_type": source.source_type,
            "company_name": source.company_name,
            "source_url": source.source_url,
            "status": source.status,
            "consecutive_failures": source.consecutive_failures,
            "last_error": source.last_error,
            "last_checked_at": (
                _format_iso_utc(source.last_checked_at)
                if source.last_checked_at is not None
                else None
            ),
        }
    )


def _source_from_json(raw: str) -> JobSource:
    data = cast(dict[str, Any], json.loads(raw))
    last_checked = data.get("last_checked_at")
    return JobSource(
        id=str(data["id"]),
        source_type=cast(SourceType, str(data["source_type"])),
        company_name=str(data["company_name"]),
        source_url=str(data["source_url"]),
        status=cast(JobSourceStatus, str(data["status"])),
        consecutive_failures=int(data.get("consecutive_failures", 0)),
        last_error=str(data["last_error"]) if data.get("last_error") is not None else None,
        last_checked_at=_parse_iso_utc(str(last_checked)) if last_checked is not None else None,
    )


class SqlAlchemyDiscoveryRepository:
    """Async SQLAlchemy 2.x SQLite WAL + FTS5 repository for DB-002."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

    async def ping(self) -> bool:
        """Check database connectivity."""
        try:
            async with self._engine.connect() as conn:
                result = await conn.execute(text("SELECT 1"))
                return result.scalar_one() == 1
        except Exception:
            return False

    async def count_sources(self) -> int:
        """Return total number of watched job sources."""
        async with self._session_factory() as session:
            stmt = select(func.count(JobSourceRow.id))
            return int((await session.execute(stmt)).scalar_one())

    async def list_sources(
        self,
        *,
        limit: int = 100,
        cursor: str | None = None,
        status: JobSourceStatus | None = None,
    ) -> JobSourcePage:
        """List watched job sources with cursor pagination."""
        async with self._session_factory() as session:
            conditions: list[Any] = []
            if status is not None:
                conditions.append(JobSourceRow.status == status)
            if cursor is not None:
                cursor_id = _decode_cursor(cursor, ("i",))["i"]
                conditions.append(JobSourceRow.id > cursor_id)

            stmt = (
                select(JobSourceRow)
                .where(*conditions)
                .order_by(JobSourceRow.id.asc())
                .limit(limit + 1)
            )
            rows = list((await session.execute(stmt)).scalars().all())
            has_more = len(rows) > limit
            page_rows = rows[:limit]
            next_cursor = (
                _encode_cursor({"i": page_rows[-1].id}) if has_more and page_rows else None
            )
            return JobSourcePage(
                items=tuple(_row_to_source(row) for row in page_rows),
                next_cursor=next_cursor,
            )

    async def list_active_sources(self) -> list[JobSource]:
        """Return all `Active` watched job sources."""
        async with self._session_factory() as session:
            stmt = (
                select(JobSourceRow)
                .where(JobSourceRow.status == "Active")
                .order_by(JobSourceRow.id.asc())
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [_row_to_source(row) for row in rows]

    async def get_source(self, source_id: str) -> JobSource | None:
        """Fetch a single job source by primary key."""
        async with self._session_factory() as session:
            row = await session.get(JobSourceRow, source_id)
            return _row_to_source(row) if row is not None else None

    async def get_source_by_url(self, source_url: str) -> JobSource | None:
        """Look up an existing job source matching `source_url` (normalized)."""
        target_canon = canonicalize_url(source_url)
        async with self._session_factory() as session:
            rows = (await session.execute(select(JobSourceRow))).scalars().all()
            for row in rows:
                if canonicalize_url(row.source_url) == target_canon:
                    return _row_to_source(row)
            return None

    async def get_idempotent_source(self, idempotency_key: str) -> JobSource | None:
        """Return cached `JobSource` for an `Idempotency-Key` if present."""
        async with self._session_factory() as session:
            row = await session.get(SourceIdempotencyRow, idempotency_key)
            if row is None:
                return None
            return _source_from_json(row.response_json)

    async def create_source(
        self,
        source: JobSource,
        *,
        idempotency_key: str | None = None,
    ) -> JobSource:
        """Insert a new `JobSource` and optionally record its idempotency cache entry."""
        async with self._session_factory() as session:
            row = JobSourceRow(
                id=source.id,
                source_type=source.source_type,
                company_name=source.company_name,
                source_url=source.source_url,
                status=source.status,
                consecutive_failures=source.consecutive_failures,
                last_error=source.last_error,
                last_checked_at=(
                    _format_iso_utc(source.last_checked_at)
                    if source.last_checked_at is not None
                    else None
                ),
            )
            session.add(row)
            if idempotency_key:
                session.add(
                    SourceIdempotencyRow(
                        idempotency_key=idempotency_key,
                        source_id=source.id,
                        response_json=_source_to_json(source),
                        created_at=_format_iso_utc(datetime.now(UTC)),
                    )
                )
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise DomainError(
                    "DUPLICATE_SOURCE_URL",
                    f"Source URL already configured: {source.source_url}",
                    status_code=409,
                ) from exc
            return _row_to_source(row)

    async def update_source(self, source: JobSource) -> JobSource:
        """Persist updates to an existing `JobSource`."""
        return await self.update_source_with_outbox(source, None)

    async def update_source_with_outbox(
        self,
        source: JobSource,
        outbox_event: OutboxEvent | None = None,
    ) -> JobSource:
        """Atomically update `JobSource` and optionally insert an outbox event (EVT-006)."""
        async with self._session_factory() as session:
            row = await session.get(JobSourceRow, source.id)
            if row is None:
                raise DomainError(
                    "SOURCE_NOT_FOUND",
                    f"Job source '{source.id}' was not found.",
                    status_code=404,
                )
            row.source_type = source.source_type
            row.company_name = source.company_name
            row.source_url = source.source_url
            row.status = source.status
            row.consecutive_failures = source.consecutive_failures
            row.last_error = source.last_error
            row.last_checked_at = (
                _format_iso_utc(source.last_checked_at)
                if source.last_checked_at is not None
                else None
            )
            if outbox_event is not None:
                session.add(_outbox_row_from_event(outbox_event))
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise DomainError(
                    "DUPLICATE_SOURCE_URL",
                    f"Source URL already configured: {source.source_url}",
                    status_code=409,
                ) from exc
            return _row_to_source(row)

    async def delete_source(self, source_id: str) -> bool:
        """Delete a `JobSource` (ON DELETE SET NULL keeps historical listings intact)."""
        async with self._session_factory() as session:
            row = await session.get(JobSourceRow, source_id)
            if row is None:
                return False
            await session.delete(row)
            await session.commit()
            return True

    async def get_recent_dedup_keys(self, cutoff: datetime) -> tuple[set[str], set[str]]:
        """Return `(url_hashes, composite_keys)` for listings with `first_seen_at >= cutoff`."""
        cutoff_iso = _format_iso_utc(cutoff)
        async with self._session_factory() as session:
            stmt = select(
                JobListingRow.dedup_url_hash,
                JobListingRow.dedup_composite_key,
            ).where(JobListingRow.first_seen_at >= cutoff_iso)
            rows = (await session.execute(stmt)).all()
            url_hashes = {row[0] for row in rows}
            composite_keys = {row[1] for row in rows}
            return url_hashes, composite_keys

    async def save_listings_batch(self, listings: Sequence[JobListing]) -> list[JobListing]:
        """Persist a batch of unique `JobListing` records atomically (EC-001 incremental save)."""
        if not listings:
            return []
        async with self._session_factory() as session:
            rows = [
                JobListingRow(
                    id=item.id,
                    source_id=item.source_id,
                    dedup_url_hash=item.dedup_url_hash,
                    dedup_composite_key=item.dedup_composite_key,
                    title=item.title,
                    company=item.company,
                    location_india=item.location_india,
                    salary_inr_min=item.salary_inr_min,
                    salary_inr_max=item.salary_inr_max,
                    job_url=item.job_url,
                    description_text=item.description_text,
                    status=item.status,
                    first_seen_at=_format_iso_utc(item.first_seen_at),
                    archived_at=(
                        _format_iso_utc(item.archived_at) if item.archived_at is not None else None
                    ),
                )
                for item in listings
            ]
            session.add_all(rows)
            await session.commit()
            return [_row_to_listing(row) for row in rows]

    async def upgrade_listing_from_ats(self, listing: JobListing) -> JobListing:
        """Replace a same-run non-ATS listing's fields with cleaner official ATS metadata."""
        async with self._session_factory() as session:
            row = await session.get(JobListingRow, listing.id)
            if row is None:
                return listing
            row.source_id = listing.source_id
            row.dedup_url_hash = listing.dedup_url_hash
            row.job_url = listing.job_url
            row.salary_inr_min = listing.salary_inr_min
            row.salary_inr_max = listing.salary_inr_max
            row.description_text = listing.description_text
            await session.commit()
            return _row_to_listing(row)

    async def get_listing(self, job_id: str) -> JobListing | None:
        """Fetch a single `JobListing` by primary key."""
        async with self._session_factory() as session:
            row = await session.get(JobListingRow, job_id)
            return _row_to_listing(row) if row is not None else None

    async def list_jobs(
        self,
        *,
        status: JobListingStatus | None = None,
        company: str | None = None,
        source: str | None = None,
        q: str | None = None,
        limit: int = 30,
        cursor: str | None = None,
    ) -> JobPage:
        """Query discovered `JobListing`s with filters, FTS5 search, and cursor pagination."""
        async with self._session_factory() as session:
            stmt = select(JobListingRow)
            conditions: list[Any] = []

            if status is not None:
                conditions.append(JobListingRow.status == status)

            if company is not None and company.strip():
                escaped = _escape_like(company.strip())
                conditions.append(JobListingRow.company.ilike(f"%{escaped}%", escape="\\"))

            if source is not None and source.strip():
                src_val = source.strip()
                if src_val in VALID_SOURCE_TYPES:
                    stmt = stmt.join(JobSourceRow, JobListingRow.source_id == JobSourceRow.id)
                    conditions.append(JobSourceRow.source_type == src_val)
                else:
                    conditions.append(JobListingRow.source_id == src_val)

            if q is not None and q.strip():
                fts_query = _build_fts_query(q)
                if fts_query is None:
                    return JobPage(items=(), next_cursor=None)
                conditions.append(
                    text(
                        "job_listings.rowid IN ("
                        "SELECT rowid FROM job_listings_fts WHERE job_listings_fts MATCH :fts_query"
                        ")"
                    ).bindparams(fts_query=fts_query)
                )

            if cursor is not None:
                cursor_data = _decode_cursor(cursor, ("f", "i"))
                c_first_seen = cursor_data["f"]
                c_id = cursor_data["i"]
                conditions.append(
                    or_(
                        JobListingRow.first_seen_at < c_first_seen,
                        and_(
                            JobListingRow.first_seen_at == c_first_seen,
                            JobListingRow.id < c_id,
                        ),
                    )
                )

            if conditions:
                stmt = stmt.where(*conditions)

            stmt = stmt.order_by(
                JobListingRow.first_seen_at.desc(),
                JobListingRow.id.desc(),
            ).limit(limit + 1)

            rows = list((await session.execute(stmt)).scalars().all())
            has_more = len(rows) > limit
            page_rows = rows[:limit]
            next_cursor = (
                _encode_cursor({"f": page_rows[-1].first_seen_at, "i": page_rows[-1].id})
                if has_more and page_rows
                else None
            )
            return JobPage(
                items=tuple(_row_to_listing(row) for row in page_rows),
                next_cursor=next_cursor,
            )

    async def update_listing_status(
        self,
        listing: JobListing,
        outbox_event: OutboxEvent | None = None,
    ) -> JobListing:
        """Atomically update `JobListing.status` (and optional `EVT-002` outbox row)."""
        async with self._session_factory() as session:
            row = await session.get(JobListingRow, listing.id)
            if row is None:
                raise DomainError(
                    "JOB_NOT_FOUND",
                    f"Job listing '{listing.id}' was not found.",
                    status_code=404,
                )
            row.status = listing.status
            row.archived_at = (
                _format_iso_utc(listing.archived_at) if listing.archived_at is not None else None
            )
            row.description_text = listing.description_text
            if outbox_event is not None:
                session.add(_outbox_row_from_event(outbox_event))
            await session.commit()
            return _row_to_listing(row)

    async def archive_stale_listings(self, cutoff: datetime, archived_at: datetime) -> int:
        """Archive `New` listings with `first_seen_at <= cutoff` (BR-005)."""
        cutoff_iso = _format_iso_utc(cutoff)
        archived_iso = _format_iso_utc(archived_at)
        async with self._session_factory() as session:
            stmt = (
                update(JobListingRow)
                .where(
                    JobListingRow.status == "New",
                    JobListingRow.first_seen_at <= cutoff_iso,
                )
                .values(status="Archived", archived_at=archived_iso)
            )
            result = await session.execute(stmt)
            await session.commit()
            rowcount = getattr(result, "rowcount", 0)
            return int(rowcount) if rowcount is not None else 0

    async def save_outbox_event(self, event: OutboxEvent) -> None:
        """Persist an `OutboxEvent` into `outbox_events`."""
        async with self._session_factory() as session:
            existing = await session.get(OutboxEventRow, event.event_id)
            if existing is None:
                session.add(_outbox_row_from_event(event))
                await session.commit()

    async def list_pending_outbox_events(self, limit: int = 50) -> list[OutboxEvent]:
        """Return pending `OutboxEvent` records ordered by `occurred_at`."""
        async with self._session_factory() as session:
            stmt = (
                select(OutboxEventRow)
                .where(OutboxEventRow.status == "pending")
                .order_by(OutboxEventRow.occurred_at.asc())
                .limit(limit)
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [
                OutboxEvent(
                    event_id=row.event_id,
                    event_type=row.event_type,
                    correlation_id=row.correlation_id,
                    occurred_at=_parse_iso_utc(row.occurred_at),
                    payload=cast(dict[str, Any], json.loads(row.payload_json)),
                    attempt_count=row.attempt_count,
                )
                for row in rows
            ]

    async def mark_outbox_dispatched(self, event_ids: Sequence[str]) -> None:
        """Mark outbox events as dispatched."""
        if not event_ids:
            return
        async with self._session_factory() as session:
            await session.execute(
                update(OutboxEventRow)
                .where(OutboxEventRow.event_id.in_(list(event_ids)))
                .values(status="dispatched")
            )
            await session.commit()

    async def is_event_processed(self, event_id: str) -> bool:
        """Return True if `event_id` exists in `processed_events`."""
        async with self._session_factory() as session:
            row = await session.get(ProcessedEventRow, event_id)
            return row is not None

    async def record_processed_event(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None:
        """Insert a consumed `event_id` into `processed_events` idempotently."""
        async with self._session_factory() as session:
            existing = await session.get(ProcessedEventRow, event_id)
            if existing is None:
                session.add(
                    ProcessedEventRow(
                        event_id=event_id,
                        event_type=event_type,
                        processed_at=_format_iso_utc(processed_at),
                    )
                )
                await session.commit()

    async def wipe_all(self) -> None:
        """Delete all DB-002 rows and run SQLite VACUUM in autocommit mode (EVT-007)."""
        async with self._session_factory() as session:
            await session.execute(delete(JobListingRow))
            await session.execute(delete(JobSourceRow))
            await session.execute(delete(OutboxEventRow))
            await session.execute(delete(ProcessedEventRow))
            await session.execute(delete(SourceIdempotencyRow))
            await session.commit()

        async with self._engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))
