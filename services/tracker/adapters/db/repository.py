"""Async SQLite WAL + FTS5 repository implementation for DB-004 (tracker-service)."""

from __future__ import annotations

import base64
import json
import re
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError
from jobgers_shared.outbox import OutboxEvent
from sqlalchemy import and_, delete, event, or_, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.tracker.adapters.db.models import (
    ApplicationIdempotencyRow,
    OutboxEventRow,
    ProcessedEventRow,
    TrackedApplicationRow,
)
from services.tracker.domain.entities import (
    ApplicationPage,
    ApplicationStatus,
    TimelineEntry,
    TrackedApplication,
    normalize_utc,
)


def create_sqlite_engine(db_path: str | Path) -> AsyncEngine:
    """Create an async SQLite WAL engine with foreign keys and busy timeout enabled."""
    raw_path = str(db_path)
    if raw_path == ":memory:":
        url = "sqlite+aiosqlite:///:memory:"
    else:
        resolved = Path(raw_path).expanduser().resolve()
        with suppress(OSError):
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
    """Extract safe alphanumeric FTS5 prefix tokens preventing query syntax errors."""
    tokens = re.findall(r"[A-Za-z0-9]+", q)
    if not tokens:
        return None
    return " ".join(f'"{tok}"*' for tok in tokens)


def _serialize_timeline(timeline: Sequence[TimelineEntry]) -> str:
    return json.dumps(
        [
            {
                "timestamp": _format_iso_utc(entry.timestamp),
                "event": entry.event,
                "detail": entry.detail,
            }
            for entry in timeline
        ]
    )


def _deserialize_timeline(raw: str) -> tuple[TimelineEntry, ...]:
    loaded = json.loads(raw)
    if not isinstance(loaded, list):
        return ()
    entries: list[TimelineEntry] = []
    for item in cast(list[Any], loaded):
        if not isinstance(item, dict):
            continue
        m = cast(dict[str, Any], item)
        entries.append(
            TimelineEntry(
                timestamp=_parse_iso_utc(str(m["timestamp"])),
                event=str(m["event"]),
                detail=str(m["detail"]),
            )
        )
    return tuple(entries)


def _row_to_application(row: TrackedApplicationRow) -> TrackedApplication:
    return TrackedApplication(
        id=row.id,
        job_listing_id=row.job_listing_id,
        application_pack_id=row.application_pack_id,
        company=row.company,
        role_title=row.role_title,
        job_url=row.job_url,
        applied_at=_parse_iso_utc(row.applied_at),
        status=cast(ApplicationStatus, row.status),
        notes=row.notes,
        timeline=_deserialize_timeline(row.timeline_json),
        last_status_change_at=_parse_iso_utc(row.last_status_change_at),
    )


def _application_to_json(app: TrackedApplication) -> str:
    return json.dumps(
        {
            "id": app.id,
            "job_listing_id": app.job_listing_id,
            "application_pack_id": app.application_pack_id,
            "company": app.company,
            "role_title": app.role_title,
            "job_url": app.job_url,
            "applied_at": _format_iso_utc(app.applied_at),
            "status": app.status,
            "notes": app.notes,
            "timeline": [
                {
                    "timestamp": _format_iso_utc(entry.timestamp),
                    "event": entry.event,
                    "detail": entry.detail,
                }
                for entry in app.timeline
            ],
            "last_status_change_at": _format_iso_utc(app.last_status_change_at),
        }
    )


def _application_from_json(raw: str) -> TrackedApplication:
    data = cast(dict[str, Any], json.loads(raw))
    raw_timeline = data.get("timeline", [])
    timeline_entries: list[TimelineEntry] = []
    if isinstance(raw_timeline, list):
        for item in cast(list[Any], raw_timeline):
            if isinstance(item, dict):
                m = cast(dict[str, Any], item)
                timeline_entries.append(
                    TimelineEntry(
                        timestamp=_parse_iso_utc(str(m["timestamp"])),
                        event=str(m["event"]),
                        detail=str(m["detail"]),
                    )
                )
    return TrackedApplication(
        id=str(data["id"]),
        job_listing_id=(
            str(data["job_listing_id"]) if data.get("job_listing_id") is not None else None
        ),
        application_pack_id=(
            str(data["application_pack_id"])
            if data.get("application_pack_id") is not None
            else None
        ),
        company=str(data["company"]),
        role_title=str(data["role_title"]),
        job_url=str(data["job_url"]) if data.get("job_url") is not None else None,
        applied_at=_parse_iso_utc(str(data["applied_at"])),
        status=cast(ApplicationStatus, str(data["status"])),
        notes=str(data["notes"]) if data.get("notes") is not None else None,
        timeline=tuple(timeline_entries),
        last_status_change_at=_parse_iso_utc(str(data["last_status_change_at"])),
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


class SqlAlchemyTrackerRepository:
    """Async SQLAlchemy 2.x SQLite WAL + FTS5 repository for DB-004."""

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

    async def get_idempotent_application(
        self,
        idempotency_key: str,
    ) -> TrackedApplication | None:
        """Return cached `TrackedApplication` for an `Idempotency-Key` if present."""
        async with self._session_factory() as session:
            row = await session.get(ApplicationIdempotencyRow, idempotency_key)
            if row is None:
                return None
            return _application_from_json(row.response_json)

    async def create_application(
        self,
        application: TrackedApplication,
        *,
        idempotency_key: str | None = None,
    ) -> TrackedApplication:
        """Insert a new independent `TrackedApplication` row and optional idempotency entry."""
        async with self._session_factory() as session:
            try:
                row = TrackedApplicationRow(
                    id=application.id,
                    job_listing_id=application.job_listing_id,
                    application_pack_id=application.application_pack_id,
                    company=application.company,
                    role_title=application.role_title,
                    job_url=application.job_url,
                    applied_at=_format_iso_utc(application.applied_at),
                    status=application.status,
                    notes=application.notes,
                    timeline_json=_serialize_timeline(application.timeline),
                    last_status_change_at=_format_iso_utc(application.last_status_change_at),
                )
                session.add(row)
                if idempotency_key:
                    session.add(
                        ApplicationIdempotencyRow(
                            idempotency_key=idempotency_key,
                            application_id=application.id,
                            response_json=_application_to_json(application),
                            created_at=_format_iso_utc(datetime.now(UTC)),
                        )
                    )
                await session.commit()
                return _row_to_application(row)
            except DomainError:
                await session.rollback()
                raise
            except Exception as exc:
                await session.rollback()
                raise DomainError(
                    "SAVE_FAILED",
                    "Failed to save tracked application; please retry.",
                    status_code=500,
                ) from exc

    async def get_application(self, app_id: str) -> TrackedApplication | None:
        """Fetch a single `TrackedApplication` by primary key."""
        async with self._session_factory() as session:
            row = await session.get(TrackedApplicationRow, app_id)
            return _row_to_application(row) if row is not None else None

    async def list_applications(
        self,
        *,
        status: ApplicationStatus | None = None,
        q: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> ApplicationPage:
        """Query tracked applications with optional status filter, FTS5 search, and cursor."""
        async with self._session_factory() as session:
            conditions: list[Any] = []
            if status is not None:
                conditions.append(TrackedApplicationRow.status == status)

            if q is not None and q.strip():
                fts_query = _build_fts_query(q)
                if fts_query is None:
                    return ApplicationPage(items=(), next_cursor=None)
                conditions.append(
                    text(
                        "tracked_applications.rowid IN ("
                        "SELECT rowid FROM tracked_applications_fts "
                        "WHERE tracked_applications_fts MATCH :fts_query"
                        ")"
                    ).bindparams(fts_query=fts_query)
                )

            if cursor is not None:
                cursor_data = _decode_cursor(cursor, ("a", "i"))
                c_applied_at = cursor_data["a"]
                c_id = cursor_data["i"]
                conditions.append(
                    or_(
                        TrackedApplicationRow.applied_at < c_applied_at,
                        and_(
                            TrackedApplicationRow.applied_at == c_applied_at,
                            TrackedApplicationRow.id < c_id,
                        ),
                    )
                )

            stmt = select(TrackedApplicationRow)
            if conditions:
                stmt = stmt.where(*conditions)
            stmt = stmt.order_by(
                TrackedApplicationRow.applied_at.desc(),
                TrackedApplicationRow.id.desc(),
            ).limit(limit + 1)

            rows = list((await session.execute(stmt)).scalars().all())
            has_more = len(rows) > limit
            page_rows = rows[:limit]
            next_cursor = (
                _encode_cursor({"a": page_rows[-1].applied_at, "i": page_rows[-1].id})
                if has_more and page_rows
                else None
            )
            return ApplicationPage(
                items=tuple(_row_to_application(row) for row in page_rows),
                next_cursor=next_cursor,
            )

    async def list_all_applications(
        self,
        *,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> list[TrackedApplication]:
        """Return all tracked applications ordered newest-first, optionally date-filtered."""
        async with self._session_factory() as session:
            stmt = select(TrackedApplicationRow).order_by(
                TrackedApplicationRow.applied_at.desc(),
                TrackedApplicationRow.id.desc(),
            )
            rows = (await session.execute(stmt)).scalars().all()
            apps = [_row_to_application(row) for row in rows]

        if from_date is not None:
            from_utc = normalize_utc(from_date)
            apps = [a for a in apps if normalize_utc(a.applied_at) >= from_utc]
        if to_date is not None:
            to_utc = normalize_utc(to_date)
            apps = [a for a in apps if normalize_utc(a.applied_at) <= to_utc]
        return apps

    async def update_application(
        self,
        application: TrackedApplication,
    ) -> TrackedApplication:
        """Persist updates to an existing `TrackedApplication`."""
        async with self._session_factory() as session:
            try:
                row = await session.get(TrackedApplicationRow, application.id)
                if row is None:
                    raise DomainError(
                        "APPLICATION_NOT_FOUND",
                        f"Tracked application '{application.id}' was not found.",
                        status_code=404,
                    )
                row.applied_at = _format_iso_utc(application.applied_at)
                row.status = application.status
                row.notes = application.notes
                row.timeline_json = _serialize_timeline(application.timeline)
                row.last_status_change_at = _format_iso_utc(application.last_status_change_at)
                await session.commit()
                return _row_to_application(row)
            except DomainError:
                await session.rollback()
                raise
            except Exception as exc:
                await session.rollback()
                raise DomainError(
                    "SAVE_FAILED",
                    "Failed to save tracked application; please retry.",
                    status_code=500,
                ) from exc

    async def delete_application(self, app_id: str) -> bool:
        """Delete a single `TrackedApplication` row by ID."""
        async with self._session_factory() as session:
            row = await session.get(TrackedApplicationRow, app_id)
            if row is None:
                return False
            await session.delete(row)
            await session.commit()
            return True

    async def save_outbox_event(self, event: OutboxEvent) -> None:
        """Persist an `OutboxEvent` into `outbox_events`."""
        async with self._session_factory() as session:
            existing = await session.get(OutboxEventRow, event.event_id)
            if existing is None:
                session.add(_outbox_row_from_event(event))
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
        """Delete all DB-004 rows and run SQLite VACUUM in autocommit mode (EVT-007)."""
        async with self._session_factory() as session:
            await session.execute(delete(TrackedApplicationRow))
            await session.execute(delete(OutboxEventRow))
            await session.execute(delete(ProcessedEventRow))
            await session.execute(delete(ApplicationIdempotencyRow))
            await session.commit()

        async with self._engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))
