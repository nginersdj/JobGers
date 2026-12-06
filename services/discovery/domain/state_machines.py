"""State machines SM-001 (JobSource), SM-002 (JobListing), and BR-005 staleness rules."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from jobgers_shared.errors import DomainError

from services.discovery.domain.entities import (
    FAILURE_CIRCUIT_BREAKER_THRESHOLD,
    JobListing,
    JobListingStatus,
    JobSource,
    JobSourceStatus,
    normalize_utc,
)

ALLOWED_SOURCE_TRANSITIONS: dict[JobSourceStatus, frozenset[JobSourceStatus]] = {
    "Active": frozenset({"Paused", "NeedsAttention"}),
    "NeedsAttention": frozenset({"Active", "Paused"}),
    "Paused": frozenset({"Active"}),
}

ALLOWED_LISTING_TRANSITIONS: dict[JobListingStatus, frozenset[JobListingStatus]] = {
    "New": frozenset({"Approved", "Skipped", "Archived"}),
    "Skipped": frozenset({"New"}),
    "Archived": frozenset({"New"}),
    "Approved": frozenset({"Applied", "Skipped", "Expired"}),
    "Applied": frozenset(),
    "Expired": frozenset(),
}

MAX_LAST_ERROR_LENGTH = 500


def transition_source_status(source: JobSource, target_status: JobSourceStatus) -> JobSource:
    """Transition `JobSource.status` per SM-001 or raise 409 INVALID_SOURCE_TRANSITION."""
    if target_status == source.status:
        return source

    allowed = ALLOWED_SOURCE_TRANSITIONS[source.status]
    if target_status not in allowed:
        raise DomainError(
            "INVALID_SOURCE_TRANSITION",
            f"Cannot transition JobSource from {source.status} to {target_status}.",
            status_code=409,
        )

    if source.status == "NeedsAttention" and target_status == "Active":
        return replace(
            source,
            status=target_status,
            consecutive_failures=0,
            last_error=None,
        )
    return replace(source, status=target_status)


def record_source_failure(
    source: JobSource,
    error_message: str,
    checked_at: datetime,
    *,
    permanent: bool = False,
) -> tuple[JobSource, bool]:
    """Record a source fetch failure and trip circuit breaker at 5 failures or permanent error.

    Returns `(updated_source, transitioned_to_needs_attention)`.
    """
    new_failures = source.consecutive_failures + 1
    truncated_error = error_message.strip()[:MAX_LAST_ERROR_LENGTH] or "Unknown source fetch error."
    should_trip = permanent or new_failures >= FAILURE_CIRCUIT_BREAKER_THRESHOLD
    new_status: JobSourceStatus = "NeedsAttention" if should_trip else source.status
    tripped = should_trip and source.status != "NeedsAttention"
    updated = replace(
        source,
        status=new_status,
        consecutive_failures=new_failures,
        last_error=truncated_error,
        last_checked_at=normalize_utc(checked_at),
    )
    return updated, tripped


def record_source_success(source: JobSource, checked_at: datetime) -> JobSource:
    """Reset consecutive failure counters after a successful source fetch (SM-001)."""
    next_status: JobSourceStatus = "Active" if source.status == "NeedsAttention" else source.status
    return replace(
        source,
        status=next_status,
        consecutive_failures=0,
        last_error=None,
        last_checked_at=normalize_utc(checked_at),
    )


def transition_listing_status(
    listing: JobListing,
    target_status: JobListingStatus,
    now_utc: datetime,
    *,
    description_text: str | None = None,
) -> JobListing:
    """Transition `JobListing.status` per SM-002 or raise 409 INVALID_LISTING_TRANSITION."""
    if target_status != listing.status:
        allowed = ALLOWED_LISTING_TRANSITIONS[listing.status]
        if target_status not in allowed:
            raise DomainError(
                "INVALID_LISTING_TRANSITION",
                f"Cannot transition JobListing from {listing.status} to {target_status}.",
                status_code=409,
            )

    if target_status == "Archived" and listing.status != "Archived":
        archived_at: datetime | None = normalize_utc(now_utc)
    elif target_status == "New":
        archived_at = None
    else:
        archived_at = listing.archived_at

    updated_description = (
        description_text if description_text is not None else listing.description_text
    )
    return replace(
        listing,
        status=target_status,
        archived_at=archived_at,
        description_text=updated_description,
    )


def is_listing_stale_for_archive(
    listing: JobListing,
    now_utc: datetime,
    *,
    archive_days: int = 14,
) -> bool:
    """Return True if an unreviewed `New` listing is >= `archive_days` old (BR-005)."""
    return listing.status == "New" and listing.age_days(now_utc) >= archive_days
