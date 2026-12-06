"""In-memory fake for SVC-006 (notification-service: API-013 & UC-015)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field

ComType = Literal["COM-001", "COM-002", "COM-003", "COM-004", "COM-005"]

_EVENT_FETCH_COMPLETED = "discovery.fetch_completed.v1"
_EVENT_EMAIL_STATUS_DETECTED = "email.status_detected.v1"
_EVENT_EMAIL_AMBIGUOUS_FLAGGED = "email.ambiguous_flagged.v1"
_EVENT_SILENT_FOLLOWUP_DUE = "tracker.silent_followup_due.v1"
_EVENT_INTEGRATION_ISSUE = "system.integration_issue.v1"
_EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"


def _normalize_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(tz=UTC)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _format_iso_utc(dt: datetime) -> str:
    return _normalize_utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class _DedupEntry:
    com_type: ComType
    notification_id: str
    window_expires_at: datetime | None
    batch_count: int = 1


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
    """In-memory fake for SVC-006 (`API-013` and `UC-015` COM-001..COM-005 caps)."""

    service_name: str = "notification-service"

    def __init__(self) -> None:
        self._notifications: dict[str, Notification] = {}
        self._by_source_event: dict[str, str] = {}
        self._processed_events: set[str] = set()
        self._dedup_windows: dict[str, _DedupEntry] = {}

    def ingest_notification(
        self,
        *,
        source_event_id: str,
        com_type: ComType,
        title: str,
        body: str,
        target_route: str,
        now: datetime | None = None,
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
            created_at=_format_iso_utc(_normalize_utc(now)),
        )
        self._notifications[notif.id] = notif
        self._by_source_event[source_event_id] = notif.id
        self._processed_events.add(source_event_id)
        return notif.model_copy(deep=True)

    def ingest_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Ingest a domain event with full COM-001..COM-005 and EVT-007 parity."""
        current_time = _normalize_utc(now)

        if event_type == _EVENT_DATA_CLEAR_REQUESTED:
            self.clear_data()
            return {"status": "wiped", "event_id": event_id, "notification_id": None}

        existing_id = self._by_source_event.get(event_id)
        if existing_id is not None:
            return {"status": "duplicate", "event_id": event_id, "notification_id": existing_id}
        if event_id in self._processed_events:
            return {"status": "duplicate", "event_id": event_id, "notification_id": None}

        if event_type == _EVENT_FETCH_COMPLETED:
            run_id = str(payload["run_id"])
            count = int(payload["new_unique_count"])
            below = bool(payload.get("below_target_20", False))
            failed = [str(s) for s in payload.get("failed_sources", [])]
            noun = "opening" if count == 1 else "openings"
            title = f"{count} new {noun} found"
            parts = [f"Job fetch finished with {count} new unique {noun}."]
            if below:
                parts.append("Fewer than 20 matches were found.")
            if failed:
                parts.append(f"Some sources failed: {', '.join(failed)}.")
            return self._apply_cap(
                event_id=event_id,
                com_type="COM-001",
                dedup_key=f"COM-001:{run_id}",
                title=title,
                body=" ".join(parts),
                target_route="/feed",
                now=current_time,
                window_expires_at=None,
                batch_mergeable=False,
            )

        if event_type == _EVENT_EMAIL_STATUS_DETECTED:
            app_id = str(payload["tracked_application_id"])
            new_status = str(payload["new_status"])
            subject = str(payload["subject"])
            run_key = str(payload.get("run_id") or correlation_id)
            return self._apply_cap(
                event_id=event_id,
                com_type="COM-002",
                dedup_key=f"COM-002:{run_key}",
                title=f"Application status updated: {new_status}",
                body=f'Status updated to {new_status} from email "{subject}".',
                target_route=f"/tracker/{app_id}",
                now=current_time,
                window_expires_at=None,
                batch_mergeable=True,
            )

        if event_type == _EVENT_EMAIL_AMBIGUOUS_FLAGGED:
            email_event_id = str(payload["email_event_id"])
            sender = str(payload["sender"])
            subject = str(payload["subject"])
            company = str(payload["candidate_company"])
            return self._apply_cap(
                event_id=event_id,
                com_type="COM-003",
                dedup_key=f"COM-003:{email_event_id}",
                title=f"Ambiguous email needs review: {company}",
                body=f'Email from {sender} ("{subject}") matched {company}.',
                target_route=f"/tracker?ambiguous={email_event_id}",
                now=current_time,
                window_expires_at=None,
                batch_mergeable=False,
            )

        if event_type == _EVENT_INTEGRATION_ISSUE:
            component = str(payload["component"])
            target_name = str(payload["target_name"])
            reason = str(payload["reason"])
            action_route = str(payload.get("action_route") or "/settings")
            run_key = str(payload.get("run_id") or correlation_id)
            return self._apply_cap(
                event_id=event_id,
                com_type="COM-004",
                dedup_key=f"COM-004:{component}:{target_name}:{run_key}",
                title=f"Connection issue: {target_name}",
                body=f"{component} ({target_name}) needs attention: {reason}",
                target_route=action_route,
                now=current_time,
                window_expires_at=None,
                batch_mergeable=False,
            )

        if event_type == _EVENT_SILENT_FOLLOWUP_DUE:
            app_id = str(payload["tracked_application_id"])
            company = str(payload["company"])
            role_title = str(payload["role_title"])
            days_silent = int(payload["days_silent"])
            return self._apply_cap(
                event_id=event_id,
                com_type="COM-005",
                dedup_key=f"COM-005:{app_id}",
                title=f"Follow-up reminder: {company} — {role_title}",
                body=f"No updates on {role_title} at {company} for {days_silent} days.",
                target_route=f"/tracker/{app_id}",
                now=current_time,
                window_expires_at=current_time + timedelta(days=14),
                batch_mergeable=False,
            )

        self._processed_events.add(event_id)
        return {"status": "ignored", "event_id": event_id, "notification_id": None}

    def _apply_cap(
        self,
        *,
        event_id: str,
        com_type: ComType,
        dedup_key: str,
        title: str,
        body: str,
        target_route: str,
        now: datetime,
        window_expires_at: datetime | None,
        batch_mergeable: bool,
    ) -> dict[str, Any]:
        existing_entry = self._dedup_windows.get(dedup_key)
        if existing_entry is not None:
            existing_notif = self._notifications.get(existing_entry.notification_id)
            active = False
            if com_type in ("COM-001", "COM-004"):
                active = True
            elif com_type in ("COM-002", "COM-003"):
                active = existing_notif is not None and not existing_notif.is_dismissed
            elif com_type == "COM-005":
                active = (
                    existing_entry.window_expires_at is None
                    or now < existing_entry.window_expires_at
                )

            if active:
                if batch_mergeable and existing_notif is not None:
                    existing_entry.batch_count += 1
                    existing_notif.title = (
                        f"{existing_entry.batch_count} application updates from email"[:160]
                    )
                    existing_notif.body = f"{existing_notif.body} | {body}"[:500]
                    existing_notif.target_route = "/tracker"
                    existing_notif.is_read = False
                    self._processed_events.add(event_id)
                    return {
                        "status": "batched",
                        "event_id": event_id,
                        "notification_id": existing_notif.id,
                    }
                self._processed_events.add(event_id)
                return {
                    "status": "suppressed",
                    "event_id": event_id,
                    "notification_id": existing_entry.notification_id,
                }

        notif = self.ingest_notification(
            source_event_id=event_id,
            com_type=com_type,
            title=title,
            body=body,
            target_route=target_route,
            now=now,
        )
        self._dedup_windows[dedup_key] = _DedupEntry(
            com_type=com_type,
            notification_id=notif.id,
            window_expires_at=window_expires_at,
            batch_count=1,
        )
        return {"status": "created", "event_id": event_id, "notification_id": notif.id}

    def list_notifications(
        self,
        *,
        unread_only: bool = False,
        limit: int = 30,
        cursor: str | None = None,
    ) -> NotificationListResponse:
        """Handle API-013 GET /v1/notifications."""
        active = [n for n in self._notifications.values() if not n.is_dismissed]
        active.sort(key=lambda n: (n.created_at, n.id), reverse=True)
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
            if not notif.is_dismissed and not notif.is_read:
                notif.is_read = True
                updated += 1
        return updated

    def clear_data(self) -> None:
        """Clear all notifications (EVT-007)."""
        self._notifications.clear()
        self._by_source_event.clear()
        self._processed_events.clear()
        self._dedup_windows.clear()


InMemoryNotificationClient = NotificationFake
