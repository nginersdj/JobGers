"""Async SQLite WAL repository implementation for DB-007 (outreach-service)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError
from sqlalchemy import delete, event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.outreach.adapters.db.models import (
    OutreachDraftRow,
    OutreachIdempotencyRow,
    ProcessedEventRow,
)
from services.outreach.domain.entities import (
    MAX_CONTACTS,
    HiringManagerContact,
    OutreachDraft,
)


def create_sqlite_engine(db_path: str | Path) -> AsyncEngine:
    """Create an async SQLite WAL engine with foreign keys and busy timeout enabled."""
    raw = str(db_path)
    if raw == ":memory:":
        url = "sqlite+aiosqlite:///:memory:"
    else:
        resolved = Path(raw).expanduser().resolve()
        with suppress(OSError):
            resolved.parent.mkdir(parents=True, exist_ok=True)
        url = f"sqlite+aiosqlite:///{resolved}"
    engine = create_async_engine(url, echo=False)

    @event.listens_for(engine.sync_engine, "connect")
    def _configure_sqlite_pragmas(dbapi_conn: Any, _rec: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL;")
        cur.execute("PRAGMA foreign_keys=ON;")
        cur.execute("PRAGMA busy_timeout=5000;")
        cur.close()

    return engine


def _fmt_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _parse_utc(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _contacts_to_dicts(contacts: Sequence[HiringManagerContact]) -> list[dict[str, str]]:
    return [
        {"name": c.name, "title": c.title, "profile_url": c.profile_url}
        for c in contacts[:MAX_CONTACTS]
    ]


def _dicts_to_contacts(raw_items: Any) -> tuple[HiringManagerContact, ...]:
    if not isinstance(raw_items, list):
        return ()
    return tuple(
        HiringManagerContact(
            name=str(m.get("name") or ""),
            title=str(m.get("title") or ""),
            profile_url=str(m.get("profile_url") or ""),
        )
        for entry in cast(list[Any], raw_items)[:MAX_CONTACTS]
        if isinstance(entry, dict)
        for m in [cast(dict[str, Any], entry)]
    )


def _row_to_draft(row: OutreachDraftRow) -> OutreachDraft:
    return OutreachDraft(
        id=row.id,
        tracked_application_id=row.tracked_application_id,
        contacts=_dicts_to_contacts(json.loads(row.contacts_json)),
        draft_message=row.draft_message,
        sent_manually_at=_parse_utc(row.sent_manually_at) if row.sent_manually_at else None,
        created_at=_parse_utc(row.created_at),
    )


def _draft_to_json(draft: OutreachDraft) -> str:
    return json.dumps(
        {
            "id": draft.id,
            "tracked_application_id": draft.tracked_application_id,
            "contacts": _contacts_to_dicts(draft.contacts),
            "draft_message": draft.draft_message,
            "sent_manually_at": _fmt_utc(draft.sent_manually_at)
            if draft.sent_manually_at
            else None,
            "created_at": _fmt_utc(draft.created_at),
        }
    )


def _draft_from_json(raw: str) -> OutreachDraft:
    data = cast(dict[str, Any], json.loads(raw))
    sent = data.get("sent_manually_at")
    return OutreachDraft(
        id=str(data["id"]),
        tracked_application_id=str(data["tracked_application_id"]),
        contacts=_dicts_to_contacts(data.get("contacts")),
        draft_message=str(data["draft_message"]),
        sent_manually_at=_parse_utc(str(sent)) if sent is not None else None,
        created_at=_parse_utc(str(data["created_at"])),
    )


class SqlAlchemyOutreachRepository:
    """Async SQLAlchemy 2.x SQLite WAL repository for DB-007."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._sf: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine, expire_on_commit=False
        )

    async def ping(self) -> bool:
        """Check database connectivity."""
        try:
            async with self._engine.connect() as conn:
                return (await conn.execute(text("SELECT 1"))).scalar_one() == 1
        except Exception:
            return False

    async def get_idempotent_draft(self, idempotency_key: str) -> OutreachDraft | None:
        """Return cached `OutreachDraft` for an `Idempotency-Key` if present."""
        async with self._sf() as session:
            row = await session.get(OutreachIdempotencyRow, idempotency_key)
            return _draft_from_json(row.response_json) if row is not None else None

    async def create_draft(
        self, draft: OutreachDraft, *, idempotency_key: str | None = None
    ) -> OutreachDraft:
        """Insert a new `OutreachDraft` row and optional idempotency record."""
        async with self._sf() as session:
            try:
                row = OutreachDraftRow(
                    id=draft.id,
                    tracked_application_id=draft.tracked_application_id,
                    contacts_json=json.dumps(_contacts_to_dicts(draft.contacts)),
                    draft_message=draft.draft_message,
                    sent_manually_at=(
                        _fmt_utc(draft.sent_manually_at) if draft.sent_manually_at else None
                    ),
                    created_at=_fmt_utc(draft.created_at),
                )
                session.add(row)
                if idempotency_key:
                    session.add(
                        OutreachIdempotencyRow(
                            idempotency_key=idempotency_key,
                            outreach_id=draft.id,
                            response_json=_draft_to_json(draft),
                            created_at=_fmt_utc(datetime.now(UTC)),
                        )
                    )
                await session.commit()
                return _row_to_draft(row)
            except DomainError:
                await session.rollback()
                raise
            except Exception as exc:
                await session.rollback()
                raise DomainError("SAVE_FAILED", "Failed to save outreach draft.", 500) from exc

    async def get_draft(self, draft_id: str) -> OutreachDraft | None:
        """Fetch an `OutreachDraft` by primary key."""
        async with self._sf() as session:
            row = await session.get(OutreachDraftRow, draft_id)
            return _row_to_draft(row) if row is not None else None

    async def update_draft(self, draft: OutreachDraft) -> OutreachDraft:
        """Persist updates to an existing `OutreachDraft`."""
        async with self._sf() as session:
            try:
                row = await session.get(OutreachDraftRow, draft.id)
                if row is None:
                    raise DomainError(
                        "OUTREACH_NOT_FOUND", f"Outreach draft '{draft.id}' was not found.", 404
                    )
                row.draft_message = draft.draft_message
                row.sent_manually_at = (
                    _fmt_utc(draft.sent_manually_at) if draft.sent_manually_at else None
                )
                await session.commit()
                return _row_to_draft(row)
            except DomainError:
                await session.rollback()
                raise
            except Exception as exc:
                await session.rollback()
                raise DomainError("SAVE_FAILED", "Failed to update outreach draft.", 500) from exc

    async def delete_draft(self, draft_id: str) -> bool:
        """Delete a single `OutreachDraft` row by ID."""
        async with self._sf() as session:
            row = await session.get(OutreachDraftRow, draft_id)
            if row is None:
                return False
            await session.delete(row)
            await session.commit()
            return True

    async def has_processed_event(self, event_id: str) -> bool:
        """Return True if `event_id` exists in `processed_events`."""
        async with self._sf() as session:
            return (await session.get(ProcessedEventRow, event_id)) is not None

    async def mark_event_processed(
        self, event_id: str, event_type: str, processed_at: datetime
    ) -> None:
        """Insert a consumed `event_id` into `processed_events` idempotently."""
        async with self._sf() as session:
            if await session.get(ProcessedEventRow, event_id) is None:
                session.add(
                    ProcessedEventRow(
                        event_id=event_id,
                        event_type=event_type,
                        processed_at=_fmt_utc(processed_at),
                    )
                )
                await session.commit()

    async def clear_all(self) -> None:
        """Delete all DB-007 rows and run SQLite VACUUM in autocommit mode (EVT-007)."""
        async with self._sf() as session:
            await session.execute(delete(OutreachDraftRow))
            await session.execute(delete(ProcessedEventRow))
            await session.execute(delete(OutreachIdempotencyRow))
            await session.commit()
        async with self._engine.connect() as conn:
            await (await conn.execution_options(isolation_level="AUTOCOMMIT")).execute(
                text("VACUUM")
            )
