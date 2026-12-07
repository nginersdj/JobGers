"""Upstream service client port protocols for SVC-001 (Profile) and SVC-002 (Discovery)."""

from __future__ import annotations

from typing import Protocol

from services.pack.domain.entities import JobListingSnapshot, MasterProfileSnapshot


class ProfileClient(Protocol):
    """Port for fetching MasterProfile and ResumeBullets from SVC-001 (API-001)."""

    async def get_master_profile(
        self,
        correlation_id: str | None = None,
    ) -> MasterProfileSnapshot: ...


class DiscoveryClient(Protocol):
    """Port for fetching JobListing details from SVC-002 (API-006)."""

    async def get_job_listing(
        self,
        job_listing_id: str,
        correlation_id: str | None = None,
    ) -> JobListingSnapshot | None: ...
