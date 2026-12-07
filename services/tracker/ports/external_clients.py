"""External service client and spreadsheet exporter port protocols for SVC-004."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from services.tracker.domain.entities import PackMetadataSnapshot, TrackedApplication


class DiscoveryClient(Protocol):
    """Port for syncing job status (`Applied`) to SVC-002 via API-006."""

    async def mark_job_applied(
        self,
        job_listing_id: str,
        correlation_id: str | None = None,
    ) -> None: ...


class PackClient(Protocol):
    """Port for snapshotting ApplicationPack metadata from SVC-003 via API-008."""

    async def get_pack_metadata(
        self,
        pack_id: str,
        correlation_id: str | None = None,
    ) -> PackMetadataSnapshot | None: ...


class SpreadsheetExporter(Protocol):
    """Port for serializing TrackedApplications into `.xlsx` or `.csv` binary payloads."""

    def export(
        self,
        applications: Sequence[TrackedApplication],
        fmt: str,
    ) -> bytes: ...
