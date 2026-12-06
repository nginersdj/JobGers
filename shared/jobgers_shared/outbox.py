"""PORT-006 EventBus contract, OutboxEvent envelope, and HTTP/in-memory adapters."""

from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from typing import Any, Protocol

import httpx
from pydantic import BaseModel

from jobgers_shared.logging import get_logger

_logger = get_logger("jobgers_shared.outbox")


class OutboxEvent(BaseModel):
    """Transactional outbox event envelope (PORT-006, ADR-005)."""

    event_id: str
    event_type: str
    correlation_id: str
    occurred_at: datetime
    payload: dict[str, Any]
    attempt_count: int = 0


class EventBus(Protocol):
    """PORT-006 asynchronous event publication and dispatch contract."""

    async def publish(self, event: OutboxEvent) -> None: ...

    async def dispatch_pending(self) -> int: ...


class LocalHttpOutboxAdapter:
    """Delivers `OutboxEvent` payloads to local peer services over HTTP with backoff."""

    def __init__(
        self,
        routes: Mapping[str, Sequence[str]],
        session_secret: str,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 5.0,
        max_attempts_per_dispatch: int = 3,
        dead_letter_threshold: int = 10,
        sleep_fn: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._routes: dict[str, tuple[str, ...]] = {
            event_type: tuple(urls) for event_type, urls in routes.items()
        }
        self._session_secret = session_secret
        self._client = client
        self._timeout_seconds = timeout_seconds
        self._max_attempts_per_dispatch = max_attempts_per_dispatch
        self._dead_letter_threshold = dead_letter_threshold
        self._sleep_fn: Callable[[float], Awaitable[None]] = sleep_fn or asyncio.sleep
        self._pending: list[OutboxEvent] = []
        self.dead_letter: list[OutboxEvent] = []

    @property
    def pending(self) -> list[OutboxEvent]:
        """Return currently pending outbox events."""
        return list(self._pending)

    async def publish(self, event: OutboxEvent) -> None:
        """Enqueue an event for delivery if not already queued."""
        if any(existing.event_id == event.event_id for existing in self._pending):
            return
        self._pending.append(event)

    async def _deliver_to_target(
        self,
        client: httpx.AsyncClient,
        event: OutboxEvent,
        target_url: str,
    ) -> tuple[bool, bool]:
        """Attempt delivery to one target URL.

        Returns `(delivered, permanent_failure)`.
        """
        headers = {
            "Event-ID": event.event_id,
            "X-Correlation-ID": event.correlation_id,
            "X-Jobgers-Session": self._session_secret,
        }
        body = event.model_dump(mode="json")

        for attempt in range(self._max_attempts_per_dispatch):
            if event.attempt_count >= self._dead_letter_threshold:
                return False, True

            try:
                response = await client.post(target_url, json=body, headers=headers)
                if 200 <= response.status_code < 300:
                    return True, False

                event.attempt_count += 1
                is_retryable = response.status_code >= 500 or response.status_code == 429
                if not is_retryable:
                    _logger.error(
                        "outbox_non_retryable_status",
                        event_id=event.event_id,
                        event_type=event.event_type,
                        status_code=response.status_code,
                        correlation_id=event.correlation_id,
                    )
                    return False, True
            except httpx.TransportError as exc:
                event.attempt_count += 1
                _logger.warning(
                    "outbox_transport_error",
                    event_id=event.event_id,
                    event_type=event.event_type,
                    attempt_count=event.attempt_count,
                    error=type(exc).__name__,
                    correlation_id=event.correlation_id,
                )

            if event.attempt_count >= self._dead_letter_threshold:
                return False, True

            if attempt + 1 < self._max_attempts_per_dispatch:
                backoff = (0.05 * (2**attempt)) + random.uniform(0.0, 0.025)
                await self._sleep_fn(backoff)

        return False, False

    async def dispatch_pending(self) -> int:
        """Dispatch all queued events and return the number successfully delivered."""
        if not self._pending:
            return 0

        batch = list(self._pending)
        self._pending.clear()
        delivered_count = 0

        if self._client is not None:
            delivered_count = await self._dispatch_batch(self._client, batch)
        else:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as owned_client:
                delivered_count = await self._dispatch_batch(owned_client, batch)

        return delivered_count

    async def _dispatch_batch(
        self,
        client: httpx.AsyncClient,
        batch: list[OutboxEvent],
    ) -> int:
        delivered_count = 0
        for event in batch:
            targets = self._routes.get(event.event_type, ())
            if not targets:
                delivered_count += 1
                continue

            all_ok = True
            moved_to_dlq = False
            for url in targets:
                ok, permanent = await self._deliver_to_target(client, event, url)
                if not ok:
                    all_ok = False
                    if permanent or event.attempt_count >= self._dead_letter_threshold:
                        self.dead_letter.append(event)
                        moved_to_dlq = True
                        _logger.error(
                            "outbox_moved_to_dead_letter",
                            event_id=event.event_id,
                            event_type=event.event_type,
                            attempt_count=event.attempt_count,
                            correlation_id=event.correlation_id,
                        )
                    break

            if all_ok:
                delivered_count += 1
            elif not moved_to_dlq:
                self._pending.append(event)

        return delivered_count


class InMemoryEventBus:
    """In-memory `EventBus` test double with `event_id` deduplication."""

    def __init__(self) -> None:
        self._seen_ids: set[str] = set()
        self.published: list[OutboxEvent] = []
        self.dispatched: list[OutboxEvent] = []
        self.pending: list[OutboxEvent] = []

    async def publish(self, event: OutboxEvent) -> None:
        """Record an event if its `event_id` has not been seen before."""
        if event.event_id in self._seen_ids:
            return
        self._seen_ids.add(event.event_id)
        self.published.append(event)
        self.pending.append(event)

    async def dispatch_pending(self) -> int:
        """Mark all pending events as dispatched and return the dispatched count."""
        count = len(self.pending)
        if count:
            self.dispatched.extend(self.pending)
            self.pending.clear()
        return count
