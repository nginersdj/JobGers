"""Repository port protocol for DB-006 notification-service."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from services.notification.domain.entities import (
    Notification,
    NotificationDedupWindow,
    NotificationPage,
    ProcessedEvent,
)


class NotificationRepository(Protocol):
    """Persistence contract for DB-006 (`notifications`, `dedup_windows`, `processed_events`)."""

    async def ping(self) -> bool: ...

    async def is_event_processed(self, event_id: str) -> bool: ...

    async def get_by_source_event_id(self, source_event_id: str) -> Notification | None: ...

    async def get_notification(self, notification_id: str) -> Notification | None: ...

    async def get_dedup_window(self, dedup_key: str) -> NotificationDedupWindow | None: ...

    async def create_notification_with_dedup(
        self,
        notification: Notification,
        dedup_window: NotificationDedupWindow,
        processed_event: ProcessedEvent,
    ) -> Notification: ...

    async def update_notification_and_record_event(
        self,
        notification: Notification,
        dedup_key: str,
        new_batch_count: int,
        processed_event: ProcessedEvent,
    ) -> Notification: ...

    async def record_processed_event(self, processed_event: ProcessedEvent) -> None: ...

    async def list_notifications(
        self,
        *,
        unread_only: bool = False,
        limit: int = 30,
        cursor: str | None = None,
    ) -> NotificationPage: ...

    async def dismiss_notification(self, notification_id: str) -> Notification | None: ...

    async def mark_all_read(self) -> int: ...

    async def prune_expired(self, cutoff: datetime) -> int: ...

    async def wipe_all(self) -> None: ...
