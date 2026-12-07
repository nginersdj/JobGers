"""Async HTTP clients for SVC-002 (Discovery API-006) and SVC-003 (Pack API-008)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import httpx
from jobgers_shared.errors import DomainError

from services.tracker.domain.entities import PackMetadataSnapshot


class HttpDiscoveryClient:
    """Async HTTP client calling `PATCH /v1/jobs/{id}/status` on SVC-002 (`API-006`)."""

    def __init__(
        self,
        *,
        base_url: str,
        session_secret: str,
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._session_secret = session_secret
        self._timeout_seconds = timeout_seconds
        self._client = client

    async def mark_job_applied(
        self,
        job_listing_id: str,
        correlation_id: str | None = None,
    ) -> None:
        """Mark `job_listing_id` as `Applied` in discovery-service."""
        headers: dict[str, str] = {"X-Jobgers-Session": self._session_secret}
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id
        url = f"{self._base_url}/v1/jobs/{job_listing_id}/status"
        body = {"status": "Applied"}

        try:
            if self._client is not None:
                response = await self._client.patch(
                    url,
                    json=body,
                    headers=headers,
                    timeout=self._timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                    response = await owned.patch(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise DomainError(
                "DISCOVERY_SERVICE_UNAVAILABLE",
                "Failed to sync job status to discovery-service.",
                status_code=503,
            ) from exc

        if response.status_code in (200, 201):
            return
        if response.status_code == 404:
            raise DomainError(
                "JOB_NOT_FOUND",
                f"Job listing '{job_listing_id}' was not found in discovery-service.",
                status_code=404,
            )
        if response.status_code == 409:
            raise DomainError(
                "INVALID_LISTING_TRANSITION",
                f"discovery-service rejected Applied transition for '{job_listing_id}'.",
                status_code=409,
            )
        raise DomainError(
            "DISCOVERY_SERVICE_UNAVAILABLE",
            f"discovery-service returned HTTP {response.status_code}.",
            status_code=503,
        )


class HttpPackClient:
    """Async HTTP client fetching ApplicationPack metadata from SVC-003 (`API-008`)."""

    def __init__(
        self,
        *,
        base_url: str,
        session_secret: str,
        timeout_seconds: float = 10.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._session_secret = session_secret
        self._timeout_seconds = timeout_seconds
        self._client = client

    async def get_pack_metadata(
        self,
        pack_id: str,
        correlation_id: str | None = None,
    ) -> PackMetadataSnapshot | None:
        """Fetch `GET /v1/packs/{pack_id}` and return a `PackMetadataSnapshot` (or None on 404)."""
        headers: dict[str, str] = {"X-Jobgers-Session": self._session_secret}
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id
        url = f"{self._base_url}/v1/packs/{pack_id}"

        try:
            if self._client is not None:
                response = await self._client.get(
                    url,
                    headers=headers,
                    timeout=self._timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                    response = await owned.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise DomainError(
                "PACK_SERVICE_UNAVAILABLE",
                "Failed to fetch pack metadata from pack-service.",
                status_code=503,
            ) from exc

        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise DomainError(
                "PACK_SERVICE_UNAVAILABLE",
                f"pack-service returned HTTP {response.status_code}.",
                status_code=503,
            )

        payload = response.json()
        if not isinstance(payload, Mapping):
            raise DomainError(
                "PACK_SERVICE_UNAVAILABLE",
                "pack-service returned malformed JSON.",
                status_code=503,
            )
        data = cast(Mapping[str, Any], payload)
        return PackMetadataSnapshot(
            pack_id=str(data.get("id") or pack_id),
            version_num=int(data.get("version_num") or 1),
            llm_provider_used=str(data.get("llm_provider_used") or ""),
            status=str(data.get("status") or ""),
        )
