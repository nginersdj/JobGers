"""Application use cases UC-001, UC-002, and UC-003 for SVC-001 profile-service."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from time import monotonic

from jobgers_shared.core_ports import Clock, Storage
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger
from jobgers_shared.outbox import EventBus, OutboxEvent

from services.profile.application.resume_parser import ResumeTextExtractor, parse_resume_text
from services.profile.domain.entities import (
    BulletEditInput,
    ClearAllResult,
    MasterProfile,
    PreferredLocations,
    ProfileUpdateInput,
    ResumeBullet,
)
from services.profile.domain.rules import (
    MAX_UPLOAD_BYTES,
    build_bullets_from_specs,
    validate_bullet_edits,
    validate_profile_update,
)
from services.profile.ports.peer_notifier import DataClearFanout
from services.profile.ports.repository import ProfileRepository

_logger = get_logger("services.profile.use_cases")


class ProfileService:
    """Application orchestrator for MasterProfile, ResumeBullets, and data-clear saga."""

    def __init__(
        self,
        repo: ProfileRepository,
        storage: Storage,
        clock: Clock,
        clear_fanout: DataClearFanout,
        event_bus: EventBus | None = None,
        text_extractor: ResumeTextExtractor | None = None,
        max_upload_bytes: int = MAX_UPLOAD_BYTES,
        id_factory: Callable[[], str] = new_uuid7,
    ) -> None:
        self._repo = repo
        self._storage = storage
        self._clock = clock
        self._clear_fanout = clear_fanout
        self._event_bus = event_bus
        self._text_extractor = text_extractor
        self._max_upload_bytes = max_upload_bytes
        self._id_factory = id_factory

    async def check_ready(self) -> bool:
        """Check whether DB-001 backing repository is ready."""
        return await self._repo.check_ready()

    async def get_profile(self) -> tuple[MasterProfile, list[ResumeBullet]]:
        """UC-001 read: Return current MasterProfile and ordered ResumeBullets."""
        record = await self._repo.get_profile()
        if record is None:
            raise DomainError(
                "PROFILE_NOT_FOUND",
                "Master profile has not been created yet",
                status_code=404,
            )
        profile, bullets = record
        return profile, sorted(bullets, key=lambda bullet: bullet.sort_order)

    async def upsert_profile(
        self,
        payload: ProfileUpdateInput,
    ) -> tuple[MasterProfile, list[ResumeBullet]]:
        """UC-001 write: Validate and save MasterProfile preferences idempotently."""
        validated = validate_profile_update(payload)
        existing = await self._repo.get_profile()
        profile_id = existing[0].id if existing is not None else self._id_factory()
        source_blob_path = existing[0].source_blob_path if existing is not None else None
        existing_bullets = existing[1] if existing is not None else []

        profile = MasterProfile(
            id=profile_id,
            full_name=validated.full_name,
            email=validated.email,
            phone=validated.phone,
            target_titles=validated.target_titles,
            preferred_locations=validated.preferred_locations,
            experience_level=validated.experience_level,
            min_salary_inr=validated.min_salary_inr,
            exclusions=validated.exclusions,
            source_blob_path=source_blob_path,
            updated_at=self._clock.now_utc(),
        )
        saved = await self._repo.save_profile(profile)
        _logger.info("profile_saved", profile_id=saved.id, bullet_count=len(existing_bullets))
        return saved, sorted(existing_bullets, key=lambda bullet: bullet.sort_order)

    async def update_bullets(
        self,
        edits: Sequence[BulletEditInput],
    ) -> tuple[MasterProfile, list[ResumeBullet]]:
        """UC-002: Edit or reorder ResumeBullets while preserving stable UUIDv7 IDs (BR-001)."""
        existing = await self._repo.get_profile()
        if existing is None:
            raise DomainError(
                "PROFILE_NOT_FOUND",
                "Master profile must exist before editing resume bullets",
                status_code=404,
            )
        profile, existing_bullets = existing
        updated_bullets = validate_bullet_edits(
            profile_id=profile.id,
            existing_bullets=existing_bullets,
            edits=edits,
            id_factory=self._id_factory,
        )
        saved_bullets = await self._repo.replace_bullets(profile.id, updated_bullets)
        _logger.info(
            "profile_bullets_updated", profile_id=profile.id, bullet_count=len(saved_bullets)
        )
        return profile, saved_bullets

    async def upload_resume(
        self,
        *,
        raw_text: str | None = None,
        file_bytes: bytes | None = None,
        filename: str | None = None,
        idempotency_key: str | None = None,
    ) -> list[ResumeBullet]:
        """UC-001 upload: Parse resume safely without overwriting preferences on error (EC-004)."""
        if idempotency_key:
            cached = await self._repo.get_idempotent_upload(idempotency_key)
            if cached is not None:
                return sorted(cached, key=lambda bullet: bullet.sort_order)

        extracted_text = await self._extract_and_validate_text(
            raw_text=raw_text,
            file_bytes=file_bytes,
            filename=filename,
        )
        specs = parse_resume_text(extracted_text)

        existing = await self._repo.get_profile()
        now = self._clock.now_utc()
        if existing is None:
            profile_id = self._id_factory()
            draft_profile = MasterProfile(
                id=profile_id,
                full_name="Pending Setup",
                email="pending@jobgers.local",
                phone=None,
                target_titles=("Software Engineer",),
                preferred_locations=PreferredLocations(cities=(), remote_india=True),
                experience_level="Mid",
                min_salary_inr=None,
                exclusions=(),
                source_blob_path=None,
                updated_at=now,
            )
            await self._repo.save_profile(draft_profile)
        else:
            profile_id = existing[0].id

        if file_bytes is not None:
            safe_name = _sanitize_filename(filename or "master-resume.txt")
            rel_path = f"{profile_id}/{safe_name}"
            stored_rel = self._storage.save_blob(rel_path, file_bytes)
            await self._repo.update_source_blob_path(
                profile_id=profile_id,
                blob_path=f"blobs/profile/{stored_rel}",
                updated_at=now,
            )

        bullets = build_bullets_from_specs(profile_id, specs, self._id_factory)
        saved_bullets = await self._repo.replace_bullets(profile_id, bullets)
        if idempotency_key:
            await self._repo.save_idempotent_upload(idempotency_key, saved_bullets)

        _logger.info(
            "resume_uploaded",
            profile_id=profile_id,
            bullet_count=len(saved_bullets),
        )
        return saved_bullets

    async def clear_all_personal_data(
        self,
        *,
        confirm: bool,
        correlation_id: str,
    ) -> ClearAllResult:
        """UC-003 / API-003: Wipe DB-001 + blobs and fan out EVT-007 within <5s (NFR-003)."""
        if not confirm:
            raise DomainError(
                "CONFIRMATION_REQUIRED",
                "Explicit confirmation {confirm: true} is required to clear all personal data",
                status_code=400,
            )

        start = monotonic()
        await self._repo.wipe_all()
        self._storage.delete_all()

        event_id = self._id_factory()
        requested_at = self._clock.now_utc()
        outcome = await self._clear_fanout.broadcast_data_clear(
            event_id=event_id,
            correlation_id=correlation_id,
            requested_at=requested_at,
        )

        if self._event_bus is not None:
            await self._event_bus.publish(
                OutboxEvent(
                    event_id=event_id,
                    event_type="workspace.data_clear_requested.v1",
                    correlation_id=correlation_id,
                    occurred_at=requested_at,
                    payload={
                        "event_id": event_id,
                        "correlation_id": correlation_id,
                        "requested_at": requested_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    },
                )
            )

        if outcome.failed_services:
            failed_names = sorted(outcome.failed_services.keys())
            raise DomainError(
                "PARTIAL_CLEAR_ERROR",
                f"Failed to clear peer services: {', '.join(failed_names)}. Retry to complete.",
                status_code=500,
                details={
                    "cleared_services": ["profile-service", *outcome.cleared_services],
                    "failed_services": outcome.failed_services,
                },
            )

        elapsed_ms = max(1, int((monotonic() - start) * 1000))
        _logger.info(
            "workspace_data_cleared",
            elapsed_ms=elapsed_ms,
            peer_count=len(outcome.cleared_services),
        )
        return ClearAllResult(
            cleared_services=("profile-service", *outcome.cleared_services),
            elapsed_ms=elapsed_ms,
        )

    async def _extract_and_validate_text(
        self,
        *,
        raw_text: str | None,
        file_bytes: bytes | None,
        filename: str | None,
    ) -> str:
        if file_bytes is not None:
            if len(file_bytes) > self._max_upload_bytes:
                raise DomainError(
                    "FILE_TOO_LARGE",
                    "Uploaded resume exceeds the 10 MB limit",
                    status_code=413,
                )
            if not file_bytes.strip():
                raise DomainError(
                    "INVALID_RESUME_FILE",
                    "Uploaded resume file is empty or unreadable",
                    status_code=422,
                )
            if self._text_extractor is not None:
                return await asyncio.to_thread(
                    self._text_extractor.extract_text,
                    filename,
                    file_bytes,
                )
            try:
                return file_bytes.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise DomainError(
                    "INVALID_RESUME_FILE",
                    "Uploaded resume file is not valid UTF-8 text",
                    status_code=422,
                ) from exc

        if raw_text is None:
            raise DomainError(
                "INVALID_RESUME_FILE",
                "Either an uploaded file or raw_text must be provided",
                status_code=422,
            )
        return raw_text


def _sanitize_filename(filename: str) -> str:
    leaf = filename.replace("\\", "/").split("/")[-1].strip()
    cleaned = "".join(ch if ch.isalnum() or ch in ".-_" else "_" for ch in leaf)
    return cleaned or "master-resume.txt"
