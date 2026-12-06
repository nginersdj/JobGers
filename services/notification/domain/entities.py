"""Domain entities and value objects for SVC-006 notification-service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

ComType = Literal["COM-001", "COM-002", "COM-003", "COM-004", "COM-005"]

EVENT_FETCH_COMPLETED = "discovery.fetch_completed.v1"
EVENT_EMAIL_STATUS_DETECTED = "email.status_detected.v1"
EVENT_EMAIL_AMBIGUOUS_FLAGGED = "email.ambiguous_flagged.v1"
EVENT_SILENT_FOLLOWUP_DUE = "tracker.silent_followup_due.v1"
EVENT_INTEGRATION_ISSUE = "system.integration_issue.v1"
EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"

SUPPORTED_EVENT_TYPES: frozenset[str] = frozenset(
    {
        EVENT_FETCH_COMPLETED,
        EVENT_EMAIL_STATUS_DETECTED,
        EVENT_EMAIL_AMBIGUOUS_FLAGGED,
        EVENT_SILENT_FOLLOWUP_DUE,
        EVENT_INTEGRATION_ISSUE,
        EVENT_DATA_CLEAR_REQUESTED,
    }
)


@dataclass(frozen=True, slots=True)
class Notification:
    """In-product notification banner entity (DB-006)."""

    id: str
    source_event_id: str
    com_type: ComType
    title: str
    body: str
    target_route: str
    is_read: bool
    is_dismissed: bool
    created_at: datetime


@dataclass(frozen=True, slots=True)
class NotificationDedupWindow:
    """Frequency-cap deduplication record for COM-001..COM-005."""

    dedup_key: str
    com_type: ComType
    notification_id: str
    window_expires_at: datetime | None
    created_at: datetime
    batch_count: int = 1


@dataclass(frozen=True, slots=True)
class ProcessedEvent:
    """Idempotency ledger record for consumed outbox events."""

    event_id: str
    event_type: str
    processed_at: datetime


@dataclass(frozen=True, slots=True)
class NotificationDraft:
    """Unsaved notification copy, deep link, and dedup metadata produced by domain rules."""

    com_type: ComType
    title: str
    body: str
    target_route: str
    dedup_key: str
    window_expires_at: datetime | None = None
    batch_mergeable: bool = False


@dataclass(frozen=True, slots=True)
class NotificationPage:
    """Cursor-paginated response page for API-013 GET /v1/notifications."""

    unread_count: int
    items: tuple[Notification, ...]
    next_cursor: str | None


IngestStatus = Literal["created", "batched", "suppressed", "duplicate", "wiped", "ignored"]


@dataclass(frozen=True, slots=True)
class EventIngestResult:
    """Result of processing a single domain event in UC-015."""

    status: IngestStatus
    event_id: str
    notification_id: str | None = None
    reason: str | None = None
