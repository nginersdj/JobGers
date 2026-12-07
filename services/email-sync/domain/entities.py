"""Pure domain entities and constants for SVC-005 email-sync-service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

AdapterType = Literal["imap", "gmail_oauth"]
EmailConnectionStatus = Literal["Connected", "Expired", "Disconnected"]
DetectedStatus = Literal["UnderReview", "Interview", "Offer", "Rejected"]
EmailMatchStatus = Literal[
    "Ignored",
    "AutoMatched",
    "NeedsReview",
    "ManuallyAssigned",
    "Dismissed",
]
ResolveAction = Literal["assign", "dismiss"]

VALID_ADAPTER_TYPES: frozenset[str] = frozenset({"imap", "gmail_oauth"})
VALID_CONNECTION_STATUSES: frozenset[str] = frozenset({"Connected", "Expired", "Disconnected"})
VALID_DETECTED_STATUSES: frozenset[str] = frozenset(
    {"UnderReview", "Interview", "Offer", "Rejected"}
)
VALID_EMAIL_MATCH_STATUSES: frozenset[str] = frozenset(
    {"Ignored", "AutoMatched", "NeedsReview", "ManuallyAssigned", "Dismissed"}
)
VALID_RESOLVE_ACTIONS: frozenset[str] = frozenset({"assign", "dismiss"})

MAX_SNIPPET_LENGTH = 400
MAX_SENDER_LENGTH = 255
MAX_SUBJECT_LENGTH = 500
DEFAULT_CONFIDENCE_THRESHOLD = 0.85

EVENT_EMAIL_STATUS_DETECTED = "email.status_detected.v1"
EVENT_EMAIL_AMBIGUOUS_FLAGGED = "email.ambiguous_flagged.v1"
EVENT_INTEGRATION_ISSUE = "system.integration_issue.v1"
EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"


def normalize_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def truncate_snippet(text: str, max_length: int = MAX_SNIPPET_LENGTH) -> str:
    """Collapse internal whitespace and truncate snippet strictly to `max_length` chars."""
    collapsed = " ".join(text.split())
    if len(collapsed) <= max_length:
        return collapsed
    if max_length <= 3:
        return collapsed[:max_length]
    return f"{collapsed[: max_length - 3].rstrip()}..."


@dataclass(frozen=True, slots=True)
class EmailConnection:
    """Read-only email connection metadata (DB-005; credentials never stored here)."""

    id: str
    adapter_type: AdapterType
    email_address: str
    imap_host: str | None
    status: EmailConnectionStatus
    last_checked_at: datetime | None


@dataclass(frozen=True, slots=True)
class EmailScanEvent:
    """Processed email scan record (DB-005; snippet minimized to <=400 chars)."""

    id: str
    provider_message_id: str
    sender: str
    subject: str
    received_at: datetime
    snippet: str
    detected_status: DetectedStatus | None
    confidence_score: float
    match_status: EmailMatchStatus
    matched_application_id: str | None
    candidate_company: str | None = None
    candidate_app_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class TrackedApplicationCandidate:
    """Active tracked application snapshot retrieved from SVC-004 (`API-009`)."""

    id: str
    company: str
    role_title: str
    status: str


@dataclass(frozen=True, slots=True)
class ClassificationDecision:
    """Deterministic classification output honoring `BR-006` and `EC-003`."""

    match_status: EmailMatchStatus
    detected_status: DetectedStatus | None
    confidence_score: float
    matched_application_id: str | None
    candidate_company: str | None
    candidate_app_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class EmailCheckSummary:
    """Summary returned by `API-011` `POST /v1/email/check`."""

    auto_updated: int
    ambiguous_flagged: int
    ignored: int


@dataclass(frozen=True, slots=True)
class PaginatedEmailEvents:
    """Cursor-paginated list of ambiguous `EmailScanEvent` records (`API-012`)."""

    items: tuple[EmailScanEvent, ...]
    next_cursor: str | None
