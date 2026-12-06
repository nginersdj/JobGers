"""Persistence port protocol for SVC-001 (DB-001)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from services.profile.domain.entities import MasterProfile, ResumeBullet


class ProfileRepository(Protocol):
    """Repository port managing MasterProfile, ResumeBullets, and idempotent uploads."""

    async def get_profile(self) -> tuple[MasterProfile, list[ResumeBullet]] | None: ...

    async def save_profile(self, profile: MasterProfile) -> MasterProfile: ...

    async def replace_bullets(
        self,
        profile_id: str,
        bullets: Sequence[ResumeBullet],
    ) -> list[ResumeBullet]: ...

    async def update_source_blob_path(
        self,
        profile_id: str,
        blob_path: str,
        updated_at: datetime,
    ) -> None: ...

    async def get_idempotent_upload(self, idempotency_key: str) -> list[ResumeBullet] | None: ...

    async def save_idempotent_upload(
        self,
        idempotency_key: str,
        bullets: Sequence[ResumeBullet],
    ) -> None: ...

    async def wipe_all(self) -> int: ...

    async def check_ready(self) -> bool: ...
