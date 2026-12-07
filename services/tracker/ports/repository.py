"""Repository port protocol for DB-004 (tracker-service)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from jobgers_shared.outbox import OutboxEvent

from services.tracker.domain.entities import (
    ApplicationPage,
    ApplicationStatus,
    TrackedApplication,
)


class TrackerRepository(Protocol):
    """Persistence contract for DB-004 (`tracked_applications`, outbox, idempotency)."""

    async def ping(self) -> bool: ...

    async def get_idempotent_application(
        self,
        idempotency_key: str,
    ) -> TrackedApplication | None: ...

    async def create_application(
        self,
        application: TrackedApplication,
        *,
        idempotency_key: str | None = None,
    ) -> TrackedApplication: ...

    async def get_application(self, app_id: str) -> TrackedApplication | None: ...

    async def list_applications(
        self,
        *,
        status: ApplicationStatus | None = None,
        q: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> ApplicationPage: ...

    async def list_all_applications(
        self,
        *,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> list[TrackedApplication]: ...

    async def update_application(
        self,
        application: TrackedApplication,
    ) -> TrackedApplication: ...

    async def delete_application(self, app_id: str) -> bool: ...

    async def save_outbox_event(self, event: OutboxEvent) -> None: ...

    async def is_event_processed(self, event_id: str) -> bool: ...

    async def record_processed_event(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None: ...

    async def wipe_all(self) -> None: ...
