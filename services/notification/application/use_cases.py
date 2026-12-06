"""Application use cases UC-015 and UC-016 for SVC-006 notification-service."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from jobgers_shared.core_ports import Clock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger

from services.notification.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    SUPPORTED_EVENT_TYPES,
    EventIngestResult,
    Notification,
    NotificationDedupWindow,
    NotificationPage,
    ProcessedEvent,
)
from services.notification.domain.rules import (
    build_notification_draft,
    is_dedup_window_active,
    merge_com002_notification,
    normalize_utc,
)
from services.notification.ports.repository import NotificationRepository

_logger = get_logger("services.notification.use_cases")


class NotificationService:
    """Application orchestrator for UC-015 (event ingestion) and UC-016 (list/read/dismiss)."""

    def __init__(
        self,
        repo: NotificationRepository,
        clock: Clock,
        *,
        retention_days: int = 90,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._retention_days = retention_days

    async def check_ready(self) -> bool:
        """Verify DB-006 connectivity for /readyz."""
        return await self._repo.ping()

    async def ingest_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
    ) -> EventIngestResult:
        """UC-015: Idempotently ingest a domain event and apply COM-001..COM-005 caps."""
        if event_type == EVENT_DATA_CLEAR_REQUESTED:
            await self._repo.wipe_all()
            _logger.info(
                "notification_workspace_wiped",
                event_id=event_id,
                correlation_id=correlation_id,
            )
            return EventIngestResult(
                status="wiped",
                event_id=event_id,
                notification_id=None,
            )

        existing_by_event = await self._repo.get_by_source_event_id(event_id)
        if existing_by_event is not None:
            _logger.info(
                "notification_event_duplicate",
                event_id=event_id,
                event_type=event_type,
                notification_id=existing_by_event.id,
            )
            return EventIngestResult(
                status="duplicate",
                event_id=event_id,
                notification_id=existing_by_event.id,
            )

        if await self._repo.is_event_processed(event_id):
            _logger.info(
                "notification_event_duplicate",
                event_id=event_id,
                event_type=event_type,
            )
            return EventIngestResult(
                status="duplicate",
                event_id=event_id,
                notification_id=None,
            )

        now = normalize_utc(self._clock.now_utc())
        processed = ProcessedEvent(
            event_id=event_id,
            event_type=event_type,
            processed_at=now,
        )

        if event_type not in SUPPORTED_EVENT_TYPES:
            await self._repo.record_processed_event(processed)
            _logger.info(
                "notification_event_ignored",
                event_id=event_id,
                event_type=event_type,
            )
            return EventIngestResult(
                status="ignored",
                event_id=event_id,
                reason=f"Unsupported event_type '{event_type}'.",
            )

        try:
            draft = build_notification_draft(event_type, correlation_id, payload, now)
        except ValueError as exc:
            raise DomainError(
                "INVALID_EVENT_PAYLOAD",
                str(exc),
                status_code=422,
            ) from exc

        existing_window = await self._repo.get_dedup_window(draft.dedup_key)
        if existing_window is not None:
            existing_notif = await self._repo.get_notification(existing_window.notification_id)
            if is_dedup_window_active(existing_window, now, existing_notif):
                if draft.batch_mergeable and existing_notif is not None:
                    new_count = existing_window.batch_count + 1
                    merged = merge_com002_notification(existing_notif, draft, new_count)
                    updated = await self._repo.update_notification_and_record_event(
                        merged,
                        draft.dedup_key,
                        new_count,
                        processed,
                    )
                    _logger.info(
                        "notification_event_batched",
                        event_id=event_id,
                        com_type=draft.com_type,
                        notification_id=updated.id,
                        batch_count=new_count,
                    )
                    return EventIngestResult(
                        status="batched",
                        event_id=event_id,
                        notification_id=updated.id,
                    )

                await self._repo.record_processed_event(processed)
                _logger.info(
                    "notification_event_suppressed",
                    event_id=event_id,
                    com_type=draft.com_type,
                    dedup_key=draft.dedup_key,
                )
                return EventIngestResult(
                    status="suppressed",
                    event_id=event_id,
                    notification_id=existing_window.notification_id,
                    reason=f"{draft.com_type} frequency cap active.",
                )

        notification = Notification(
            id=new_uuid7(),
            source_event_id=event_id,
            com_type=draft.com_type,
            title=draft.title,
            body=draft.body,
            target_route=draft.target_route,
            is_read=False,
            is_dismissed=False,
            created_at=now,
        )
        dedup_window = NotificationDedupWindow(
            dedup_key=draft.dedup_key,
            com_type=draft.com_type,
            notification_id=notification.id,
            window_expires_at=draft.window_expires_at,
            created_at=now,
            batch_count=1,
        )
        created = await self._repo.create_notification_with_dedup(
            notification,
            dedup_window,
            processed,
        )
        _logger.info(
            "notification_created",
            event_id=event_id,
            com_type=created.com_type,
            notification_id=created.id,
        )
        return EventIngestResult(
            status="created",
            event_id=event_id,
            notification_id=created.id,
        )

    async def list_notifications(
        self,
        *,
        unread_only: bool = False,
        limit: int = 30,
        cursor: str | None = None,
    ) -> NotificationPage:
        """UC-016: List active notifications with unread count and cursor pagination."""
        if limit < 1 or limit > 100:
            raise DomainError(
                "INVALID_LIMIT",
                "Query parameter 'limit' must be between 1 and 100.",
                status_code=422,
            )
        return await self._repo.list_notifications(
            unread_only=unread_only,
            limit=limit,
            cursor=cursor,
        )

    async def dismiss_notification(self, notification_id: str) -> Notification:
        """UC-016: Dismiss a single notification and mark it read."""
        dismissed = await self._repo.dismiss_notification(notification_id)
        if dismissed is None:
            raise DomainError(
                "NOTIFICATION_NOT_FOUND",
                f"Notification '{notification_id}' was not found.",
                status_code=404,
            )
        _logger.info("notification_dismissed", notification_id=notification_id)
        return dismissed

    async def mark_all_read(self) -> int:
        """UC-016: Mark all active unread notifications as read."""
        marked = await self._repo.mark_all_read()
        _logger.info("notifications_marked_read", marked_read=marked)
        return marked

    async def prune_expired(self) -> int:
        """Prune notifications older than `retention_days` using injected Clock."""
        cutoff = normalize_utc(self._clock.now_utc()) - timedelta(days=self._retention_days)
        pruned = await self._repo.prune_expired(cutoff)
        if pruned:
            _logger.info("notifications_pruned", pruned_count=pruned)
        return pruned
