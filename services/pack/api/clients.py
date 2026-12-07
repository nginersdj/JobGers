"""HTTP clients implementing ProfileClient (SVC-001) and DiscoveryClient (SVC-002)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import httpx
from jobgers_shared.errors import DomainError

from services.pack.domain.entities import (
    JobListingSnapshot,
    MasterBullet,
    MasterProfileSnapshot,
)


def _clean_str_tuple(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list):
        return ()
    return tuple(str(item).strip() for item in cast(list[Any], raw) if str(item).strip())


def _parse_profile_response(data: Mapping[str, Any]) -> MasterProfileSnapshot:
    raw_profile = data.get("profile", data)
    profile_map: Mapping[str, Any] = (
        cast(Mapping[str, Any], raw_profile) if isinstance(raw_profile, Mapping) else {}
    )
    raw_bullets = data.get("bullets", [])

    bullets: list[MasterBullet] = []
    if isinstance(raw_bullets, list):
        for item in cast(list[Any], raw_bullets):
            if not isinstance(item, Mapping):
                continue
            b = cast(Mapping[str, Any], item)
            bullets.append(
                MasterBullet(
                    id=str(b.get("id") or ""),
                    profile_id=str(b.get("profile_id") or profile_map.get("id") or ""),
                    section_type=str(b.get("section_type") or "experience"),
                    org_or_title=str(b.get("org_or_title") or ""),
                    date_range=(str(b["date_range"]) if b.get("date_range") is not None else None),
                    content_text=str(b.get("content_text") or ""),
                    skills_tags=_clean_str_tuple(b.get("skills_tags", [])),
                    sort_order=int(b.get("sort_order") or 0),
                )
            )

    return MasterProfileSnapshot(
        id=str(profile_map.get("id") or ""),
        full_name=str(profile_map.get("full_name") or ""),
        email=str(profile_map.get("email") or ""),
        phone=(str(profile_map["phone"]) if profile_map.get("phone") is not None else None),
        target_titles=_clean_str_tuple(profile_map.get("target_titles", [])),
        experience_level=str(profile_map.get("experience_level") or "Senior"),
        bullets=tuple(bullets),
    )


def _parse_job_listing(item: Mapping[str, Any]) -> JobListingSnapshot:
    return JobListingSnapshot(
        id=str(item.get("id") or ""),
        title=str(item.get("title") or ""),
        company=str(item.get("company") or ""),
        location_india=str(item.get("location_india") or ""),
        job_url=str(item.get("job_url") or ""),
        description_text=(
            str(item["description_text"]) if item.get("description_text") is not None else None
        ),
        status=str(item.get("status") or "Approved"),
    )


class HttpProfileClient:
    """Async HTTP client fetching MasterProfile and ResumeBullets from SVC-001 (`API-001`)."""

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

    async def get_master_profile(
        self,
        correlation_id: str | None = None,
    ) -> MasterProfileSnapshot:
        """Call `GET /v1/profile` on SVC-001 and return a `MasterProfileSnapshot`."""
        headers: dict[str, str] = {"X-Jobgers-Session": self._session_secret}
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id
        url = f"{self._base_url}/v1/profile"

        try:
            if self._client is not None:
                response = await self._client.get(
                    url, headers=headers, timeout=self._timeout_seconds
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                    response = await owned.get(url, headers=headers)
        except httpx.HTTPError as exc:
            raise DomainError(
                "PROFILE_SERVICE_UNAVAILABLE",
                "Failed to fetch MasterProfile from profile-service.",
                status_code=503,
            ) from exc

        if response.status_code != 200:
            raise DomainError(
                "PROFILE_SERVICE_UNAVAILABLE",
                f"profile-service returned HTTP {response.status_code}.",
                status_code=503,
            )

        payload = response.json()
        if not isinstance(payload, Mapping):
            raise DomainError(
                "PROFILE_SERVICE_UNAVAILABLE",
                "profile-service returned malformed JSON.",
                status_code=503,
            )
        return _parse_profile_response(cast(Mapping[str, Any], payload))


class HttpDiscoveryClient:
    """Async HTTP client fetching JobListing details from SVC-002 (`API-006`)."""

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

    async def _fetch_jobs_page(
        self,
        active_client: httpx.AsyncClient,
        headers: Mapping[str, str],
        cursor: str | None,
    ) -> tuple[list[Mapping[str, Any]], str | None]:
        params: dict[str, Any] = {"limit": 100}
        if cursor is not None:
            params["cursor"] = cursor
        url = f"{self._base_url}/v1/jobs"
        response = await active_client.get(
            url,
            headers=dict(headers),
            params=params,
            timeout=self._timeout_seconds,
        )
        if response.status_code != 200:
            raise DomainError(
                "DISCOVERY_SERVICE_UNAVAILABLE",
                f"discovery-service returned HTTP {response.status_code}.",
                status_code=503,
            )
        payload = response.json()
        if not isinstance(payload, Mapping):
            return [], None
        payload_map = cast(Mapping[str, Any], payload)
        raw_items = payload_map.get("items", [])
        items = (
            [
                cast(Mapping[str, Any], i)
                for i in cast(list[Any], raw_items)
                if isinstance(i, Mapping)
            ]
            if isinstance(raw_items, list)
            else []
        )
        next_cursor = payload_map.get("next_cursor")
        return items, (str(next_cursor) if isinstance(next_cursor, str) and next_cursor else None)

    async def get_job_listing(
        self,
        job_listing_id: str,
        correlation_id: str | None = None,
    ) -> JobListingSnapshot | None:
        """Scan paginated `GET /v1/jobs` on SVC-002 for `job_listing_id`."""
        headers: dict[str, str] = {"X-Jobgers-Session": self._session_secret}
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id

        async def _search(active_client: httpx.AsyncClient) -> JobListingSnapshot | None:
            cursor: str | None = None
            for _ in range(50):
                items, next_cursor = await self._fetch_jobs_page(active_client, headers, cursor)
                for item in items:
                    if str(item.get("id") or "") == job_listing_id:
                        return _parse_job_listing(item)
                if next_cursor is None:
                    break
                cursor = next_cursor
            return None

        try:
            if self._client is not None:
                return await _search(self._client)
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                return await _search(owned)
        except httpx.HTTPError as exc:
            raise DomainError(
                "DISCOVERY_SERVICE_UNAVAILABLE",
                "Failed to fetch job listing from discovery-service.",
                status_code=503,
            ) from exc
