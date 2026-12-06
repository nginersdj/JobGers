"""Async SQLite WAL repository implementation for DB-006."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError
from sqlalchemy import and_, delete, event, func, or_, select, text, update
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.notification.adapters.db.models import (
    DedupWindowRow,
    NotificationRow,
    ProcessedEventRow,
)
from services.notification.domain.entities import (
    ComType,
    Notification,
    NotificationDedupWindow,
    NotificationPage,
    ProcessedEvent,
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
    normalized = raw.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _encode_cursor(created_at_iso: str, notification_id: str) -> str:
    payload = json.dumps({"c": created_at_iso, "i": notification_id}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Cursor payload must be an object.")
        cursor_obj = cast(dict[str, Any], data)
        created_at_iso = cursor_obj.get("c")
        notification_id = cursor_obj.get("i")
        if not isinstance(created_at_iso, str) or not isinstance(notification_id, str):
            raise ValueError("Cursor missing required keys.")
        return created_at_iso, notification_id
    except Exception as exc:
        raise DomainError(
            "INVALID_CURSOR",
            "Invalid pagination cursor.",
            status_code=400,
        ) from exc


def _row_to_notification(row: NotificationRow) -> Notification:
    return Notification(
        id=row.id,
        source_event_id=row.source_event_id,
        com_type=cast(ComType, row.com_type),
        title=row.title,
        body=row.body,
        target_route=row.target_route,
        is_read=bool(row.is_read),
        is_dismissed=bool(row.is_dismissed),
        created_at=_parse_iso_utc(row.created_at),
    )


def _row_to_dedup_window(row: DedupWindowRow) -> NotificationDedupWindow:
    return NotificationDedupWindow(
        dedup_key=row.dedup_key,
        com_type=cast(ComType, row.com_type),
        notification_id=row.notification_id,
        window_expires_at=(
            _parse_iso_utc(row.window_expires_at) if row.window_expires_at is not None else None
        ),
        created_at=_parse_iso_utc(row.created_at),
        batch_count=row.batch_count,
    )


class SqlAlchemyNotificationRepository:
    """Async SQLAlchemy 2.x SQLite WAL repository for DB-006."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

    async def ping(self) -> bool:
        """Check database connectivity."""
        async with self._engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            return result.scalar_one() == 1

    async def is_event_processed(self, event_id: str) -> bool:
        """Return True if `event_id` is present in `processed_events`."""
        async with self._session_factory() as session:
            row = await session.get(ProcessedEventRow, event_id)
            return row is not None

    async def get_by_source_event_id(self, source_event_id: str) -> Notification | None:
        """Look up a notification by its unique `source_event_id`."""
        async with self._session_factory() as session:
            stmt = select(NotificationRow).where(NotificationRow.source_event_id == source_event_id)
            row = (await session.execute(stmt)).scalar_one_or_none()
            return _row_to_notification(row) if row is not None else None

    async def get_notification(self, notification_id: str) -> Notification | None:
        """Fetch a single notification by primary key."""
        async with self._session_factory() as session:
            row = await session.get(NotificationRow, notification_id)
            return _row_to_notification(row) if row is not None else None

    async def get_dedup_window(self, dedup_key: str) -> NotificationDedupWindow | None:
        """Fetch a frequency-cap deduplication window by key."""
        async with self._session_factory() as session:
            row = await session.get(DedupWindowRow, dedup_key)
            return _row_to_dedup_window(row) if row is not None else None

    async def create_notification_with_dedup(
        self,
        notification: Notification,
        dedup_window: NotificationDedupWindow,
        processed_event: ProcessedEvent,
    ) -> Notification:
        """Atomically insert a notification, upsert its dedup window, and record the event."""
        async with self._session_factory() as session:
            notif_row = NotificationRow(
                id=notification.id,
                source_event_id=notification.source_event_id,
                com_type=notification.com_type,
                title=notification.title,
                body=notification.body,
                target_route=notification.target_route,
                is_read=1 if notification.is_read else 0,
                is_dismissed=1 if notification.is_dismissed else 0,
                created_at=_format_iso_utc(notification.created_at),
            )
            session.add(notif_row)

            existing_window = await session.get(DedupWindowRow, dedup_window.dedup_key)
            expires_iso = (
                _format_iso_utc(dedup_window.window_expires_at)
                if dedup_window.window_expires_at is not None
                else None
            )
            created_iso = _format_iso_utc(dedup_window.created_at)
            if existing_window is None:
                session.add(
                    DedupWindowRow(
                        dedup_key=dedup_window.dedup_key,
                        com_type=dedup_window.com_type,
                        notification_id=dedup_window.notification_id,
                        window_expires_at=expires_iso,
                        created_at=created_iso,
                        batch_count=dedup_window.batch_count,
                    )
                )
            else:
                existing_window.com_type = dedup_window.com_type
                existing_window.notification_id = dedup_window.notification_id
                existing_window.window_expires_at = expires_iso
                existing_window.created_at = created_iso
                existing_window.batch_count = dedup_window.batch_count

            session.add(
                ProcessedEventRow(
                    event_id=processed_event.event_id,
                    event_type=processed_event.event_type,
                    processed_at=_format_iso_utc(processed_event.processed_at),
                )
            )
            await session.commit()
            return _row_to_notification(notif_row)

    async def update_notification_and_record_event(
        self,
        notification: Notification,
        dedup_key: str,
        new_batch_count: int,
        processed_event: ProcessedEvent,
    ) -> Notification:
        """Atomically update a batched COM-002 notification, increment count, and log event."""
        async with self._session_factory() as session:
            notif_row = await session.get(NotificationRow, notification.id)
            if notif_row is None:
                raise DomainError(
                    "NOTIFICATION_NOT_FOUND",
                    f"Notification '{notification.id}' was not found.",
                    status_code=404,
                )
            notif_row.title = notification.title
            notif_row.body = notification.body
            notif_row.target_route = notification.target_route
            notif_row.is_read = 1 if notification.is_read else 0
            notif_row.is_dismissed = 1 if notification.is_dismissed else 0

            window_row = await session.get(DedupWindowRow, dedup_key)
            if window_row is not None:
                window_row.batch_count = new_batch_count

            session.add(
                ProcessedEventRow(
                    event_id=processed_event.event_id,
                    event_type=processed_event.event_type,
                    processed_at=_format_iso_utc(processed_event.processed_at),
                )
            )
            await session.commit()
            return _row_to_notification(notif_row)

    async def record_processed_event(self, processed_event: ProcessedEvent) -> None:
        """Record an event_id in `processed_events` idempotently."""
        async with self._session_factory() as session:
            existing = await session.get(ProcessedEventRow, processed_event.event_id)
            if existing is None:
                session.add(
                    ProcessedEventRow(
                        event_id=processed_event.event_id,
                        event_type=processed_event.event_type,
                        processed_at=_format_iso_utc(processed_event.processed_at),
                    )
                )
                await session.commit()

    async def list_notifications(
        self,
        *,
        unread_only: bool = False,
        limit: int = 30,
        cursor: str | None = None,
    ) -> NotificationPage:
        """List active notifications newest-first with cursor pagination and unread count."""
        async with self._session_factory() as session:
            unread_stmt = select(func.count(NotificationRow.id)).where(
                NotificationRow.is_dismissed == 0,
                NotificationRow.is_read == 0,
            )
            unread_count = int((await session.execute(unread_stmt)).scalar_one())

            conditions = [NotificationRow.is_dismissed == 0]
            if unread_only:
                conditions.append(NotificationRow.is_read == 0)

            if cursor is not None:
                cursor_created_at, cursor_id = _decode_cursor(cursor)
                conditions.append(
                    or_(
                        NotificationRow.created_at < cursor_created_at,
                        and_(
                            NotificationRow.created_at == cursor_created_at,
                            NotificationRow.id < cursor_id,
                        ),
                    )
                )

            stmt = (
                select(NotificationRow)
                .where(*conditions)
                .order_by(NotificationRow.created_at.desc(), NotificationRow.id.desc())
                .limit(limit + 1)
            )
            rows = list((await session.execute(stmt)).scalars().all())

            has_more = len(rows) > limit
            page_rows = rows[:limit]
            next_cursor = (
                _encode_cursor(page_rows[-1].created_at, page_rows[-1].id)
                if has_more and page_rows
                else None
            )
            return NotificationPage(
                unread_count=unread_count,
                items=tuple(_row_to_notification(row) for row in page_rows),
                next_cursor=next_cursor,
            )

    async def dismiss_notification(self, notification_id: str) -> Notification | None:
        """Mark a notification dismissed and read."""
        async with self._session_factory() as session:
            row = await session.get(NotificationRow, notification_id)
            if row is None:
                return None
            row.is_dismissed = 1
            row.is_read = 1
            await session.commit()
            return _row_to_notification(row)

    async def mark_all_read(self) -> int:
        """Mark all active unread notifications as read and return updated row count."""
        async with self._session_factory() as session:
            stmt = (
                update(NotificationRow)
                .where(
                    NotificationRow.is_dismissed == 0,
                    NotificationRow.is_read == 0,
                )
                .values(is_read=1)
            )
            result = await session.execute(stmt)
            await session.commit()
            rowcount = getattr(result, "rowcount", 0)
            return int(rowcount) if rowcount is not None else 0

    async def prune_expired(self, cutoff: datetime) -> int:
        """Delete notifications (and orphaned dedup windows) older than `cutoff`."""
        cutoff_iso = _format_iso_utc(cutoff)
        async with self._session_factory() as session:
            notif_stmt = delete(NotificationRow).where(NotificationRow.created_at < cutoff_iso)
            notif_result = await session.execute(notif_stmt)
            await session.execute(
                delete(DedupWindowRow).where(DedupWindowRow.created_at < cutoff_iso)
            )
            await session.commit()
            rowcount = getattr(notif_result, "rowcount", 0)
            return int(rowcount) if rowcount is not None else 0

    async def wipe_all(self) -> None:
        """Delete all rows in DB-006 and run SQLite VACUUM in autocommit mode (EVT-007)."""
        async with self._session_factory() as session:
            await session.execute(delete(NotificationRow))
            await session.execute(delete(DedupWindowRow))
            await session.execute(delete(ProcessedEventRow))
            await session.commit()

        async with self._engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))
