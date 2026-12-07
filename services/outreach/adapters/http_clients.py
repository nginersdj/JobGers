"""Async HTTP clients for SVC-001 (Profile API-001) and SVC-004 (Tracker API-009)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, cast

import httpx
from jobgers_shared.errors import DomainError

from services.outreach.domain.entities import (
    HiringManagerContact,
    MasterBulletSnapshot,
    TrackedApplicationSnapshot,
)

_MAX_TRACKER_NOTES_LEN = 5000
_MAX_TRACKER_PAGES = 50


def _append_outreach_note(
    existing_notes: str | None, sent_at: datetime, contacts: Sequence[HiringManagerContact]
) -> str:
    utc_dt = sent_at.replace(tzinfo=UTC) if sent_at.tzinfo is None else sent_at.astimezone(UTC)
    summary = ", ".join(c.name for c in contacts if c.name) or "Hiring Team"
    entry = f"[Outreach Sent {utc_dt.strftime('%Y-%m-%dT%H:%M:%SZ')}] Contacted: {summary}"
    entry = entry[:_MAX_TRACKER_NOTES_LEN]
    base = (existing_notes or "").strip()
    if not base:
        return entry
    combined = f"{base}\n{entry}"
    if len(combined) <= _MAX_TRACKER_NOTES_LEN:
        return combined
    budget = _MAX_TRACKER_NOTES_LEN - len(entry) - 1
    return entry if budget <= 0 else f"{base[:budget].rstrip()}\n{entry}"


async def _request(
    client: httpx.AsyncClient | None,
    method: str,
    url: str,
    *,
    headers: Mapping[str, str],
    timeout_seconds: float,
    error_code: str,
    error_detail: str,
    params: Mapping[str, Any] | None = None,
    json_body: Mapping[str, Any] | None = None,
) -> httpx.Response:
    kw: dict[str, Any] = {"headers": dict(headers)}
    if params is not None:
        kw["params"] = dict(params)
    if json_body is not None:
        kw["json"] = dict(json_body)
    try:
        if client is not None:
            return await client.request(method, url, timeout=timeout_seconds, **kw)
        async with httpx.AsyncClient(timeout=timeout_seconds) as owned:
            return await owned.request(method, url, **kw)
    except httpx.HTTPError as exc:
        raise DomainError(error_code, error_detail, status_code=503) from exc


def _decode_json_mapping(
    response: httpx.Response, error_code: str, service_label: str
) -> Mapping[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise DomainError(error_code, f"{service_label} returned invalid JSON.", 503) from exc
    if not isinstance(payload, Mapping):
        raise DomainError(error_code, f"{service_label} returned malformed JSON.", 503)
    return cast(Mapping[str, Any], payload)


class _BaseServiceClient:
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

    def _headers(self, cid: str | None) -> dict[str, str]:
        hdr = {"X-Jobgers-Session": self._session_secret}
        if cid:
            hdr["X-Correlation-ID"] = cid
        return hdr


class HttpProfileClient(_BaseServiceClient):
    """Async HTTP client fetching master resume bullets from SVC-001 (`API-001`)."""

    async def get_master_bullets(
        self, correlation_id: str | None = None
    ) -> list[MasterBulletSnapshot]:
        """Call `GET /v1/profile` on SVC-001 and return `MasterBulletSnapshot` records."""
        resp = await _request(
            self._client,
            "GET",
            f"{self._base_url}/v1/profile",
            headers=self._headers(correlation_id),
            timeout_seconds=self._timeout_seconds,
            error_code="PROFILE_SERVICE_UNAVAILABLE",
            error_detail="Failed to fetch master bullets from profile-service.",
        )
        if resp.status_code != 200:
            raise DomainError(
                "PROFILE_SERVICE_UNAVAILABLE", f"profile-service HTTP {resp.status_code}.", 503
            )
        payload = _decode_json_mapping(resp, "PROFILE_SERVICE_UNAVAILABLE", "profile-service")
        raw_bullets = payload.get("bullets", [])
        if not isinstance(raw_bullets, list):
            return []
        bullets: list[MasterBulletSnapshot] = []
        for item in cast(list[Any], raw_bullets):
            if not isinstance(item, Mapping):
                continue
            b = cast(Mapping[str, Any], item)
            bid, content = str(b.get("id") or "").strip(), str(b.get("content_text") or "").strip()
            if bid and content:
                raw_tags = b.get("skills_tags", [])
                tags = (
                    tuple(str(t).strip() for t in cast(list[Any], raw_tags) if str(t).strip())
                    if isinstance(raw_tags, list)
                    else ()
                )
                bullets.append(
                    MasterBulletSnapshot(
                        id=bid,
                        org_or_title=str(b.get("org_or_title") or ""),
                        content_text=content,
                        skills_tags=tags,
                    )
                )
        return bullets


class HttpTrackerClient(_BaseServiceClient):
    """Async HTTP client reading and updating tracked applications on SVC-004 (`API-009`)."""

    async def _fetch_page(
        self, active: httpx.AsyncClient, headers: Mapping[str, str], cursor: str | None
    ) -> tuple[list[Mapping[str, Any]], str | None]:
        params: dict[str, Any] = {"limit": 100}
        if cursor is not None:
            params["cursor"] = cursor
        resp = await _request(
            active,
            "GET",
            f"{self._base_url}/v1/applications",
            headers=headers,
            timeout_seconds=self._timeout_seconds,
            error_code="TRACKER_SERVICE_UNAVAILABLE",
            error_detail="Failed to fetch tracked application from tracker-service.",
            params=params,
        )
        if resp.status_code != 200:
            raise DomainError(
                "TRACKER_SERVICE_UNAVAILABLE", f"tracker-service HTTP {resp.status_code}.", 503
            )
        payload = _decode_json_mapping(resp, "TRACKER_SERVICE_UNAVAILABLE", "tracker-service")
        raw_items = payload.get("items", [])
        items = (
            [
                cast(Mapping[str, Any], i)
                for i in cast(list[Any], raw_items)
                if isinstance(i, Mapping)
            ]
            if isinstance(raw_items, list)
            else []
        )
        nc = payload.get("next_cursor")
        return items, (str(nc) if isinstance(nc, str) and nc else None)

    async def get_application(
        self, tracked_application_id: str, correlation_id: str | None = None
    ) -> TrackedApplicationSnapshot | None:
        """Scan paginated `GET /v1/applications` on SVC-004 following `next_cursor`."""
        headers = self._headers(correlation_id)

        async def _search(active: httpx.AsyncClient) -> TrackedApplicationSnapshot | None:
            cursor: str | None = None
            for _ in range(_MAX_TRACKER_PAGES):
                items, next_cursor = await self._fetch_page(active, headers, cursor)
                for item in items:
                    if str(item.get("id") or "") == tracked_application_id:
                        notes = item.get("notes")
                        return TrackedApplicationSnapshot(
                            id=str(item["id"]),
                            company=str(item.get("company") or ""),
                            role_title=str(item.get("role_title") or ""),
                            notes=str(notes) if notes is not None else None,
                        )
                if next_cursor is None:
                    break
                cursor = next_cursor
            return None

        if self._client is not None:
            return await _search(self._client)
        async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned:
            return await _search(owned)

    async def log_manual_outreach_sent(
        self,
        tracked_application_id: str,
        sent_at: datetime,
        contacts: Sequence[HiringManagerContact],
        existing_notes: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        """Append manual outreach timestamp to `TrackedApplication.notes` via `PATCH`."""
        resp = await _request(
            self._client,
            "PATCH",
            f"{self._base_url}/v1/applications/{tracked_application_id}",
            headers=self._headers(correlation_id),
            timeout_seconds=self._timeout_seconds,
            error_code="TRACKER_SERVICE_UNAVAILABLE",
            error_detail="Failed to log manual outreach on tracker-service.",
            json_body={"notes": _append_outreach_note(existing_notes, sent_at, contacts)},
        )
        if resp.status_code in (200, 201):
            return
        if resp.status_code == 404:
            raise DomainError(
                "APPLICATION_NOT_FOUND",
                f"Tracked application '{tracked_application_id}' was not found.",
                404,
            )
        raise DomainError(
            "TRACKER_SERVICE_UNAVAILABLE", f"tracker-service HTTP {resp.status_code}.", 503
        )
