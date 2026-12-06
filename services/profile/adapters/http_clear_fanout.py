"""Synchronous 4s HTTP fan-out adapter for EVT-007 (workspace.data_clear_requested.v1)."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime

import httpx
from jobgers_shared.logging import get_logger

from services.profile.ports.peer_notifier import FanoutOutcome

_logger = get_logger("services.profile.http_clear_fanout")


class HttpDataClearFanout:
    """Delivers EVT-007 concurrently to peer /internal/events endpoints within timeout."""

    def __init__(
        self,
        targets: Sequence[tuple[str, str]],
        session_secret: str,
        timeout_seconds: float = 4.0,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._targets = list(targets)
        self._session_secret = session_secret
        self._timeout_seconds = timeout_seconds
        self._client = client

    async def broadcast_data_clear(
        self,
        event_id: str,
        correlation_id: str,
        requested_at: datetime,
    ) -> FanoutOutcome:
        """Broadcast EVT-007 to all configured peer services and summarize successes/failures."""
        if not self._targets:
            return FanoutOutcome(cleared_services=(), failed_services={})

        utc_ts = (
            requested_at.replace(tzinfo=UTC)
            if requested_at.tzinfo is None
            else requested_at.astimezone(UTC)
        )
        payload = {
            "event_id": event_id,
            "correlation_id": correlation_id,
            "requested_at": utc_ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        headers = {
            "Event-ID": event_id,
            "X-Correlation-ID": correlation_id,
            "X-Jobgers-Session": self._session_secret,
        }

        if self._client is not None:
            results = await self._send_all(self._client, payload, headers)
        else:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned_client:
                results = await self._send_all(owned_client, payload, headers)

        cleared: list[str] = []
        failed: dict[str, str] = {}
        for service_name, error_reason in results:
            if error_reason is None:
                cleared.append(service_name)
            else:
                failed[service_name] = error_reason

        return FanoutOutcome(cleared_services=tuple(cleared), failed_services=failed)

    async def _send_all(
        self,
        client: httpx.AsyncClient,
        payload: dict[str, str],
        headers: dict[str, str],
    ) -> list[tuple[str, str | None]]:
        tasks = [
            self._send_one(client, service_name, url, payload, headers)
            for service_name, url in self._targets
        ]
        return list(await asyncio.gather(*tasks))

    async def _send_one(
        self,
        client: httpx.AsyncClient,
        service_name: str,
        url: str,
        payload: dict[str, str],
        headers: dict[str, str],
    ) -> tuple[str, str | None]:
        try:
            response = await client.post(
                url,
                json=payload,
                headers=headers,
                timeout=self._timeout_seconds,
            )
            if 200 <= response.status_code < 300:
                return service_name, None
            reason = f"HTTP {response.status_code}"
        except httpx.TimeoutException:
            reason = f"timeout after {self._timeout_seconds}s"
        except httpx.HTTPError as exc:
            reason = type(exc).__name__

        _logger.warning(
            "evt_007_peer_clear_failed",
            peer=service_name,
            reason=reason,
            correlation_id=headers.get("X-Correlation-ID"),
        )
        return service_name, reason
