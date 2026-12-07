"""Async SQLite WAL repository implementation for DB-003 (pack-service)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from jobgers_shared.errors import DomainError
from sqlalchemy import delete, event, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.pack.adapters.db.models import (
    AiUsageRecordRow,
    ApplicationPackRow,
    PackIdempotencyRow,
    ProcessedEventRow,
)
from services.pack.domain.entities import AiUsageRecord, ApplicationPack, PackStatus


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


def _row_to_pack(row: ApplicationPackRow) -> ApplicationPack:
    bullet_ids = cast(list[Any], json.loads(row.selected_bullet_ids_json))
    skills = cast(list[Any], json.loads(row.recommended_skills_json))
    return ApplicationPack(
        id=row.id,
        job_listing_id=row.job_listing_id,
        version_num=row.version_num,
        status=cast(PackStatus, row.status),
        selected_bullet_ids=tuple(str(item) for item in bullet_ids),
        resume_tex_source=row.resume_tex_source,
        cover_letter_text=row.cover_letter_text,
        recommended_skills=tuple(str(item) for item in skills),
        guidance_prompt=row.guidance_prompt,
        pdf_blob_path=row.pdf_blob_path,
        llm_provider_used=row.llm_provider_used,
        token_cost_usd=float(row.token_cost_usd),
        created_at=_parse_iso_utc(row.created_at),
    )


def _pack_to_row(pack: ApplicationPack) -> ApplicationPackRow:
    return ApplicationPackRow(
        id=pack.id,
        job_listing_id=pack.job_listing_id,
        version_num=pack.version_num,
        status=pack.status,
        selected_bullet_ids_json=json.dumps(list(pack.selected_bullet_ids)),
        resume_tex_source=pack.resume_tex_source,
        cover_letter_text=pack.cover_letter_text,
        recommended_skills_json=json.dumps(list(pack.recommended_skills)),
        guidance_prompt=pack.guidance_prompt,
        pdf_blob_path=pack.pdf_blob_path,
        llm_provider_used=pack.llm_provider_used,
        token_cost_usd=pack.token_cost_usd,
        created_at=_format_iso_utc(pack.created_at),
    )


class SqlAlchemyPackRepository:
    """SQLite WAL-backed `PackRepository` for DB-003."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

    async def check_ready(self) -> bool:
        """Verify DB-003 connectivity with `SELECT 1`."""
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def save_pack(self, pack: ApplicationPack) -> ApplicationPack:
        """Insert or update an `ApplicationPack` row by primary key."""
        async with self._session_factory() as session:
            existing = await session.get(ApplicationPackRow, pack.id)
            if existing is None:
                row = _pack_to_row(pack)
                session.add(row)
            else:
                existing.job_listing_id = pack.job_listing_id
                existing.version_num = pack.version_num
                existing.status = pack.status
                existing.selected_bullet_ids_json = json.dumps(list(pack.selected_bullet_ids))
                existing.resume_tex_source = pack.resume_tex_source
                existing.cover_letter_text = pack.cover_letter_text
                existing.recommended_skills_json = json.dumps(list(pack.recommended_skills))
                existing.guidance_prompt = pack.guidance_prompt
                existing.pdf_blob_path = pack.pdf_blob_path
                existing.llm_provider_used = pack.llm_provider_used
                existing.token_cost_usd = pack.token_cost_usd
                existing.created_at = _format_iso_utc(pack.created_at)
                row = existing

            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise DomainError(
                    "PACK_VERSION_CONFLICT",
                    (
                        f"Pack version {pack.version_num} already exists "
                        f"for job {pack.job_listing_id}."
                    ),
                    status_code=409,
                ) from exc
            return _row_to_pack(row)

    async def append_version(self, pack: ApplicationPack) -> ApplicationPack:
        """Append a new version row for `(job_listing_id, version_num)`."""
        async with self._session_factory() as session:
            row = _pack_to_row(pack)
            session.add(row)
            try:
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise DomainError(
                    "PACK_VERSION_CONFLICT",
                    (
                        f"Pack version {pack.version_num} already exists "
                        f"for job {pack.job_listing_id}."
                    ),
                    status_code=409,
                ) from exc
            return _row_to_pack(row)

    async def get_latest_pack(self, pack_id: str) -> ApplicationPack | None:
        """Resolve `pack_id` to its job series and return the highest `version_num`."""
        async with self._session_factory() as session:
            anchor = await session.get(ApplicationPackRow, pack_id)
            if anchor is None:
                return None
            stmt = (
                select(ApplicationPackRow)
                .where(ApplicationPackRow.job_listing_id == anchor.job_listing_id)
                .order_by(ApplicationPackRow.version_num.desc())
                .limit(1)
            )
            latest = (await session.execute(stmt)).scalar_one_or_none()
            return _row_to_pack(latest) if latest is not None else None

    async def get_latest_by_job(self, job_listing_id: str) -> ApplicationPack | None:
        """Return the highest `version_num` row for `job_listing_id`, if any."""
        async with self._session_factory() as session:
            stmt = (
                select(ApplicationPackRow)
                .where(ApplicationPackRow.job_listing_id == job_listing_id)
                .order_by(ApplicationPackRow.version_num.desc())
                .limit(1)
            )
            latest = (await session.execute(stmt)).scalar_one_or_none()
            return _row_to_pack(latest) if latest is not None else None

    async def list_versions(self, pack_id: str) -> list[ApplicationPack]:
        """List all saved versions in `pack_id`'s series ordered ascending."""
        async with self._session_factory() as session:
            anchor = await session.get(ApplicationPackRow, pack_id)
            if anchor is None:
                return []
            stmt = (
                select(ApplicationPackRow)
                .where(ApplicationPackRow.job_listing_id == anchor.job_listing_id)
                .order_by(ApplicationPackRow.version_num.asc())
            )
            rows = (await session.execute(stmt)).scalars().all()
            return [_row_to_pack(row) for row in rows]

    async def revert_to_prior_version(self, pack_id: str) -> ApplicationPack:
        """Delete the latest version row and return `version_num - 1` or raise 409."""
        async with self._session_factory() as session:
            anchor = await session.get(ApplicationPackRow, pack_id)
            if anchor is None:
                raise DomainError(
                    "PACK_NOT_FOUND",
                    f"Application pack {pack_id} not found.",
                    status_code=404,
                )

            stmt = (
                select(ApplicationPackRow)
                .where(ApplicationPackRow.job_listing_id == anchor.job_listing_id)
                .order_by(ApplicationPackRow.version_num.desc())
            )
            rows = (await session.execute(stmt)).scalars().all()
            if len(rows) < 2:
                raise DomainError(
                    "NO_PRIOR_VERSION",
                    "No prior version is available to revert to.",
                    status_code=409,
                )

            latest_row = rows[0]
            prior_row = rows[1]
            prior_pack = _row_to_pack(prior_row)
            await session.delete(latest_row)
            await session.commit()
            return prior_pack

    async def record_ai_usage(self, record: AiUsageRecord) -> AiUsageRecord:
        """Persist an `AiUsageRecord` row into `ai_usage_records`."""
        async with self._session_factory() as session:
            row = AiUsageRecordRow(
                id=record.id,
                pack_id=record.pack_id,
                task=record.task,
                provider=record.provider,
                model=record.model,
                prompt_tokens=record.prompt_tokens,
                completion_tokens=record.completion_tokens,
                cost_usd=record.cost_usd,
                recorded_at=_format_iso_utc(record.recorded_at),
            )
            session.add(row)
            await session.commit()
            return record

    async def get_monthly_spend_usd(self, year: int, month: int) -> float:
        """Sum recorded LLM USD spend for the given UTC `(year, month)`."""
        month_prefix = f"{year:04d}-{month:02d}-%"
        async with self._session_factory() as session:
            stmt = select(func.coalesce(func.sum(AiUsageRecordRow.cost_usd), 0.0)).where(
                AiUsageRecordRow.recorded_at.like(month_prefix)
            )
            total = (await session.execute(stmt)).scalar_one()
            return float(total or 0.0)

    async def get_idempotent_pack_id(self, idempotency_key: str) -> str | None:
        """Return cached `pack_id` for `idempotency_key`, if present."""
        async with self._session_factory() as session:
            row = await session.get(PackIdempotencyRow, idempotency_key)
            return row.pack_id if row is not None else None

    async def save_idempotent_pack_id(
        self,
        idempotency_key: str,
        pack_id: str,
        created_at: datetime,
    ) -> None:
        """Persist an `idempotency_key -> pack_id` mapping idempotently."""
        async with self._session_factory() as session:
            existing = await session.get(PackIdempotencyRow, idempotency_key)
            if existing is None:
                session.add(
                    PackIdempotencyRow(
                        idempotency_key=idempotency_key,
                        pack_id=pack_id,
                        created_at=_format_iso_utc(created_at),
                    )
                )
                await session.commit()

    async def has_processed_event(self, event_id: str) -> bool:
        """Return True if `event_id` exists in `processed_events`."""
        async with self._session_factory() as session:
            row = await session.get(ProcessedEventRow, event_id)
            return row is not None

    async def mark_event_processed(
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

    async def clear_all_data(self) -> None:
        """Delete all DB-003 rows and run SQLite VACUUM in autocommit mode (EVT-007)."""
        async with self._session_factory() as session:
            await session.execute(delete(ApplicationPackRow))
            await session.execute(delete(AiUsageRecordRow))
            await session.execute(delete(ProcessedEventRow))
            await session.execute(delete(PackIdempotencyRow))
            await session.commit()

        async with self._engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))
