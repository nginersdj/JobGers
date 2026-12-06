"""Async SQLite WAL repository implementation for DB-001."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from sqlalchemy import delete, event, select, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from services.profile.adapters.db.models import (
    MasterProfileRow,
    OutboxEventRow,
    ResumeBulletRow,
    UploadIdempotencyRow,
)
from services.profile.domain.entities import (
    ExperienceLevel,
    MasterProfile,
    PreferredLocations,
    ResumeBullet,
    SectionType,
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


def _parse_iso_utc(raw: str) -> datetime:
    normalized = raw.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _format_iso_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _row_to_profile(row: MasterProfileRow) -> MasterProfile:
    titles = tuple(str(item) for item in json.loads(row.target_titles_json))
    loc_data = cast(dict[str, Any], json.loads(row.preferred_locations_json))
    cities = tuple(str(c) for c in loc_data.get("cities", []))
    remote_india = bool(loc_data.get("remote_india", True))
    exclusions = tuple(str(item) for item in json.loads(row.exclusions_json))
    return MasterProfile(
        id=row.id,
        full_name=row.full_name,
        email=row.email,
        phone=row.phone,
        target_titles=titles,
        preferred_locations=PreferredLocations(cities=cities, remote_india=remote_india),
        experience_level=cast(ExperienceLevel, row.experience_level),
        min_salary_inr=row.min_salary_inr,
        exclusions=exclusions,
        source_blob_path=row.source_blob_path,
        updated_at=_parse_iso_utc(row.updated_at),
    )


def _row_to_bullet(row: ResumeBulletRow) -> ResumeBullet:
    tags = tuple(str(item) for item in json.loads(row.skills_tags_json))
    return ResumeBullet(
        id=row.id,
        profile_id=row.profile_id,
        section_type=cast(SectionType, row.section_type),
        org_or_title=row.org_or_title,
        date_range=row.date_range,
        content_text=row.content_text,
        skills_tags=tags,
        sort_order=row.sort_order,
    )


class SqlAlchemyProfileRepository:
    """Async SQLite WAL implementation of ProfileRepository."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            engine,
            expire_on_commit=False,
        )

    async def check_ready(self) -> bool:
        """Verify SQLite DB-001 responds to a lightweight readiness query."""
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def get_profile(self) -> tuple[MasterProfile, list[ResumeBullet]] | None:
        """Fetch singleton MasterProfile and ordered ResumeBullets."""
        async with self._session_factory() as session:
            row = await session.scalar(select(MasterProfileRow).limit(1))
            if row is None:
                return None
            bullet_rows = (
                await session.scalars(
                    select(ResumeBulletRow)
                    .where(ResumeBulletRow.profile_id == row.id)
                    .order_by(ResumeBulletRow.sort_order.asc())
                )
            ).all()
            return _row_to_profile(row), [_row_to_bullet(b) for b in bullet_rows]

    async def save_profile(self, profile: MasterProfile) -> MasterProfile:
        """Insert or update the singleton MasterProfile row."""
        async with self._session_factory() as session:
            existing = await session.get(MasterProfileRow, profile.id)
            loc_json = json.dumps(
                {
                    "cities": list(profile.preferred_locations.cities),
                    "remote_india": profile.preferred_locations.remote_india,
                }
            )
            titles_json = json.dumps(list(profile.target_titles))
            exclusions_json = json.dumps(list(profile.exclusions))
            updated_at_str = _format_iso_utc(profile.updated_at)

            if existing is None:
                row = MasterProfileRow(
                    id=profile.id,
                    full_name=profile.full_name,
                    email=profile.email,
                    phone=profile.phone,
                    target_titles_json=titles_json,
                    preferred_locations_json=loc_json,
                    experience_level=profile.experience_level,
                    min_salary_inr=profile.min_salary_inr,
                    exclusions_json=exclusions_json,
                    source_blob_path=profile.source_blob_path,
                    updated_at=updated_at_str,
                )
                session.add(row)
            else:
                existing.full_name = profile.full_name
                existing.email = profile.email
                existing.phone = profile.phone
                existing.target_titles_json = titles_json
                existing.preferred_locations_json = loc_json
                existing.experience_level = profile.experience_level
                existing.min_salary_inr = profile.min_salary_inr
                existing.exclusions_json = exclusions_json
                existing.source_blob_path = profile.source_blob_path
                existing.updated_at = updated_at_str

            await session.commit()
        return profile

    async def replace_bullets(
        self,
        profile_id: str,
        bullets: Sequence[ResumeBullet],
    ) -> list[ResumeBullet]:
        """Atomically replace all ResumeBullets for a profile."""
        async with self._session_factory() as session:
            await session.execute(
                delete(ResumeBulletRow).where(ResumeBulletRow.profile_id == profile_id)
            )
            for bullet in bullets:
                session.add(
                    ResumeBulletRow(
                        id=bullet.id,
                        profile_id=bullet.profile_id,
                        section_type=bullet.section_type,
                        org_or_title=bullet.org_or_title,
                        date_range=bullet.date_range,
                        content_text=bullet.content_text,
                        skills_tags_json=json.dumps(list(bullet.skills_tags)),
                        sort_order=bullet.sort_order,
                    )
                )
            await session.commit()
        return sorted(bullets, key=lambda item: item.sort_order)

    async def update_source_blob_path(
        self,
        profile_id: str,
        blob_path: str,
        updated_at: datetime,
    ) -> None:
        """Update only source_blob_path and updated_at on MasterProfile."""
        async with self._session_factory() as session:
            row = await session.get(MasterProfileRow, profile_id)
            if row is not None:
                row.source_blob_path = blob_path
                row.updated_at = _format_iso_utc(updated_at)
                await session.commit()

    async def get_idempotent_upload(self, idempotency_key: str) -> list[ResumeBullet] | None:
        """Return previously stored ResumeBullets for an Idempotency-Key if present."""
        async with self._session_factory() as session:
            row = await session.get(UploadIdempotencyRow, idempotency_key)
            if row is None:
                return None
            raw_items = cast(list[dict[str, Any]], json.loads(row.bullets_json))
            return [
                ResumeBullet(
                    id=str(item["id"]),
                    profile_id=str(item["profile_id"]),
                    section_type=cast(SectionType, item["section_type"]),
                    org_or_title=str(item["org_or_title"]),
                    date_range=cast(str | None, item.get("date_range")),
                    content_text=str(item["content_text"]),
                    skills_tags=tuple(str(t) for t in item.get("skills_tags", [])),
                    sort_order=int(item["sort_order"]),
                )
                for item in raw_items
            ]

    async def save_idempotent_upload(
        self,
        idempotency_key: str,
        bullets: Sequence[ResumeBullet],
    ) -> None:
        """Persist parsed bullets under an Idempotency-Key."""
        payload = [
            {
                "id": b.id,
                "profile_id": b.profile_id,
                "section_type": b.section_type,
                "org_or_title": b.org_or_title,
                "date_range": b.date_range,
                "content_text": b.content_text,
                "skills_tags": list(b.skills_tags),
                "sort_order": b.sort_order,
            }
            for b in bullets
        ]
        now_str = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        async with self._session_factory() as session:
            existing = await session.get(UploadIdempotencyRow, idempotency_key)
            if existing is None:
                session.add(
                    UploadIdempotencyRow(
                        idempotency_key=idempotency_key,
                        bullets_json=json.dumps(payload),
                        created_at=now_str,
                    )
                )
                await session.commit()

    async def wipe_all(self) -> int:
        """Delete all rows in DB-001 and execute SQLite VACUUM (FR-009.AC2, NFR-003)."""
        deleted = 0
        async with self._session_factory() as session:
            for model in (
                UploadIdempotencyRow,
                OutboxEventRow,
                ResumeBulletRow,
                MasterProfileRow,
            ):
                result = await session.execute(delete(model))
                deleted += int(getattr(result, "rowcount", 0) or 0)
            await session.commit()

        async with self._engine.connect() as conn:
            autocommit_conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
            await autocommit_conn.execute(text("VACUUM"))

        return deleted
