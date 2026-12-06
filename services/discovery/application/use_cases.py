"""Application use cases UC-004, UC-005, UC-006, and EVT-007 wipe for SVC-002."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any

from jobgers_shared.core_ports import Clock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import get_logger
from jobgers_shared.outbox import EventBus, OutboxEvent

from services.discovery.domain.dedup import (
    compute_composite_key,
    compute_url_hash,
    deduplicate_batch,
    is_official_ats,
)
from services.discovery.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_FETCH_COMPLETED,
    EVENT_INTEGRATION_ISSUE,
    EVENT_JOB_APPROVED,
    MAX_WATCHED_SOURCES,
    VALID_SOURCE_TYPES,
    DiscoverySourceProgress,
    FetchRun,
    JobListing,
    JobListingStatus,
    JobPage,
    JobSource,
    JobSourcePage,
    JobSourceStatus,
    RawDiscoveredJob,
    SearchPreferences,
    SourceType,
    normalize_utc,
    validate_source_url,
)
from services.discovery.domain.state_machines import (
    record_source_failure,
    record_source_success,
    transition_listing_status,
    transition_source_status,
)
from services.discovery.ports.job_source import (
    JobSourcePort,
    JobSourceRegistry,
    SourceFetchPermanentError,
)
from services.discovery.ports.profile_client import ProfileClient
from services.discovery.ports.repository import DiscoveryRepository

_logger = get_logger("services.discovery.use_cases")


def _is_excluded_company(company: str, exclusions: tuple[str, ...]) -> bool:
    if not exclusions:
        return False
    lowered = company.strip().lower()
    return any(ex.strip().lower() in lowered for ex in exclusions if ex.strip())


class DiscoveryService:
    """Application orchestrator for UC-004 (sources), UC-005 (manual fetch), UC-006 (feed)."""

    def __init__(
        self,
        repo: DiscoveryRepository,
        clock: Clock,
        profile_client: ProfileClient,
        source_registry: JobSourceRegistry,
        event_bus: EventBus | None = None,
        *,
        daily_target_max: int = 30,
        dedup_days: int = 60,
        archive_days: int = 14,
        fetch_concurrency: int = 5,
        source_timeout_seconds: float = 30.0,
        source_max_retries: int = 3,
        retry_sleep_fn: Callable[[float], Awaitable[None]] | None = None,
        id_factory: Callable[[], str] = new_uuid7,
        on_new_jobs_recorded: Callable[[int], None] | None = None,
    ) -> None:
        self._repo = repo
        self._clock = clock
        self._profile_client = profile_client
        self._source_registry = source_registry
        self._event_bus = event_bus
        self._daily_target_max = daily_target_max
        self._dedup_days = dedup_days
        self._archive_days = archive_days
        self._fetch_concurrency = fetch_concurrency
        self._source_timeout_seconds = source_timeout_seconds
        self._source_max_retries = source_max_retries
        self._retry_sleep_fn: Callable[[float], Awaitable[None]] = retry_sleep_fn or asyncio.sleep
        self._id_factory = id_factory
        self._on_new_jobs_recorded = on_new_jobs_recorded

        self._fetch_lock = asyncio.Lock()
        self._active_run_id: str | None = None
        self._last_run_id: str | None = None
        self._active_task: asyncio.Task[None] | None = None
        self._runs: dict[str, FetchRun] = {}

    def now_utc(self) -> datetime:
        """Return current timezone-aware UTC timestamp from injected `Clock`."""
        return normalize_utc(self._clock.now_utc())

    async def check_ready(self) -> bool:
        """Verify DB-002 connectivity for `/readyz`."""
        return await self._repo.ping()

    async def list_sources(
        self,
        *,
        limit: int = 100,
        cursor: str | None = None,
    ) -> JobSourcePage:
        """UC-004: List watched job sources with cursor pagination."""
        return await self._repo.list_sources(limit=limit, cursor=cursor)

    async def create_source(
        self,
        *,
        source_type: SourceType,
        company_name: str,
        source_url: str,
        idempotency_key: str | None = None,
    ) -> JobSource:
        """UC-004: Add a watched company/ATS job source (max 50, idempotent)."""
        if idempotency_key:
            cached = await self._repo.get_idempotent_source(idempotency_key)
            if cached is not None:
                return cached

        if source_type not in VALID_SOURCE_TYPES:
            raise DomainError(
                "UNSUPPORTED_SOURCE_TYPE",
                f"Unsupported source_type '{source_type}'.",
                status_code=422,
            )

        cleaned_name = company_name.strip()
        if not 1 <= len(cleaned_name) <= 120:
            raise DomainError(
                "VALIDATION_ERROR",
                "company_name must be between 1 and 120 characters.",
                status_code=422,
            )

        validated_url = validate_source_url(source_url)
        current_count = await self._repo.count_sources()
        if current_count >= MAX_WATCHED_SOURCES:
            raise DomainError(
                "MAX_SOURCES_EXCEEDED",
                f"Cannot watch more than {MAX_WATCHED_SOURCES} job sources.",
                status_code=422,
            )

        existing = await self._repo.get_source_by_url(validated_url)
        if existing is not None:
            raise DomainError(
                "DUPLICATE_SOURCE_URL",
                f"Source URL is already configured: {validated_url}",
                status_code=409,
            )

        source = JobSource(
            id=self._id_factory(),
            source_type=source_type,
            company_name=cleaned_name,
            source_url=validated_url,
            status="Active",
        )
        created = await self._repo.create_source(source, idempotency_key=idempotency_key)
        _logger.info("job_source_created", source_id=created.id, source_type=created.source_type)
        return created

    async def update_source(
        self,
        source_id: str,
        *,
        company_name: str | None = None,
        source_url: str | None = None,
        status: JobSourceStatus | None = None,
    ) -> JobSource:
        """UC-004: Update, pause, or resume a watched job source enforcing SM-001."""
        existing = await self._repo.get_source(source_id)
        if existing is None:
            raise DomainError(
                "SOURCE_NOT_FOUND",
                f"Job source '{source_id}' was not found.",
                status_code=404,
            )

        updated = existing
        if company_name is not None:
            cleaned_name = company_name.strip()
            if not 1 <= len(cleaned_name) <= 120:
                raise DomainError(
                    "VALIDATION_ERROR",
                    "company_name must be between 1 and 120 characters.",
                    status_code=422,
                )
            updated = replace(updated, company_name=cleaned_name)

        if source_url is not None:
            validated_url = validate_source_url(source_url)
            conflict = await self._repo.get_source_by_url(validated_url)
            if conflict is not None and conflict.id != source_id:
                raise DomainError(
                    "DUPLICATE_SOURCE_URL",
                    f"Source URL is already configured: {validated_url}",
                    status_code=409,
                )
            updated = replace(updated, source_url=validated_url)

        if status is not None:
            updated = transition_source_status(updated, status)

        saved = await self._repo.update_source(updated)
        _logger.info("job_source_updated", source_id=saved.id, status=saved.status)
        return saved

    async def delete_source(self, source_id: str) -> None:
        """UC-004: Delete a watched job source while preserving historical listings."""
        deleted = await self._repo.delete_source(source_id)
        if not deleted:
            raise DomainError(
                "SOURCE_NOT_FOUND",
                f"Job source '{source_id}' was not found.",
                status_code=404,
            )
        _logger.info("job_source_deleted", source_id=source_id)

    async def trigger_fetch(self, *, correlation_id: str | None = None) -> FetchRun:
        """UC-005 (BR-003): Start a manual discovery run with single-run mutex."""
        if self._active_run_id is not None or self._fetch_lock.locked():
            raise DomainError(
                "FETCH_ALREADY_RUNNING",
                "A discovery fetch run is already in progress.",
                status_code=409,
            )

        active_sources = await self._repo.list_active_sources()
        if not active_sources:
            raise DomainError(
                "NO_ACTIVE_SOURCES",
                "At least one Active job source is required before fetching.",
                status_code=422,
            )

        run_id = self._id_factory()
        corr_id = correlation_id or run_id
        progress_list = [
            DiscoverySourceProgress(
                source_id=src.id,
                company_name=src.company_name,
                state="pending",
                found_count=0,
                error=None,
            )
            for src in active_sources
        ]
        run = FetchRun(
            run_id=run_id,
            status="running",
            new_unique_count=0,
            sources=progress_list,
            partial_errors=[],
            started_at=self.now_utc(),
        )
        self._runs[run_id] = run
        self._active_run_id = run_id
        self._last_run_id = run_id
        self._active_task = asyncio.create_task(
            self._execute_fetch_run(run, active_sources, correlation_id=corr_id)
        )
        return run

    async def await_active_run(self) -> FetchRun | None:
        """Await completion of the currently active fetch run (for deterministic tests/shutdown)."""
        task = self._active_task
        if task is not None:
            await task
        if self._last_run_id is None:
            return None
        return self._runs.get(self._last_run_id)

    async def get_fetch_run(self, run_id: str) -> FetchRun:
        """UC-005: Return ephemeral `FetchRun` progress and partial errors."""
        run = self._runs.get(run_id)
        if run is None:
            raise DomainError(
                "RUN_NOT_FOUND",
                f"Discovery run '{run_id}' was not found.",
                status_code=404,
            )
        return run

    async def _load_preferences(self, correlation_id: str) -> SearchPreferences:
        try:
            return await self._profile_client.get_preferences(correlation_id=correlation_id)
        except Exception as exc:
            _logger.warning(
                "profile_preferences_fallback",
                error=type(exc).__name__,
                correlation_id=correlation_id,
            )
            return SearchPreferences()

    async def _fetch_source_with_retries(
        self,
        adapter: JobSourcePort,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> tuple[list[RawDiscoveredJob], str | None, bool]:
        """Run `adapter.search` with 30s timeout and retries.

        Returns `(jobs, error_message, permanent_failure)`.
        """
        total_attempts = 1 + self._source_max_retries
        last_error = "Unknown source error"
        for attempt in range(total_attempts):
            try:
                jobs = await asyncio.wait_for(
                    adapter.search(source, preferences),
                    timeout=self._source_timeout_seconds,
                )
                return jobs, None, False
            except SourceFetchPermanentError as exc:
                return [], str(exc) or type(exc).__name__, True
            except TimeoutError:
                last_error = f"Source timed out after {self._source_timeout_seconds}s"
            except Exception as exc:
                last_error = str(exc) or type(exc).__name__

            if attempt + 1 < total_attempts:
                await self._retry_sleep_fn(0.05 * (2**attempt))

        return [], last_error, False

    async def _execute_fetch_run(
        self,
        run: FetchRun,
        active_sources: Sequence[JobSource],
        *,
        correlation_id: str,
    ) -> None:
        async with self._fetch_lock:
            try:
                await self._run_fetch_pipeline(run, active_sources, correlation_id=correlation_id)
            finally:
                self._active_run_id = None

    async def _run_fetch_pipeline(
        self,
        run: FetchRun,
        active_sources: Sequence[JobSource],
        *,
        correlation_id: str,
    ) -> None:
        prefs = await self._load_preferences(correlation_id)
        now = self.now_utc()
        cutoff = now - timedelta(days=self._dedup_days)
        historical_url_hashes, historical_comp_keys = await self._repo.get_recent_dedup_keys(cutoff)

        dedup_lock = asyncio.Lock()
        semaphore = asyncio.Semaphore(self._fetch_concurrency)
        run_url_hashes: set[str] = set()
        run_comp_keys: set[str] = set()
        non_ats_by_key: dict[str, JobListing] = {}
        progress_by_id = {item.source_id: item for item in run.sources}
        source_types_by_id: dict[str, SourceType] = {
            src.id: src.source_type for src in active_sources
        }
        failed_sources: list[str] = []
        succeeded_count = 0

        ordered_sources = sorted(
            active_sources, key=lambda src: not is_official_ats(src.source_type)
        )

        async def _process_one(source: JobSource) -> None:
            nonlocal succeeded_count
            progress = progress_by_id[source.id]
            progress.state = "running"

            async with semaphore:
                try:
                    adapter = self._source_registry.resolve(source.source_type)
                    raw_jobs, err_msg, permanent = await self._fetch_source_with_retries(
                        adapter, source, prefs
                    )
                except DomainError as exc:
                    err_msg = exc.message
                    permanent = True
                    raw_jobs = []

                if err_msg is not None:
                    updated_src, tripped = record_source_failure(
                        source, err_msg, self.now_utc(), permanent=permanent
                    )
                    outbox_evt: OutboxEvent | None = None
                    if tripped:
                        evt_id = self._id_factory()
                        outbox_evt = OutboxEvent(
                            event_id=evt_id,
                            event_type=EVENT_INTEGRATION_ISSUE,
                            correlation_id=correlation_id,
                            occurred_at=self.now_utc(),
                            payload={
                                "event_id": evt_id,
                                "correlation_id": correlation_id,
                                "component": "job_source",
                                "target_name": source.company_name,
                                "reason": updated_src.last_error or err_msg,
                                "action_route": "/sources",
                            },
                        )
                    await self._repo.update_source_with_outbox(updated_src, outbox_evt)
                    if outbox_evt is not None:
                        await self._publish_event(outbox_evt)

                    progress.state = "failed"
                    progress.error = updated_src.last_error
                    run.partial_errors.append(f"{source.company_name}: {err_msg}")
                    failed_sources.append(source.company_name)
                    return

                filtered = [
                    job
                    for job in raw_jobs
                    if not _is_excluded_company(job.company, prefs.exclusions)
                ]
                to_insert: list[JobListing] = []
                to_upgrade: list[JobListing] = []

                async with dedup_lock:
                    source_is_ats = is_official_ats(source.source_type)
                    blocked_url_hashes = set(historical_url_hashes)
                    blocked_comp_keys = set(historical_comp_keys)
                    if source_is_ats:
                        blocked_url_hashes.update(
                            key for key in run_url_hashes if key not in non_ats_by_key
                        )
                        blocked_comp_keys.update(
                            key for key in run_comp_keys if key not in non_ats_by_key
                        )
                    else:
                        blocked_url_hashes.update(run_url_hashes)
                        blocked_comp_keys.update(run_comp_keys)

                    batch_unique = deduplicate_batch(
                        filtered,
                        existing_url_hashes=blocked_url_hashes,
                        existing_composite_keys=blocked_comp_keys,
                        source_types_by_id=source_types_by_id,
                    )
                    seen_now = self.now_utc()

                    for raw in batch_unique:
                        url_hash = compute_url_hash(raw.job_url)
                        comp_key = compute_composite_key(raw.company, raw.title, raw.location_india)
                        prior = non_ats_by_key.get(comp_key) or non_ats_by_key.get(url_hash)
                        if source_is_ats and prior is not None:
                            upgraded = replace(
                                prior,
                                source_id=source.id,
                                dedup_url_hash=url_hash,
                                job_url=raw.job_url.strip(),
                                salary_inr_min=raw.salary_inr_min,
                                salary_inr_max=raw.salary_inr_max,
                                description_text=(
                                    raw.description_text[:50_000]
                                    if raw.description_text is not None
                                    else None
                                ),
                            )
                            to_upgrade.append(upgraded)
                            run_url_hashes.add(url_hash)
                            run_comp_keys.add(comp_key)
                            non_ats_by_key.pop(prior.dedup_composite_key, None)
                            non_ats_by_key.pop(prior.dedup_url_hash, None)
                            non_ats_by_key.pop(comp_key, None)
                            non_ats_by_key.pop(url_hash, None)
                            continue

                        if run.new_unique_count + len(to_insert) >= self._daily_target_max:
                            continue

                        listing = JobListing(
                            id=self._id_factory(),
                            source_id=source.id,
                            dedup_url_hash=url_hash,
                            dedup_composite_key=comp_key,
                            title=raw.title.strip()[:200],
                            company=raw.company.strip()[:150],
                            location_india=raw.location_india.strip()[:120],
                            salary_inr_min=raw.salary_inr_min,
                            salary_inr_max=raw.salary_inr_max,
                            job_url=raw.job_url.strip(),
                            description_text=(
                                raw.description_text[:50_000]
                                if raw.description_text is not None
                                else None
                            ),
                            status="New",
                            first_seen_at=seen_now,
                            archived_at=None,
                        )
                        to_insert.append(listing)
                        run_url_hashes.add(url_hash)
                        run_comp_keys.add(comp_key)
                        if not source_is_ats:
                            non_ats_by_key[comp_key] = listing
                            non_ats_by_key[url_hash] = listing

                    if to_insert:
                        await self._repo.save_listings_batch(to_insert)
                        run.new_unique_count += len(to_insert)
                        if self._on_new_jobs_recorded is not None:
                            self._on_new_jobs_recorded(len(to_insert))

                    for upgraded_item in to_upgrade:
                        await self._repo.upgrade_listing_from_ats(upgraded_item)

                updated_src = record_source_success(source, self.now_utc())
                await self._repo.update_source(updated_src)
                progress.state = "completed"
                progress.found_count = len(to_insert) + len(to_upgrade)
                succeeded_count += 1

        await asyncio.gather(*(_process_one(src) for src in ordered_sources))

        run.completed_at = self.now_utc()
        run.below_target_20 = run.new_unique_count < 20
        run.status = "failed" if succeeded_count == 0 and failed_sources else "completed"

        evt_id = self._id_factory()
        fetch_completed = OutboxEvent(
            event_id=evt_id,
            event_type=EVENT_FETCH_COMPLETED,
            correlation_id=correlation_id,
            occurred_at=run.completed_at,
            payload={
                "event_id": evt_id,
                "correlation_id": correlation_id,
                "run_id": run.run_id,
                "new_unique_count": run.new_unique_count,
                "below_target_20": run.below_target_20,
                "failed_sources": failed_sources,
            },
        )
        await self._repo.save_outbox_event(fetch_completed)
        await self._publish_event(fetch_completed)

        _logger.info(
            "discovery_fetch_finished",
            run_id=run.run_id,
            status=run.status,
            new_unique_count=run.new_unique_count,
            below_target_20=run.below_target_20,
            failed_count=len(failed_sources),
            correlation_id=correlation_id,
        )

    async def _publish_event(self, event: OutboxEvent) -> None:
        if self._event_bus is None:
            return
        try:
            await self._event_bus.publish(event)
            dispatched = await self._event_bus.dispatch_pending()
            if dispatched > 0:
                await self._repo.mark_outbox_dispatched([event.event_id])
        except Exception as exc:
            _logger.warning(
                "outbox_dispatch_deferred",
                event_id=event.event_id,
                event_type=event.event_type,
                error=type(exc).__name__,
            )

    async def list_jobs(
        self,
        *,
        status: JobListingStatus | None = None,
        company: str | None = None,
        source: str | None = None,
        q: str | None = None,
        limit: int = 30,
        cursor: str | None = None,
    ) -> JobPage:
        """UC-006: List discovered jobs with filters, FTS5 search, and cursor pagination."""
        return await self._repo.list_jobs(
            status=status,
            company=company,
            source=source,
            q=q,
            limit=limit,
            cursor=cursor,
        )

    async def update_job_status(
        self,
        job_id: str,
        *,
        status: JobListingStatus,
        description_text: str | None = None,
        correlation_id: str | None = None,
    ) -> JobListing:
        """UC-006: Transition `JobListing.status` per SM-002 and emit EVT-002 on Approve."""
        existing = await self._repo.get_listing(job_id)
        if existing is None:
            raise DomainError(
                "JOB_NOT_FOUND",
                f"Job listing '{job_id}' was not found.",
                status_code=404,
            )

        now = self.now_utc()
        updated = transition_listing_status(
            existing,
            status,
            now,
            description_text=description_text,
        )

        outbox_event: OutboxEvent | None = None
        if updated.status == "Approved" and existing.status != "Approved":
            evt_id = self._id_factory()
            corr_id = correlation_id or evt_id
            outbox_event = OutboxEvent(
                event_id=evt_id,
                event_type=EVENT_JOB_APPROVED,
                correlation_id=corr_id,
                occurred_at=now,
                payload={
                    "event_id": evt_id,
                    "correlation_id": corr_id,
                    "job_listing_id": updated.id,
                    "company": updated.company,
                    "title": updated.title,
                },
            )

        saved = await self._repo.update_listing_status(updated, outbox_event=outbox_event)
        if outbox_event is not None:
            await self._publish_event(outbox_event)

        _logger.info(
            "job_listing_status_updated",
            job_id=saved.id,
            status=saved.status,
            correlation_id=correlation_id,
        )
        return saved

    async def archive_stale_jobs(self) -> int:
        """BR-005: Archive unreviewed `New` listings >= `archive_days` old using injected Clock."""
        now = self.now_utc()
        cutoff = now - timedelta(days=self._archive_days)
        count = await self._repo.archive_stale_listings(cutoff, now)
        if count > 0:
            _logger.info("stale_jobs_archived", archived_count=count)
        return count

    async def handle_internal_event(
        self,
        *,
        event_id: str,
        event_type: str,
        correlation_id: str,
        payload: Mapping[str, Any],
    ) -> dict[str, str]:
        """Consume internal events (`EVT-007` workspace data clear) idempotently."""
        del payload
        if event_type == EVENT_DATA_CLEAR_REQUESTED:
            if self._active_task is not None and not self._active_task.done():
                self._active_task.cancel()
                with suppress(asyncio.CancelledError):
                    await self._active_task
            await self._repo.wipe_all()
            self._runs.clear()
            self._active_run_id = None
            self._last_run_id = None
            _logger.info(
                "discovery_workspace_wiped",
                event_id=event_id,
                correlation_id=correlation_id,
            )
            return {"status": "wiped", "event_id": event_id}

        if await self._repo.is_event_processed(event_id):
            return {"status": "duplicate", "event_id": event_id}

        await self._repo.record_processed_event(event_id, event_type, self.now_utc())
        return {"status": "ignored", "event_id": event_id}
