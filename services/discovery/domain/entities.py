"""Pure domain entities, constants, and URL validation for SVC-002 discovery-service."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urlparse

from jobgers_shared.errors import DomainError

SourceType = Literal[
    "apify_linkedin",
    "apify_naukri",
    "greenhouse",
    "lever",
    "ashby",
    "career_page",
]
JobSourceStatus = Literal["Active", "Paused", "NeedsAttention"]
JobListingStatus = Literal["New", "Approved", "Skipped", "Archived", "Applied", "Expired"]
DiscoverySourceState = Literal["pending", "running", "completed", "failed"]
FetchRunStatus = Literal["running", "completed", "failed"]

VALID_SOURCE_TYPES: frozenset[str] = frozenset(
    {
        "apify_linkedin",
        "apify_naukri",
        "greenhouse",
        "lever",
        "ashby",
        "career_page",
    }
)
VALID_SOURCE_STATUSES: frozenset[str] = frozenset({"Active", "Paused", "NeedsAttention"})
VALID_LISTING_STATUSES: frozenset[str] = frozenset(
    {"New", "Approved", "Skipped", "Archived", "Applied", "Expired"}
)

MAX_WATCHED_SOURCES = 50
FAILURE_CIRCUIT_BREAKER_THRESHOLD = 5
OFFICIAL_ATS_TYPES: frozenset[str] = frozenset({"greenhouse", "lever", "ashby"})

EVENT_FETCH_COMPLETED = "discovery.fetch_completed.v1"
EVENT_JOB_APPROVED = "discovery.job_approved.v1"
EVENT_INTEGRATION_ISSUE = "system.integration_issue.v1"
EVENT_DATA_CLEAR_REQUESTED = "workspace.data_clear_requested.v1"

MAX_SOURCE_URL_LENGTH = 2048


def normalize_utc(dt: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def validate_source_url(url: str) -> str:
    """Validate an HTTP/HTTPS job source URL (SEC-007) or raise 422 UNREACHABLE_SOURCE_URL."""
    cleaned = url.strip()
    if not cleaned or len(cleaned) > MAX_SOURCE_URL_LENGTH:
        raise DomainError(
            "UNREACHABLE_SOURCE_URL",
            "Source URL must be a non-empty HTTP/HTTPS URL under 2048 characters.",
            status_code=422,
        )
    if any(ch.isspace() or ord(ch) < 32 for ch in cleaned):
        raise DomainError(
            "UNREACHABLE_SOURCE_URL",
            "Source URL contains invalid whitespace or control characters.",
            status_code=422,
        )

    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc:
        raise DomainError(
            "UNREACHABLE_SOURCE_URL",
            f"Source URL must use http or https with a valid host: {cleaned}",
            status_code=422,
        )

    try:
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise DomainError(
            "UNREACHABLE_SOURCE_URL",
            f"Source URL has an invalid host or port: {cleaned}",
            status_code=422,
        ) from exc

    if not hostname or hostname in {".", ".."}:
        raise DomainError(
            "UNREACHABLE_SOURCE_URL",
            f"Source URL must include a valid hostname: {cleaned}",
            status_code=422,
        )
    return cleaned


@dataclass(frozen=True, slots=True)
class JobSource:
    """Watched company career page, ATS board, or aggregator source (DB-002)."""

    id: str
    source_type: SourceType
    company_name: str
    source_url: str
    status: JobSourceStatus = "Active"
    consecutive_failures: int = 0
    last_error: str | None = None
    last_checked_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class JobListing:
    """Normalized deduplicated job listing in the Daily Feed (DB-002)."""

    id: str
    source_id: str | None
    dedup_url_hash: str
    dedup_composite_key: str
    title: str
    company: str
    location_india: str
    salary_inr_min: int | None
    salary_inr_max: int | None
    job_url: str
    description_text: str | None
    status: JobListingStatus
    first_seen_at: datetime
    archived_at: datetime | None = None

    def age_days(self, now_utc: datetime) -> int:
        """Compute non-negative age in whole days since `first_seen_at` (BR-005)."""
        delta = normalize_utc(now_utc) - normalize_utc(self.first_seen_at)
        return max(0, delta.days)


@dataclass(frozen=True, slots=True)
class RawDiscoveredJob:
    """Unsaved raw job returned by a `PORT-002` JobSource adapter."""

    title: str
    company: str
    location_india: str
    job_url: str
    source_id: str | None = None
    source_type: SourceType = "career_page"
    salary_inr_min: int | None = None
    salary_inr_max: int | None = None
    description_text: str | None = None


@dataclass(frozen=True, slots=True)
class SearchPreferences:
    """India job search preferences fetched from SVC-001 (`API-001`)."""

    target_titles: tuple[str, ...] = ()
    cities: tuple[str, ...] = ()
    remote_india: bool = True
    experience_level: str = "Senior"
    min_salary_inr: int | None = None
    exclusions: tuple[str, ...] = ()


@dataclass(slots=True)
class DiscoverySourceProgress:
    """Per-source progress item within an ephemeral `FetchRun` (API-005)."""

    source_id: str
    company_name: str
    state: DiscoverySourceState = "pending"
    found_count: int = 0
    error: str | None = None


def _empty_sources() -> list[DiscoverySourceProgress]:
    return []


def _empty_errors() -> list[str]:
    return []


@dataclass(slots=True)
class FetchRun:
    """Ephemeral in-memory manual discovery fetch run state (API-005)."""

    run_id: str
    status: FetchRunStatus = "running"
    new_unique_count: int = 0
    sources: list[DiscoverySourceProgress] = field(default_factory=_empty_sources)
    partial_errors: list[str] = field(default_factory=_empty_errors)
    below_target_20: bool = False
    started_at: datetime | None = None
    completed_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class JobPage:
    """Cursor-paginated page of `JobListing` entities (API-006)."""

    items: tuple[JobListing, ...]
    next_cursor: str | None = None


@dataclass(frozen=True, slots=True)
class JobSourcePage:
    """Cursor-paginated page of `JobSource` entities (API-004)."""

    items: tuple[JobSource, ...]
    next_cursor: str | None = None
