"""Pure domain entities and constants for SVC-004 tracker-service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

ApplicationStatus = Literal[
    "Applied",
    "UnderReview",
    "Interview",
    "Offer",
    "Rejected",
    "Withdrawn",
]

VALID_APPLICATION_STATUSES: frozenset[str] = frozenset(
    {
        "Applied",
        "UnderReview",
        "Interview",
        "Offer",
        "Rejected",
        "Withdrawn",
    }
)

RESPONDED_STATUSES: frozenset[ApplicationStatus] = frozenset(
    {
        "UnderReview",
        "Interview",
        "Offer",
        "Rejected",
    }
)

EVENT_EMAIL_STATUS_DETECTED = "email.status_detected.v1"
EVENT_SILENT_FOLLOWUP_DUE = "tracker.silent_followup_due.v1"
EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"

MIN_INSIGHTS_THRESHOLD = 5
MAX_COMPANY_LENGTH = 150
MAX_ROLE_TITLE_LENGTH = 200
MAX_NOTES_LENGTH = 5000


def normalize_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class TimelineEntry:
    """Immutable audit entry on a TrackedApplication timeline."""

    timestamp: datetime
    event: str
    detail: str


@dataclass(frozen=True, slots=True)
class PackMetadataSnapshot:
    """Snapshot of linked SVC-003 ApplicationPack metadata (API-008)."""

    pack_id: str
    version_num: int
    llm_provider_used: str
    status: str


@dataclass(frozen=True, slots=True)
class TrackedApplication:
    """Independent per-role application record (DB-004, BR-004)."""

    id: str
    job_listing_id: str | None
    application_pack_id: str | None
    company: str
    role_title: str
    job_url: str | None
    applied_at: datetime
    status: ApplicationStatus
    notes: str | None
    timeline: tuple[TimelineEntry, ...]
    last_status_change_at: datetime

    def days_since_update(self, now: datetime) -> int:
        """Return non-negative whole days elapsed since `last_status_change_at`."""
        delta = normalize_utc(now) - normalize_utc(self.last_status_change_at)
        return max(0, delta.days)


@dataclass(frozen=True, slots=True)
class ApplicationPage:
    """Cursor-paginated page of TrackedApplication records."""

    items: tuple[TrackedApplication, ...]
    next_cursor: str | None


@dataclass(frozen=True, slots=True)
class SilentApplicationSummary:
    """Summary of an `Applied` application with no update for >= silent_days (FR-011)."""

    id: str
    company: str
    role_title: str
    applied_at: datetime
    last_status_change_at: datetime
    days_since_update: int


@dataclass(frozen=True, slots=True)
class ResponseInsights:
    """Computed application funnel & silent follow-up insights (API-010, FR-011)."""

    total_applications: int
    min_threshold_met: bool
    by_status: dict[str, int]
    response_rate_pct: float
    silent_applications: tuple[SilentApplicationSummary, ...]


@dataclass(frozen=True, slots=True)
class ExportResult:
    """Exported binary spreadsheet payload and HTTP response metadata."""

    content: bytes
    media_type: str
    filename: str
