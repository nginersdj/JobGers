"""Persistence port protocol for DB-003 (pack-service)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from services.pack.domain.entities import AiUsageRecord, ApplicationPack


class PackRepository(Protocol):
    """Repository port for versioned ApplicationPacks, AI usage, idempotency, and events."""

    async def check_ready(self) -> bool: ...

    async def save_pack(self, pack: ApplicationPack) -> ApplicationPack: ...

    async def append_version(self, pack: ApplicationPack) -> ApplicationPack: ...

    async def get_latest_pack(self, pack_id: str) -> ApplicationPack | None: ...

    async def get_latest_by_job(self, job_listing_id: str) -> ApplicationPack | None: ...

    async def list_versions(self, pack_id: str) -> list[ApplicationPack]: ...

    async def revert_to_prior_version(self, pack_id: str) -> ApplicationPack: ...

    async def record_ai_usage(self, record: AiUsageRecord) -> AiUsageRecord: ...

    async def get_monthly_spend_usd(self, year: int, month: int) -> float: ...

    async def get_idempotent_pack_id(self, idempotency_key: str) -> str | None: ...

    async def save_idempotent_pack_id(
        self,
        idempotency_key: str,
        pack_id: str,
        created_at: datetime,
    ) -> None: ...

    async def has_processed_event(self, event_id: str) -> bool: ...

    async def mark_event_processed(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None: ...

    async def clear_all_data(self) -> None: ...
