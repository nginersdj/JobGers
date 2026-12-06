"""Unit tests for SVC-002 domain rules (BR-002, BR-005, SM-001, SM-002, EC-002, SEC-007)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7

from services.discovery.domain.dedup import (
    canonicalize_url,
    compute_composite_key,
    compute_url_hash,
    deduplicate_batch,
)
from services.discovery.domain.entities import (
    JobListing,
    JobListingStatus,
    JobSource,
    JobSourceStatus,
    RawDiscoveredJob,
    validate_source_url,
)
from services.discovery.domain.state_machines import (
    is_listing_stale_for_archive,
    record_source_failure,
    record_source_success,
    transition_listing_status,
    transition_source_status,
)


def _make_listing(
    *,
    status: JobListingStatus = "New",
    first_seen_at: datetime | None = None,
    archived_at: datetime | None = None,
) -> JobListing:
    seen = first_seen_at or datetime(2025, 12, 1, 9, 0, 0, tzinfo=UTC)
    return JobListing(
        id=new_uuid7(),
        source_id=new_uuid7(),
        dedup_url_hash=compute_url_hash("https://boards.greenhouse.io/razorpay/jobs/101"),
        dedup_composite_key=compute_composite_key("Razorpay", "Senior Engineer", "Bengaluru"),
        title="Senior Engineer",
        company="Razorpay",
        location_india="Bengaluru",
        salary_inr_min=3_500_000,
        salary_inr_max=4_800_000,
        job_url="https://boards.greenhouse.io/razorpay/jobs/101",
        description_text="Build high-throughput payments systems in Bengaluru.",
        status=status,
        first_seen_at=seen,
        archived_at=archived_at,
    )


def _make_source(
    *,
    status: JobSourceStatus = "Active",
    consecutive_failures: int = 0,
    last_error: str | None = None,
) -> JobSource:
    return JobSource(
        id=new_uuid7(),
        source_type="greenhouse",
        company_name="Razorpay",
        source_url="https://boards.greenhouse.io/razorpay",
        status=status,
        consecutive_failures=consecutive_failures,
        last_error=last_error,
    )


def test_BR002_dedup_60_day_window_razorpay_example() -> None:
    """BR-002 & EC-002: 60-day Razorpay worked example, URL/city/suffix norm, ATS tie-break."""
    # 1. URL canonicalization & tracking param stripping
    url_a = (
        "HTTPS://Boards.Greenhouse.IO:443/razorpay/jobs/9001/"
        "?utm_source=linkedin&utm_medium=feed&refId=abc&trk=xyz&trkinfo=123&fbclid=fb&gclid=gg&team=pay"
    )
    url_b = "https://boards.greenhouse.io/razorpay/jobs/9001?team=pay"
    assert canonicalize_url(url_a) == canonicalize_url(url_b)
    assert compute_url_hash(url_a) == compute_url_hash(url_b)

    # 2. Company suffix & punctuation normalization
    assert compute_composite_key(
        "Razorpay Pvt. Ltd.", "Senior Engineer", "Bangalore"
    ) == compute_composite_key("Razorpay India Private Limited", "Senior Engineer!", "Bengaluru")
    assert compute_composite_key("Acme, Inc.", "SDE-2", "Gurgaon") == compute_composite_key(
        "Acme LLC", "SDE 2", "Gurugram"
    )
    assert compute_composite_key("Beta Corp.", "Lead SRE", "Bombay") == compute_composite_key(
        "Beta LLP", "Lead SRE", "Mumbai"
    )
    assert compute_composite_key("Gamma Ltd", "Backend Dev", "Madras") == compute_composite_key(
        "Gamma Limited", "Backend Dev", "Chennai"
    )
    assert compute_composite_key("Delta India", "Staff Eng", "Calcutta") == compute_composite_key(
        "Delta", "Staff Eng", "Kolkata"
    )
    assert compute_composite_key("Epsilon", "Eng", "Poona") == compute_composite_key(
        "Epsilon", "Eng", "Pune"
    )
    assert compute_composite_key("Zeta", "Eng", "New Delhi") == compute_composite_key(
        "Zeta", "Eng", "Delhi"
    )

    # 3. Dec 3: Razorpay Senior Engineer Bengaluru on LinkedIn & Greenhouse -> keeps Greenhouse
    clock = FrozenClock(datetime(2025, 12, 3, 10, 0, 0, tzinfo=UTC))
    linkedin_src_id = new_uuid7()
    greenhouse_src_id = new_uuid7()

    linkedin_job = RawDiscoveredJob(
        title="Senior Engineer",
        company="Razorpay Pvt. Ltd.",
        location_india="Bangalore",
        job_url="https://www.linkedin.com/jobs/view/123456/?utm_source=feed&trk=public",
        source_id=linkedin_src_id,
        source_type="apify_linkedin",
        description_text="Short LinkedIn snippet.",
    )
    greenhouse_job = RawDiscoveredJob(
        title="Senior Engineer",
        company="Razorpay India",
        location_india="Bengaluru",
        job_url="https://boards.greenhouse.io/razorpay/jobs/9001",
        source_id=greenhouse_src_id,
        source_type="greenhouse",
        description_text="Full official Greenhouse job description.",
    )

    dec3_winners = deduplicate_batch(
        [linkedin_job, greenhouse_job],
        source_types_by_id={
            linkedin_src_id: "apify_linkedin",
            greenhouse_src_id: "greenhouse",
        },
    )
    assert len(dec3_winners) == 1
    assert dec3_winners[0].source_type == "greenhouse"
    assert dec3_winners[0].source_id == greenhouse_src_id

    # Persist Dec 3 winner
    persisted = [
        JobListing(
            id=new_uuid7(),
            source_id=dec3_winners[0].source_id,
            dedup_url_hash=compute_url_hash(dec3_winners[0].job_url),
            dedup_composite_key=compute_composite_key(
                dec3_winners[0].company,
                dec3_winners[0].title,
                dec3_winners[0].location_india,
            ),
            title=dec3_winners[0].title,
            company=dec3_winners[0].company,
            location_india=dec3_winners[0].location_india,
            salary_inr_min=None,
            salary_inr_max=None,
            job_url=dec3_winners[0].job_url,
            description_text=dec3_winners[0].description_text,
            status="New",
            first_seen_at=clock.now_utc(),
        )
    ]

    def active_keys(now_utc: datetime) -> tuple[set[str], set[str]]:
        cutoff = now_utc - timedelta(days=60)
        recent = [item for item in persisted if item.first_seen_at >= cutoff]
        return (
            {item.dedup_url_hash for item in recent},
            {item.dedup_composite_key for item in recent},
        )

    # 4. Dec 20 (day 17): reappears on LinkedIn -> hidden as duplicate
    clock.advance(days=17)
    assert clock.now_utc().date().isoformat() == "2025-12-20"
    dec20_urls, dec20_keys = active_keys(clock.now_utc())
    dec20_winners = deduplicate_batch(
        [linkedin_job],
        existing_url_hashes=dec20_urls,
        existing_composite_keys=dec20_keys,
    )
    assert dec20_winners == []

    # 5. Feb 5 (day 64 from Dec 3): outside 60-day window -> re-allowed as fresh opening
    clock.advance(days=47)
    assert clock.now_utc().date().isoformat() == "2026-02-05"
    feb5_urls, feb5_keys = active_keys(clock.now_utc())
    feb5_winners = deduplicate_batch(
        [greenhouse_job],
        existing_url_hashes=feb5_urls,
        existing_composite_keys=feb5_keys,
    )
    assert len(feb5_winners) == 1


def test_BR005_14_day_auto_archive_and_restore() -> None:
    """BR-005: Dec 1 listing auto-archives on Dec 15 (day 14); Restore returns to New."""
    dec_1 = datetime(2025, 12, 1, 9, 0, 0, tzinfo=UTC)
    clock = FrozenClock(dec_1)
    listing = _make_listing(status="New", first_seen_at=dec_1)

    # Day 13 (Dec 14): still active, not eligible for auto-archive
    clock.advance(days=13)
    assert clock.now_utc().date().isoformat() == "2025-12-14"
    assert listing.age_days(clock.now_utc()) == 13
    assert is_listing_stale_for_archive(listing, clock.now_utc(), archive_days=14) is False

    # Day 14 (Dec 15): auto-archived with archived_at set
    clock.advance(days=1)
    assert clock.now_utc().date().isoformat() == "2025-12-15"
    assert listing.age_days(clock.now_utc()) == 14
    assert is_listing_stale_for_archive(listing, clock.now_utc(), archive_days=14) is True

    archived = transition_listing_status(listing, "Archived", clock.now_utc())
    assert archived.status == "Archived"
    assert archived.archived_at == clock.now_utc()

    # Non-New listings are never flagged stale for auto-archive
    approved = transition_listing_status(listing, "Approved", clock.now_utc())
    assert is_listing_stale_for_archive(approved, clock.now_utc(), archive_days=14) is False

    # Restore returns Archived -> New and clears archived_at
    clock.advance(days=2)
    restored = transition_listing_status(archived, "New", clock.now_utc())
    assert restored.status == "New"
    assert restored.archived_at is None


def test_SM001_5_fail_circuit_breaker_and_transitions() -> None:
    """SM-001: 5 consecutive failures or permanent error -> NeedsAttention; recovery resets."""
    clock = FrozenClock(datetime(2026, 3, 1, 8, 0, 0, tzinfo=UTC))
    src = _make_source(status="Active", consecutive_failures=0)

    # Failures 1..4 stay Active
    for attempt in range(1, 5):
        clock.advance(minutes=5)
        src, tripped = record_source_failure(src, f"Timeout #{attempt}", clock.now_utc())
        assert src.status == "Active"
        assert src.consecutive_failures == attempt
        assert tripped is False

    # 5th failure trips circuit breaker -> NeedsAttention
    clock.advance(minutes=5)
    src, tripped = record_source_failure(src, "Timeout #5", clock.now_utc())
    assert src.status == "NeedsAttention"
    assert src.consecutive_failures == 5
    assert src.last_error == "Timeout #5"
    assert tripped is True

    # Already NeedsAttention does not report a second transition
    clock.advance(minutes=5)
    src_repeat, tripped_repeat = record_source_failure(src, "Timeout #6", clock.now_utc())
    assert src_repeat.status == "NeedsAttention"
    assert src_repeat.consecutive_failures == 6
    assert tripped_repeat is False

    # Permanent 4xx / DNS error trips immediately on first failure
    fresh_src = _make_source(status="Active", consecutive_failures=0)
    perm_src, perm_tripped = record_source_failure(
        fresh_src,
        "HTTP 404 Not Found",
        clock.now_utc(),
        permanent=True,
    )
    assert perm_src.status == "NeedsAttention"
    assert perm_src.consecutive_failures == 1
    assert perm_tripped is True

    # Recovery via transition_source_status (NeedsAttention -> Active) resets failure state
    recovered = transition_source_status(perm_src, "Active")
    assert recovered.status == "Active"
    assert recovered.consecutive_failures == 0
    assert recovered.last_error is None

    # Recovery via record_source_success also resets failure count
    recovered_by_fetch = record_source_success(src, clock.now_utc())
    assert recovered_by_fetch.status == "Active"
    assert recovered_by_fetch.consecutive_failures == 0
    assert recovered_by_fetch.last_error is None

    # Allowed Pause / Resume transitions
    paused = transition_source_status(recovered, "Paused")
    assert paused.status == "Paused"
    resumed = transition_source_status(paused, "Active")
    assert resumed.status == "Active"
    paused_from_attn = transition_source_status(src, "Paused")
    assert paused_from_attn.status == "Paused"

    # Illegal transition: Paused -> NeedsAttention raises 409 INVALID_SOURCE_TRANSITION
    with pytest.raises(DomainError) as exc_info:
        transition_source_status(paused, "NeedsAttention")
    assert exc_info.value.code == "INVALID_SOURCE_TRANSITION"
    assert exc_info.value.status_code == 409


def test_SM002_listing_transitions_and_illegal_409() -> None:
    """SM-002: Valid transitions succeed; terminal/illegal transitions raise 409."""
    now = datetime(2026, 3, 10, 12, 0, 0, tzinfo=UTC)
    listing = _make_listing(status="New", first_seen_at=now)

    # New -> Skipped -> New
    skipped = transition_listing_status(listing, "Skipped", now)
    assert skipped.status == "Skipped"
    restored = transition_listing_status(skipped, "New", now)
    assert restored.status == "New"
    assert restored.archived_at is None

    # New -> Archived -> New
    archived = transition_listing_status(listing, "Archived", now)
    assert archived.status == "Archived"
    assert archived.archived_at == now
    unarchived = transition_listing_status(archived, "New", now)
    assert unarchived.status == "New"
    assert unarchived.archived_at is None

    # New -> Approved -> Applied (with manual JD update)
    approved = transition_listing_status(listing, "Approved", now, description_text="Updated JD")
    assert approved.status == "Approved"
    assert approved.description_text == "Updated JD"
    applied = transition_listing_status(approved, "Applied", now)
    assert applied.status == "Applied"

    # Approved -> Skipped / Expired
    assert transition_listing_status(approved, "Skipped", now).status == "Skipped"
    expired = transition_listing_status(approved, "Expired", now)
    assert expired.status == "Expired"

    # Terminal states Applied & Expired reject all transitions with 409 INVALID_LISTING_TRANSITION
    for terminal in (applied, expired):
        for target in ("New", "Approved", "Skipped", "Archived"):
            with pytest.raises(DomainError) as exc_info:
                transition_listing_status(terminal, target, now)
            assert exc_info.value.code == "INVALID_LISTING_TRANSITION"
            assert exc_info.value.status_code == 409

    # Non-terminal illegal transitions also raise 409 INVALID_LISTING_TRANSITION
    illegal_pairs: tuple[tuple[JobListingStatus, JobListingStatus], ...] = (
        ("New", "Applied"),
        ("New", "Expired"),
        ("Skipped", "Approved"),
        ("Archived", "Approved"),
    )
    for start_status, end_status in illegal_pairs:
        start_listing = _make_listing(status=start_status, first_seen_at=now)
        with pytest.raises(DomainError) as exc_info:
            transition_listing_status(start_listing, end_status, now)
        assert exc_info.value.code == "INVALID_LISTING_TRANSITION"
        assert exc_info.value.status_code == 409


def test_SEC007_url_validation_rejects_non_http() -> None:
    """SEC-007: Reject non-HTTP(S), malformed, whitespace, and oversized source URLs with 422."""
    valid_http = validate_source_url("  http://careers.example.in/jobs  ")
    assert valid_http == "http://careers.example.in/jobs"
    valid_https = validate_source_url("https://boards.greenhouse.io/razorpay")
    assert valid_https == "https://boards.greenhouse.io/razorpay"

    invalid_urls = [
        "",
        "   ",
        "ftp://boards.greenhouse.io/razorpay",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "https:///missing-host",
        "https://boards.greenhouse.io/has space",
        "https://boards.greenhouse.io/ctrl\nchar",
        "https://example.com/" + ("a" * 2040),
    ]
    for bad_url in invalid_urls:
        with pytest.raises(DomainError) as exc_info:
            validate_source_url(bad_url)
        assert exc_info.value.code == "UNREACHABLE_SOURCE_URL"
        assert exc_info.value.status_code == 422
