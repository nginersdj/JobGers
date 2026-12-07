"""Repository port protocol for DB-005 (SVC-005 email-sync-service)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from jobgers_shared.outbox import OutboxEvent
from services.email_sync.domain.entities import (
    EmailConnection,
    EmailScanEvent,
    PaginatedEmailEvents,
)


class EmailSyncRepository(Protocol):
    """Persistence contract for DB-005 (`email_connections`, `email_scan_events`, outbox)."""

    async def ping(self) -> bool: ...

    async def get_connection(self) -> EmailConnection | None: ...

    async def save_connection(self, connection: EmailConnection) -> EmailConnection: ...

    async def delete_connection(self) -> EmailConnection | None: ...

    async def has_message_id(self, provider_message_id: str) -> bool: ...

    async def save_scan_event(self, event: EmailScanEvent) -> EmailScanEvent: ...

    async def get_scan_event(self, event_id: str) -> EmailScanEvent | None: ...

    async def update_scan_event(self, event: EmailScanEvent) -> EmailScanEvent: ...

    async def list_ambiguous_events(
        self,
        *,
        limit: int = 25,
        cursor: str | None = None,
    ) -> PaginatedEmailEvents: ...

    async def save_outbox_event(self, event: OutboxEvent) -> None: ...

    async def is_event_processed(self, event_id: str) -> bool: ...

    async def record_processed_event(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None: ...

    async def wipe_all(self) -> None: ...
