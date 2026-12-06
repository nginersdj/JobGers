"""PORT-002 JobSource protocol, registry, and RecordedFixtureJobSource."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Protocol

from jobgers_shared.errors import DomainError

from services.discovery.domain.entities import (
    JobSource,
    RawDiscoveredJob,
    SearchPreferences,
    SourceType,
)

ALL_SOURCE_TYPES: frozenset[SourceType] = frozenset(
    {
        "apify_linkedin",
        "apify_naukri",
        "greenhouse",
        "lever",
        "ashby",
        "career_page",
    }
)


class SourceFetchPermanentError(Exception):
    """Non-retryable source fetch failure (HTTP 4xx/DNS) triggering immediate NeedsAttention."""


class JobSourcePort(Protocol):
    """PORT-002 provider-agnostic job source search contract."""

    source_types: frozenset[SourceType]

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]: ...


class JobSourceRegistry:
    """Registry mapping `SourceType` values to configured `JobSourcePort` adapters."""

    def __init__(self) -> None:
        self._adapters: dict[SourceType, JobSourcePort] = {}

    def register(self, adapter: JobSourcePort) -> None:
        """Register a `JobSourcePort` adapter for all of its declared `source_types`."""
        for source_type in adapter.source_types:
            self._adapters[source_type] = adapter

    def resolve(self, source_type: SourceType) -> JobSourcePort:
        """Return the registered adapter for `source_type` or raise 422 UNSUPPORTED_SOURCE_TYPE."""
        adapter = self._adapters.get(source_type)
        if adapter is None:
            raise DomainError(
                "UNSUPPORTED_SOURCE_TYPE",
                f"No PORT-002 adapter registered for source_type '{source_type}'.",
                status_code=422,
            )
        return adapter

    def supported_types(self) -> frozenset[SourceType]:
        """Return all currently registered source types."""
        return frozenset(self._adapters.keys())


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return slug or "company"


class RecordedFixtureJobSource:
    """Deterministic fixture-backed `PORT-002` adapter supporting all 6 source types."""

    source_types: frozenset[SourceType] = ALL_SOURCE_TYPES

    def __init__(
        self,
        fixtures: Mapping[str, Sequence[RawDiscoveredJob]] | None = None,
    ) -> None:
        self._fixtures: dict[str, tuple[RawDiscoveredJob, ...]] = (
            {key: tuple(items) for key, items in fixtures.items()} if fixtures is not None else {}
        )

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        """Return deterministic recorded fixture jobs for `source`."""
        for lookup_key in (source.id, source.source_url, source.source_type, "*"):
            if lookup_key in self._fixtures:
                return [
                    RawDiscoveredJob(
                        title=job.title,
                        company=job.company,
                        location_india=job.location_india,
                        job_url=job.job_url,
                        source_id=job.source_id or source.id,
                        source_type=source.source_type,
                        salary_inr_min=job.salary_inr_min,
                        salary_inr_max=job.salary_inr_max,
                        description_text=job.description_text,
                    )
                    for job in self._fixtures[lookup_key]
                ]

        return self._default_jobs_for_source(source, preferences)

    def _default_jobs_for_source(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        company_slug = _slugify(source.company_name)
        base_url = source.source_url.rstrip("/")
        primary_title = (
            preferences.target_titles[0]
            if preferences.target_titles
            else "Senior Software Engineer"
        )
        primary_city = preferences.cities[0] if preferences.cities else "Bengaluru"
        is_ats = source.source_type in {"greenhouse", "lever", "ashby"}

        jobs = [
            RawDiscoveredJob(
                title=primary_title,
                company=source.company_name,
                location_india=primary_city,
                job_url=f"{base_url}/jobs/{company_slug}-sse-1?source={source.source_type}",
                source_id=source.id,
                source_type=source.source_type,
                salary_inr_min=3_500_000,
                salary_inr_max=5_000_000,
                description_text=(
                    f"{source.company_name} official ATS role: {primary_title} in {primary_city}. "
                    "Build scalable Python, FastAPI, and distributed backend systems."
                    if is_ats
                    else f"{primary_title} at {source.company_name} ({primary_city})."
                ),
            ),
            RawDiscoveredJob(
                title="Staff Backend Engineer",
                company=source.company_name,
                location_india="Remote (India)" if preferences.remote_india else primary_city,
                job_url=f"{base_url}/jobs/{company_slug}-staff-2?source={source.source_type}",
                source_id=source.id,
                source_type=source.source_type,
                salary_inr_min=4_800_000,
                salary_inr_max=6_500_000,
                description_text=(
                    f"Lead platform reliability at {source.company_name} across India payments."
                ),
            ),
        ]
        return jobs
