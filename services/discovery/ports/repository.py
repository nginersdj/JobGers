"""Repository port protocol for DB-002 (discovery-service)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from jobgers_shared.outbox import OutboxEvent

from services.discovery.domain.entities import (
    JobListing,
    JobListingStatus,
    JobPage,
    JobSource,
    JobSourcePage,
    JobSourceStatus,
)


class DiscoveryRepository(Protocol):
    """Persistence contract for DB-002 (`job_sources`, `job_listings`, outbox, idempotency)."""

    async def ping(self) -> bool: ...

    async def count_sources(self) -> int: ...

    async def list_sources(
        self,
        *,
        limit: int = 100,
        cursor: str | None = None,
        status: JobSourceStatus | None = None,
    ) -> JobSourcePage: ...

    async def list_active_sources(self) -> list[JobSource]: ...

    async def get_source(self, source_id: str) -> JobSource | None: ...

    async def get_source_by_url(self, source_url: str) -> JobSource | None: ...

    async def get_idempotent_source(self, idempotency_key: str) -> JobSource | None: ...

    async def create_source(
        self,
        source: JobSource,
        *,
        idempotency_key: str | None = None,
    ) -> JobSource: ...

    async def update_source(self, source: JobSource) -> JobSource: ...

    async def update_source_with_outbox(
        self,
        source: JobSource,
        outbox_event: OutboxEvent | None = None,
    ) -> JobSource: ...

    async def delete_source(self, source_id: str) -> bool: ...

    async def get_recent_dedup_keys(self, cutoff: datetime) -> tuple[set[str], set[str]]: ...

    async def save_listings_batch(self, listings: Sequence[JobListing]) -> list[JobListing]: ...

    async def upgrade_listing_from_ats(self, listing: JobListing) -> JobListing: ...

    async def get_listing(self, job_id: str) -> JobListing | None: ...

    async def list_jobs(
        self,
        *,
        status: JobListingStatus | None = None,
        company: str | None = None,
        source: str | None = None,
        q: str | None = None,
        limit: int = 30,
        cursor: str | None = None,
    ) -> JobPage: ...

    async def update_listing_status(
        self,
        listing: JobListing,
        outbox_event: OutboxEvent | None = None,
    ) -> JobListing: ...

    async def archive_stale_listings(self, cutoff: datetime, archived_at: datetime) -> int: ...

    async def save_outbox_event(self, event: OutboxEvent) -> None: ...

    async def list_pending_outbox_events(self, limit: int = 50) -> list[OutboxEvent]: ...

    async def mark_outbox_dispatched(self, event_ids: Sequence[str]) -> None: ...

    async def is_event_processed(self, event_id: str) -> bool: ...

    async def record_processed_event(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None: ...

    async def wipe_all(self) -> None: ...
