"""In-memory fake for SVC-006 (notification-service: API-013)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field

ComType = Literal["COM-001", "COM-002", "COM-003", "COM-004", "COM-005"]


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Notification(BaseModel):
    """In-product notification banner record (DB-006)."""

    id: str
    source_event_id: str
    com_type: ComType
    title: str = Field(max_length=160)
    body: str = Field(max_length=500)
    target_route: str
    is_read: bool = False
    is_dismissed: bool = False
    created_at: str


class NotificationListResponse(BaseModel):
    """Response DTO for API-013 GET /v1/notifications."""

    unread_count: int
    items: list[Notification]
    next_cursor: str | None = None


class NotificationFake:
    """In-memory fake for SVC-006 (`API-013`)."""

    service_name: str = "notification-service"

    def __init__(self) -> None:
        self._notifications: dict[str, Notification] = {}
        self._by_source_event: dict[str, str] = {}

    def ingest_notification(
        self,
        *,
        source_event_id: str,
        com_type: ComType,
        title: str,
        body: str,
        target_route: str,
    ) -> Notification:
        """Idempotently ingest a notification from an upstream outbox event."""
        existing_id = self._by_source_event.get(source_event_id)
        if existing_id is not None:
            return self._notifications[existing_id].model_copy(deep=True)

        notif = Notification(
            id=new_uuid7(),
            source_event_id=source_event_id,
            com_type=com_type,
            title=title[:160],
            body=body[:500],
            target_route=target_route,
            is_read=False,
            is_dismissed=False,
            created_at=_utc_now_iso(),
        )
        self._notifications[notif.id] = notif
        self._by_source_event[source_event_id] = notif.id
        return notif.model_copy(deep=True)

    def list_notifications(
        self,
        *,
        unread_only: bool = False,
        limit: int = 30,
        cursor: str | None = None,
    ) -> NotificationListResponse:
        """Handle API-013 GET /v1/notifications."""
        active = [n for n in self._notifications.values() if not n.is_dismissed]
        unread_count = sum(1 for n in active if not n.is_read)
        filtered = [n for n in active if not n.is_read] if unread_only else active

        offset = int(cursor) if cursor is not None else 0
        page = filtered[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(filtered) else None
        return NotificationListResponse(
            unread_count=unread_count,
            items=[n.model_copy(deep=True) for n in page],
            next_cursor=next_cursor,
        )

    def dismiss_notification(self, notification_id: str) -> Notification:
        """Handle API-013 PATCH /v1/notifications/{id}/dismiss."""
        notif = self._notifications.get(notification_id)
        if notif is None:
            raise DomainError(
                "NOTIFICATION_NOT_FOUND",
                f"Notification {notification_id} not found",
                404,
            )
        notif.is_dismissed = True
        notif.is_read = True
        return notif.model_copy(deep=True)

    def mark_all_read(self) -> int:
        """Handle API-013 POST /v1/notifications/read-all."""
        updated = 0
        for notif in self._notifications.values():
            if not notif.is_read:
                notif.is_read = True
                updated += 1
        return updated

    def clear_data(self) -> None:
        """Clear all notifications (EVT-007)."""
        self._notifications.clear()
        self._by_source_event.clear()
