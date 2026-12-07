"""Async HTTP client for SVC-004 tracker-service API-009 (`GET /v1/applications`)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast

import httpx
from jobgers_shared.errors import DomainError
from services.email_sync.domain.entities import TrackedApplicationCandidate

_ACTIVE_STATUSES: frozenset[str] = frozenset({"Applied", "UnderReview", "Interview"})


class HttpTrackerClient:
    """Fetches active tracked applications from SVC-004 (`API-009`)."""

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

    async def _fetch_page(
        self,
        *,
        headers: dict[str, str],
        cursor: str | None,
    ) -> Mapping[str, Any]:
        url = f"{self._base_url}/v1/applications"
        params: dict[str, str | int] = {"limit": 100}
        if cursor is not None:
            params["cursor"] = cursor

        try:
            if self._client is not None:
                response = await self._client.get(
                    url,
                    params=params,
                    headers=headers,
                    timeout=self._timeout_seconds,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
                    response = await owned.get(url, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise DomainError(
                "TRACKER_SERVICE_UNAVAILABLE",
                "Failed to fetch tracked applications from tracker-service.",
                status_code=503,
            ) from exc

        if response.status_code != 200:
            raise DomainError(
                "TRACKER_SERVICE_UNAVAILABLE",
                f"tracker-service returned HTTP {response.status_code}.",
                status_code=503,
            )

        payload = response.json()
        if not isinstance(payload, Mapping):
            raise DomainError(
                "TRACKER_SERVICE_UNAVAILABLE",
                "tracker-service returned malformed JSON.",
                status_code=503,
            )
        return cast(Mapping[str, Any], payload)

    async def list_active_applications(
        self,
        *,
        correlation_id: str | None = None,
    ) -> list[TrackedApplicationCandidate]:
        """Paginate `GET /v1/applications` and return active non-terminal candidates."""
        headers: dict[str, str] = {"X-Jobgers-Session": self._session_secret}
        if correlation_id:
            headers["X-Correlation-ID"] = correlation_id

        candidates: list[TrackedApplicationCandidate] = []
        cursor: str | None = None

        while True:
            page = await self._fetch_page(headers=headers, cursor=cursor)
            raw_items = page.get("items", [])
            if isinstance(raw_items, list):
                for item in cast(list[Any], raw_items):
                    if not isinstance(item, Mapping):
                        continue
                    record = cast(Mapping[str, Any], item)
                    status = str(record.get("status") or "").strip()
                    if status not in _ACTIVE_STATUSES:
                        continue
                    app_id = str(record.get("id") or "").strip()
                    company = str(record.get("company") or "").strip()
                    role_title = str(record.get("role_title") or "").strip()
                    if app_id and company and role_title:
                        candidates.append(
                            TrackedApplicationCandidate(
                                id=app_id,
                                company=company,
                                role_title=role_title,
                                status=status,
                            )
                        )
            raw_next = page.get("next_cursor")
            if not isinstance(raw_next, str) or not raw_next:
                break
            cursor = raw_next

        return candidates
