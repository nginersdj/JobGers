"""Async SQLite WAL repository implementation for DB-005 (email-sync-service)."""

from __future__ import annotations

import base64
import json
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError
from jobgers_shared.outbox import OutboxEvent
from services.email_sync.adapters.db.models import (
    EmailConnectionRow,
    EmailScanEventRow,
    OutboxEventRow,
    ProcessedEventRow,
)
from services.email_sync.domain.entities import (
    AdapterType,
    DetectedStatus,
    EmailConnection,
    EmailConnectionStatus,
    EmailMatchStatus,
    EmailScanEvent,
    PaginatedEmailEvents,
)
from sqlalchemy import and_, delete, event, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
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


def _row_to_connection(row: EmailConnectionRow) -> EmailConnection:
    return EmailConnection(
        id=row.id,
        adapter_type=cast(AdapterType, row.adapter_type),
        email_address=row.email_address,
        imap_host=row.imap_host,
        status=cast(EmailConnectionStatus, row.status),
        last_checked_at=_parse_iso_utc(row.last_checked_at) if row.last_checked_at else None,
    )


def _row_to_scan_event(row: EmailScanEventRow) -> EmailScanEvent:
    raw_ids = json.loads(row.candidate_app_ids_json)
    app_ids = (
        tuple(str(item) for item in cast(list[Any], raw_ids) if item)
        if isinstance(raw_ids, list)
        else ()
    )
    return EmailScanEvent(
        id=row.id,
        provider_message_id=row.provider_message_id,
        sender=row.sender,
        subject=row.subject,
        received_at=_parse_iso_utc(row.received_at),
        snippet=row.snippet,
        detected_status=(
            cast(DetectedStatus, row.detected_status) if row.detected_status else None
        ),
        confidence_score=float(row.confidence_score),
        match_status=cast(EmailMatchStatus, row.match_status),
        matched_application_id=row.matched_application_id,
        candidate_company=row.candidate_company,
        candidate_app_ids=app_ids,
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


class SqlAlchemyEmailSyncRepository:
    """Async SQLAlchemy 2.x SQLite WAL repository for DB-005."""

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

    async def get_connection(self) -> EmailConnection | None:
        """Return singleton `EmailConnection` if configured."""
        async with self._session_factory() as session:
            stmt = select(EmailConnectionRow).limit(1)
            row = (await session.execute(stmt)).scalar_one_or_none()
            return _row_to_connection(row) if row is not None else None

    async def save_connection(self, connection: EmailConnection) -> EmailConnection:
        """Upsert singleton `EmailConnection` row (replacing any prior row cleanly)."""
        async with self._session_factory() as session:
            existing = await session.get(EmailConnectionRow, connection.id)
            if existing is None:
                await session.execute(delete(EmailConnectionRow))
                row = EmailConnectionRow(
                    id=connection.id,
                    adapter_type=connection.adapter_type,
                    email_address=connection.email_address,
                    imap_host=connection.imap_host,
                    status=connection.status,
                    last_checked_at=(
                        _format_iso_utc(connection.last_checked_at)
                        if connection.last_checked_at is not None
                        else None
                    ),
                )
                session.add(row)
                await session.commit()
                return _row_to_connection(row)

            existing.adapter_type = connection.adapter_type
            existing.email_address = connection.email_address
            existing.imap_host = connection.imap_host
            existing.status = connection.status
            existing.last_checked_at = (
                _format_iso_utc(connection.last_checked_at)
                if connection.last_checked_at is not None
                else None
            )
            await session.commit()
            return _row_to_connection(existing)

    async def delete_connection(self) -> EmailConnection | None:
        """Delete singleton `EmailConnection` row and return the deleted snapshot if present."""
        async with self._session_factory() as session:
            stmt = select(EmailConnectionRow).limit(1)
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is None:
                return None
            snapshot = _row_to_connection(row)
            await session.execute(delete(EmailConnectionRow))
            await session.commit()
            return snapshot

    async def has_message_id(self, provider_message_id: str) -> bool:
        """Return True if RFC 822 `provider_message_id` was already scanned."""
        async with self._session_factory() as session:
            stmt = select(EmailScanEventRow.id).where(
                EmailScanEventRow.provider_message_id == provider_message_id
            )
            return (await session.execute(stmt)).scalar_one_or_none() is not None

    async def save_scan_event(self, event: EmailScanEvent) -> EmailScanEvent:
        """Insert an `EmailScanEvent` idempotently by `provider_message_id`."""
        async with self._session_factory() as session:
            row = EmailScanEventRow(
                id=event.id,
                provider_message_id=event.provider_message_id,
                sender=event.sender,
                subject=event.subject,
                received_at=_format_iso_utc(event.received_at),
                snippet=event.snippet,
                detected_status=event.detected_status,
                confidence_score=event.confidence_score,
                match_status=event.match_status,
                matched_application_id=event.matched_application_id,
                candidate_company=event.candidate_company,
                candidate_app_ids_json=json.dumps(list(event.candidate_app_ids)),
            )
            session.add(row)
            try:
                await session.commit()
                return _row_to_scan_event(row)
            except IntegrityError:
                await session.rollback()
                stmt = select(EmailScanEventRow).where(
                    EmailScanEventRow.provider_message_id == event.provider_message_id
                )
                existing = (await session.execute(stmt)).scalar_one()
                return _row_to_scan_event(existing)

    async def get_scan_event(self, event_id: str) -> EmailScanEvent | None:
        """Fetch an `EmailScanEvent` by primary key."""
        async with self._session_factory() as session:
            row = await session.get(EmailScanEventRow, event_id)
            return _row_to_scan_event(row) if row is not None else None

    async def update_scan_event(self, event: EmailScanEvent) -> EmailScanEvent:
        """Persist `match_status` / `matched_application_id` update to an `EmailScanEvent`."""
        async with self._session_factory() as session:
            row = await session.get(EmailScanEventRow, event.id)
            if row is None:
                raise DomainError(
                    "EMAIL_EVENT_NOT_FOUND",
                    f"Email scan event '{event.id}' was not found.",
                    status_code=404,
                )
            row.match_status = event.match_status
            row.matched_application_id = event.matched_application_id
            row.detected_status = event.detected_status
            await session.commit()
            return _row_to_scan_event(row)

    async def list_ambiguous_events(
        self,
        *,
        limit: int = 25,
        cursor: str | None = None,
    ) -> PaginatedEmailEvents:
        """Return cursor-paginated `NeedsReview` events ordered newest-first."""
        async with self._session_factory() as session:
            conditions: list[Any] = [EmailScanEventRow.match_status == "NeedsReview"]
            if cursor is not None:
                cursor_data = _decode_cursor(cursor, ("r", "i"))
                c_received_at = cursor_data["r"]
                c_id = cursor_data["i"]
                conditions.append(
                    or_(
                        EmailScanEventRow.received_at < c_received_at,
                        and_(
                            EmailScanEventRow.received_at == c_received_at,
                            EmailScanEventRow.id < c_id,
                        ),
                    )
                )

            stmt = (
                select(EmailScanEventRow)
                .where(*conditions)
                .order_by(
                    EmailScanEventRow.received_at.desc(),
                    EmailScanEventRow.id.desc(),
                )
                .limit(limit + 1)
            )
            rows = list((await session.execute(stmt)).scalars().all())
            has_more = len(rows) > limit
            page_rows = rows[:limit]
            next_cursor = (
                _encode_cursor({"r": page_rows[-1].received_at, "i": page_rows[-1].id})
                if has_more and page_rows
                else None
            )
            return PaginatedEmailEvents(
                items=tuple(_row_to_scan_event(row) for row in page_rows),
                next_cursor=next_cursor,
            )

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
        """Delete all DB-005 rows and run SQLite VACUUM in autocommit mode (EVT-007)."""
        async with self._session_factory() as session:
            await session.execute(delete(EmailScanEventRow))
            await session.execute(delete(EmailConnectionRow))
            await session.execute(delete(OutboxEventRow))
            await session.execute(delete(ProcessedEventRow))
            await session.commit()

        async with self._engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))
