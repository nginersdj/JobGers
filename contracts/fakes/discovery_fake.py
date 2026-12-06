"""In-memory fake for SVC-002 (discovery-service: API-004..API-006, SM-001, SM-002)."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime, timedelta
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field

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

MAX_WATCHED_SOURCES = 50
DEDUP_WINDOW_DAYS = 60
AUTO_ARCHIVE_DAYS = 14

_TRACKING_PARAMS = frozenset({"refid", "trk", "trkinfo", "fbclid", "gclid"})

_COMPANY_SUFFIX_RE = re.compile(
    r"\b(?:private\s+limited|pvt\s+ltd|limited|ltd|india|inc|llc|llp|corp)\b",
    re.IGNORECASE,
)
_PUNCT_RE = re.compile(r"[^\w\s]+")
_CITY_ALIASES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bnew\s+delhi\b"), "delhi"),
    (re.compile(r"\bbangalore\b"), "bengaluru"),
    (re.compile(r"\bgurgaon\b"), "gurugram"),
    (re.compile(r"\bbombay\b"), "mumbai"),
    (re.compile(r"\bmadras\b"), "chennai"),
    (re.compile(r"\bcalcutta\b"), "kolkata"),
    (re.compile(r"\bpoona\b"), "pune"),
)

_SOURCE_PRIORITY: dict[str | None, int] = {
    "greenhouse": 2,
    "lever": 2,
    "ashby": 2,
    "career_page": 1,
    "apify_linkedin": 0,
    "apify_naukri": 0,
    None: 0,
}

_ALLOWED_SOURCE_TRANSITIONS: dict[JobSourceStatus, frozenset[JobSourceStatus]] = {
    "Active": frozenset({"Paused", "NeedsAttention"}),
    "NeedsAttention": frozenset({"Active", "Paused"}),
    "Paused": frozenset({"Active"}),
}

_ALLOWED_LISTING_TRANSITIONS: dict[JobListingStatus, frozenset[JobListingStatus]] = {
    "New": frozenset({"Approved", "Skipped", "Archived"}),
    "Skipped": frozenset({"New"}),
    "Archived": frozenset({"New"}),
    "Approved": frozenset({"Applied", "Skipped", "Expired"}),
    "Applied": frozenset(),
    "Expired": frozenset(),
}


def _utc_now_iso(now: datetime | None = None) -> str:
    dt = (now or datetime.now(tz=UTC)).astimezone(UTC)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def _collapse_ws(value: str) -> str:
    return " ".join(value.split())


def _normalize_company(value: str) -> str:
    cleaned = _PUNCT_RE.sub(" ", value.strip().lower())
    cleaned = _COMPANY_SUFFIX_RE.sub(" ", cleaned)
    return _collapse_ws(cleaned)


def _normalize_title(value: str) -> str:
    cleaned = _PUNCT_RE.sub(" ", value.strip().lower())
    return _collapse_ws(cleaned)


def _normalize_location(value: str) -> str:
    cleaned = _PUNCT_RE.sub(" ", value.strip().lower())
    cleaned = _collapse_ws(cleaned)
    for pattern, replacement in _CITY_ALIASES:
        cleaned = pattern.sub(replacement, cleaned)
    return _collapse_ws(cleaned)


def canonicalize_url(url: str) -> str:
    """Canonicalize URL for BR-002 deduplication."""
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    path = parsed.path.rstrip("/")
    kept_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if not (k.lower().startswith("utm_") or k.lower() in _TRACKING_PARAMS)
    ]
    kept_params.sort()
    query = urlencode(kept_params, doseq=True)
    return urlunparse((scheme, netloc, path, "", query, ""))


def compute_url_hash(url: str) -> str:
    """Compute SHA-256 hash of canonicalized URL (BR-002)."""
    canonical = canonicalize_url(url)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_composite_key(company: str, title: str, location_india: str) -> str:
    """Compute normalized composite dedup key (BR-002)."""
    return "|".join(
        [
            _normalize_company(company),
            _normalize_title(title),
            _normalize_location(location_india),
        ]
    )


def _validate_http_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise DomainError(
            "UNREACHABLE_SOURCE_URL",
            f"Invalid HTTP/HTTPS URL: {url}",
            422,
        )
    return url.strip()


class JobSource(BaseModel):
    """Watched job source configuration and health status (DB-002)."""

    id: str
    source_type: SourceType
    company_name: str = Field(min_length=1, max_length=120)
    source_url: str
    status: JobSourceStatus = "Active"
    consecutive_failures: int = Field(default=0, ge=0)
    last_error: str | None = Field(default=None, max_length=500)
    last_checked_at: str | None = None


class PaginatedSources(BaseModel):
    """Cursor-paginated job source response (API-004)."""

    items: list[JobSource]
    next_cursor: str | None = None


class JobListing(BaseModel):
    """Normalized job listing in the Daily Feed (DB-002)."""

    id: str
    source_id: str | None = None
    dedup_url_hash: str
    dedup_composite_key: str
    title: str = Field(min_length=1, max_length=200)
    company: str = Field(min_length=1, max_length=150)
    location_india: str
    salary_inr_min: int | None = Field(default=None, ge=0)
    salary_inr_max: int | None = Field(default=None, ge=0)
    job_url: str
    description_text: str | None = Field(default=None, max_length=50_000)
    status: JobListingStatus = "New"
    first_seen_at: str
    archived_at: str | None = None
    age_days: int = Field(default=0, ge=0)


class IncomingRawJob(BaseModel):
    """Raw discovered job input for fake manual fetch runs."""

    source_id: str | None = None
    source_type: SourceType | None = None
    title: str
    company: str
    location_india: str
    job_url: str
    salary_inr_min: int | None = None
    salary_inr_max: int | None = None
    description_text: str | None = None


DiscoverySourceState = Literal["pending", "running", "completed", "failed"]


class DiscoverySourceProgress(BaseModel):
    """Per-source progress entry within DiscoveryRunStatus (API-005)."""

    source_id: str
    company_name: str
    state: DiscoverySourceState = "completed"
    found_count: int = Field(default=0, ge=0)
    error: str | None = None


class DiscoveryRunStatus(BaseModel):
    """Ephemeral manual fetch run status (API-005)."""

    run_id: str
    status: Literal["running", "completed", "failed"] = "completed"
    new_unique_count: int = Field(default=0, ge=0)
    sources: list[DiscoverySourceProgress] = Field(default_factory=list[DiscoverySourceProgress])
    partial_errors: list[str] = Field(default_factory=list[str])


FetchRun = DiscoveryRunStatus


class PaginatedJobs(BaseModel):
    """Cursor-paginated job listing response (API-006)."""

    items: list[JobListing]
    next_cursor: str | None = None


class DiscoveryFake:
    """In-memory fake for SVC-002 (`API-004`..`API-006`, `SM-001`, `SM-002`)."""

    service_name: str = "discovery-service"

    def __init__(self) -> None:
        self._sources: dict[str, JobSource] = {}
        self._jobs: dict[str, JobListing] = {}
        self._runs: dict[str, DiscoveryRunStatus] = {}
        self._source_idempotency: dict[str, JobSource] = {}
        self._active_run_id: str | None = None

    def list_sources(self, *, limit: int = 100) -> list[JobSource]:
        """Handle API-004 GET /v1/sources (list convenience view)."""
        return [s.model_copy(deep=True) for s in list(self._sources.values())[:limit]]

    def list_sources_paginated(
        self,
        *,
        limit: int = 100,
        cursor: str | None = None,
    ) -> PaginatedSources:
        """Handle API-004 GET /v1/sources with cursor pagination."""
        all_sources = list(self._sources.values())
        offset = int(cursor) if cursor is not None else 0
        page = all_sources[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(all_sources) else None
        return PaginatedSources(
            items=[s.model_copy(deep=True) for s in page],
            next_cursor=next_cursor,
        )

    def create_source(
        self,
        *,
        source_type: SourceType,
        company_name: str,
        source_url: str,
        idempotency_key: str | None = None,
    ) -> JobSource:
        """Handle API-004 POST /v1/sources."""
        if idempotency_key and idempotency_key in self._source_idempotency:
            return self._source_idempotency[idempotency_key].model_copy(deep=True)

        normalized_url = _validate_http_url(source_url)
        if len(self._sources) >= MAX_WATCHED_SOURCES:
            raise DomainError(
                "MAX_SOURCES_EXCEEDED",
                f"Cannot watch more than {MAX_WATCHED_SOURCES} job sources",
                422,
            )
        for existing in self._sources.values():
            if canonicalize_url(existing.source_url) == canonicalize_url(normalized_url):
                raise DomainError(
                    "DUPLICATE_SOURCE_URL",
                    f"Source URL already configured: {normalized_url}",
                    409,
                )

        source = JobSource(
            id=new_uuid7(),
            source_type=source_type,
            company_name=company_name.strip(),
            source_url=normalized_url,
            status="Active",
        )
        self._sources[source.id] = source
        if idempotency_key:
            self._source_idempotency[idempotency_key] = source.model_copy(deep=True)
        return source.model_copy(deep=True)

    def update_source(
        self,
        source_id: str,
        *,
        status: JobSourceStatus | None = None,
        source_url: str | None = None,
        company_name: str | None = None,
    ) -> JobSource:
        """Handle API-004 PATCH /v1/sources/{id} enforcing SM-001."""
        source = self._sources.get(source_id)
        if source is None:
            raise DomainError("SOURCE_NOT_FOUND", f"Job source {source_id} not found", 404)

        if source_url is not None:
            validated = _validate_http_url(source_url)
            for other in self._sources.values():
                if other.id != source_id and canonicalize_url(other.source_url) == canonicalize_url(
                    validated
                ):
                    raise DomainError("DUPLICATE_SOURCE_URL", "Source URL already exists", 409)
            source.source_url = validated

        if company_name is not None:
            source.company_name = company_name.strip()

        if status is not None and status != source.status:
            allowed = _ALLOWED_SOURCE_TRANSITIONS[source.status]
            if status not in allowed:
                raise DomainError(
                    "INVALID_SOURCE_TRANSITION",
                    f"Cannot transition JobSource from {source.status} to {status}",
                    409,
                )
            if source.status == "NeedsAttention" and status == "Active":
                source.consecutive_failures = 0
                source.last_error = None
            source.status = status

        return source.model_copy(deep=True)

    def delete_source(self, source_id: str) -> None:
        """Handle API-004 DELETE /v1/sources/{id}."""
        if source_id not in self._sources:
            raise DomainError("SOURCE_NOT_FOUND", f"Job source {source_id} not found", 404)
        del self._sources[source_id]
        for job in self._jobs.values():
            if job.source_id == source_id:
                job.source_id = None

    def set_run_in_progress(self, run_id: str | None) -> None:
        """Test helper to simulate an active fetch run for 409 FETCH_ALREADY_RUNNING."""
        self._active_run_id = run_id

    def _resolve_raw_source_type(self, raw: IncomingRawJob) -> SourceType | None:
        if raw.source_type is not None:
            return raw.source_type
        if raw.source_id is not None and raw.source_id in self._sources:
            return self._sources[raw.source_id].source_type
        return None

    def trigger_fetch(
        self,
        *,
        seed_jobs: list[IncomingRawJob] | None = None,
        now: datetime | None = None,
    ) -> DiscoveryRunStatus:
        """Handle API-005 POST /v1/discovery/fetch with BR-002 60-day dedup & EC-002 tie-break."""
        if self._active_run_id is not None:
            raise DomainError(
                "FETCH_ALREADY_RUNNING",
                "A discovery fetch run is already in progress",
                409,
            )
        active_sources = [s for s in self._sources.values() if s.status == "Active"]
        if not active_sources:
            raise DomainError(
                "NO_ACTIVE_SOURCES",
                "At least one Active job source is required before fetching",
                422,
            )

        current_dt = (now or datetime.now(tz=UTC)).astimezone(UTC)
        cutoff = current_dt - timedelta(days=DEDUP_WINDOW_DAYS)
        now_iso = _utc_now_iso(current_dt)

        # Tuple: (raw, url_hash, comp_key, resolved_source_type)
        candidates: list[tuple[IncomingRawJob, str, str, SourceType | None]] = []
        for raw in seed_jobs or []:
            url_hash = compute_url_hash(raw.job_url)
            comp_key = compute_composite_key(raw.company, raw.title, raw.location_india)
            seen_recently = any(
                (existing.dedup_url_hash == url_hash or existing.dedup_composite_key == comp_key)
                and _parse_iso_utc(existing.first_seen_at) >= cutoff
                for existing in self._jobs.values()
            )
            if seen_recently:
                continue

            src_type = self._resolve_raw_source_type(raw)
            match_idx = next(
                (
                    idx
                    for idx, (_, c_url, c_comp, _) in enumerate(candidates)
                    if c_url == url_hash or c_comp == comp_key
                ),
                None,
            )
            if match_idx is None:
                candidates.append((raw, url_hash, comp_key, src_type))
            else:
                prev_src_type = candidates[match_idx][3]
                if _SOURCE_PRIORITY[src_type] > _SOURCE_PRIORITY[prev_src_type]:
                    candidates[match_idx] = (raw, url_hash, comp_key, src_type)

        added = 0
        found_by_source: dict[str, int] = {s.id: 0 for s in active_sources}
        for raw, url_hash, comp_key, _ in candidates:
            resolved_source_id = raw.source_id or active_sources[0].id
            listing = JobListing(
                id=new_uuid7(),
                source_id=resolved_source_id,
                dedup_url_hash=url_hash,
                dedup_composite_key=comp_key,
                title=raw.title,
                company=raw.company,
                location_india=raw.location_india,
                salary_inr_min=raw.salary_inr_min,
                salary_inr_max=raw.salary_inr_max,
                job_url=raw.job_url,
                description_text=raw.description_text,
                status="New",
                first_seen_at=now_iso,
                age_days=0,
            )
            self._jobs[listing.id] = listing
            added += 1
            if resolved_source_id in found_by_source:
                found_by_source[resolved_source_id] += 1

        for source in active_sources:
            source.last_checked_at = now_iso

        source_progress = [
            DiscoverySourceProgress(
                source_id=s.id,
                company_name=s.company_name,
                state="completed",
                found_count=found_by_source[s.id],
                error=None,
            )
            for s in active_sources
        ]
        run = DiscoveryRunStatus(
            run_id=new_uuid7(),
            status="completed",
            new_unique_count=added,
            sources=source_progress,
            partial_errors=[],
        )
        self._runs[run.run_id] = run
        return run.model_copy(deep=True)

    def get_fetch_run(self, run_id: str) -> DiscoveryRunStatus:
        """Handle API-005 GET /v1/discovery/runs/{run_id}."""
        run = self._runs.get(run_id)
        if run is None:
            raise DomainError("RUN_NOT_FOUND", f"Discovery run {run_id} not found", 404)
        return run.model_copy(deep=True)

    def list_jobs(
        self,
        *,
        status: JobListingStatus | None = None,
        company: str | None = None,
        source_id: str | None = None,
        source: str | None = None,
        q: str | None = None,
        limit: int = 30,
        cursor: str | None = None,
        now: datetime | None = None,
    ) -> PaginatedJobs:
        """Handle API-006 GET /v1/jobs."""
        items = list(self._jobs.values())
        if status is not None:
            items = [j for j in items if j.status == status]
        if company is not None:
            comp_lower = company.strip().lower()
            items = [j for j in items if comp_lower in j.company.lower()]

        effective_source = source_id or source
        if effective_source is not None:
            items = [
                j
                for j in items
                if j.source_id == effective_source
                or (
                    j.source_id is not None
                    and j.source_id in self._sources
                    and self._sources[j.source_id].source_type == effective_source
                )
            ]

        if q is not None:
            q_lower = q.strip().lower()
            items = [
                j
                for j in items
                if q_lower in j.title.lower()
                or q_lower in j.company.lower()
                or q_lower in j.location_india.lower()
            ]

        offset = int(cursor) if cursor is not None else 0
        page = items[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(items) else None

        current_dt = now.astimezone(UTC) if now is not None else None
        copied_items: list[JobListing] = []
        for item in page:
            copied = item.model_copy(deep=True)
            if current_dt is not None:
                copied.age_days = max(0, (current_dt - _parse_iso_utc(copied.first_seen_at)).days)
            copied_items.append(copied)

        return PaginatedJobs(items=copied_items, next_cursor=next_cursor)

    def update_job_status(
        self,
        job_id: str,
        *,
        status: JobListingStatus,
        description_text: str | None = None,
        now: datetime | None = None,
    ) -> JobListing:
        """Handle API-006 PATCH /v1/jobs/{id}/status enforcing SM-002."""
        job = self._jobs.get(job_id)
        if job is None:
            raise DomainError("JOB_NOT_FOUND", f"Job listing {job_id} not found", 404)

        if status != job.status:
            allowed = _ALLOWED_LISTING_TRANSITIONS[job.status]
            if status not in allowed:
                raise DomainError(
                    "INVALID_LISTING_TRANSITION",
                    f"Cannot transition JobListing from {job.status} to {status}",
                    409,
                )
            job.status = status
            if status == "Archived":
                job.archived_at = _utc_now_iso(now)
            elif status == "New":
                job.archived_at = None

        if description_text is not None:
            job.description_text = description_text
        return job.model_copy(deep=True)

    def archive_stale_jobs(self, *, now: datetime | None = None) -> int:
        """Archive unreviewed New jobs >= 14 days old (BR-005)."""
        current_dt = (now or datetime.now(tz=UTC)).astimezone(UTC)
        cutoff = current_dt - timedelta(days=AUTO_ARCHIVE_DAYS)
        archived_count = 0
        for job in self._jobs.values():
            if job.status == "New" and _parse_iso_utc(job.first_seen_at) <= cutoff:
                job.status = "Archived"
                job.archived_at = _utc_now_iso(current_dt)
                archived_count += 1
        return archived_count

    def clear_data(self) -> None:
        """Clear all sources, jobs, and fetch runs (EVT-007)."""
        self._sources.clear()
        self._jobs.clear()
        self._runs.clear()
        self._source_idempotency.clear()
        self._active_run_id = None


InMemoryDiscoveryClient = DiscoveryFake
