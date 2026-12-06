"""Reusable PORT-006 (`EventBus`) contract test suite (`PORT-006`, `DEC-008`)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from jobgers_shared.outbox import (
    EventBus,
    InMemoryEventBus,
    LocalHttpOutboxAdapter,
    OutboxEvent,
)


async def _noop_sleep(_delay: float) -> None:
    return None


def _make_event(
    event_id: str = "01950000-0000-7000-8000-000000000001",
    event_type: str = "discovery.job_approved.v1",
    correlation_id: str = "corr-100",
    payload: dict[str, Any] | None = None,
) -> OutboxEvent:
    return OutboxEvent(
        event_id=event_id,
        event_type=event_type,
        correlation_id=correlation_id,
        occurred_at=datetime(2026, 1, 15, 10, 30, tzinfo=UTC),
        payload=payload or {"job_listing_id": "job-1", "company": "Razorpay", "title": "SDE-2"},
    )


@pytest.fixture(params=["in_memory", "local_http"])
async def event_bus_with_deliveries(
    request: pytest.FixtureRequest,
) -> AsyncIterator[tuple[EventBus, list[dict[str, Any]]]]:
    """Yield `(EventBus, recorded_deliveries)` for both real and fake implementations."""
    deliveries: list[dict[str, Any]] = []

    if request.param == "in_memory":
        yield InMemoryEventBus(), deliveries
        return

    def handler(http_request: httpx.Request) -> httpx.Response:
        deliveries.append(
            {
                "url": str(http_request.url),
                "headers": dict(http_request.headers),
                "json": http_request.content.decode("utf-8"),
            }
        )
        return httpx.Response(200, json={"accepted": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = LocalHttpOutboxAdapter(
            routes={
                "discovery.job_approved.v1": ["http://127.0.0.1:8003/internal/events"],
                "email.status_detected.v1": [
                    "http://127.0.0.1:8004/internal/events",
                    "http://127.0.0.1:8006/internal/events",
                ],
            },
            session_secret="test-session-secret",
            client=client,
            sleep_fn=_noop_sleep,
        )
        yield adapter, deliveries


async def test_PORT006_dispatch_empty_queue_returns_zero(
    event_bus_with_deliveries: tuple[EventBus, list[dict[str, Any]]],
) -> None:
    bus, _ = event_bus_with_deliveries
    assert await bus.dispatch_pending() == 0


async def test_PORT006_publish_and_dispatch_returns_count_and_drains_queue(
    event_bus_with_deliveries: tuple[EventBus, list[dict[str, Any]]],
) -> None:
    bus, deliveries = event_bus_with_deliveries
    evt = _make_event()
    await bus.publish(evt)
    assert await bus.dispatch_pending() == 1
    assert await bus.dispatch_pending() == 0
    if isinstance(bus, InMemoryEventBus):
        assert len(bus.dispatched) == 1
        assert bus.pending == []
    else:
        assert len(deliveries) == 1


async def test_PORT006_duplicate_event_id_is_deduplicated(
    event_bus_with_deliveries: tuple[EventBus, list[dict[str, Any]]],
) -> None:
    bus, deliveries = event_bus_with_deliveries
    evt1 = _make_event(event_id="dup-evt-1")
    evt2 = _make_event(event_id="dup-evt-1")
    await bus.publish(evt1)
    await bus.publish(evt2)
    assert await bus.dispatch_pending() == 1
    if isinstance(bus, InMemoryEventBus):
        assert len(bus.published) == 1
    else:
        assert len(deliveries) == 1


async def test_PORT006_multiple_distinct_events_dispatched(
    event_bus_with_deliveries: tuple[EventBus, list[dict[str, Any]]],
) -> None:
    bus, deliveries = event_bus_with_deliveries
    await bus.publish(_make_event(event_id="evt-a"))
    await bus.publish(_make_event(event_id="evt-b"))
    assert await bus.dispatch_pending() == 2
    if isinstance(bus, InMemoryEventBus):
        assert [e.event_id for e in bus.dispatched] == ["evt-a", "evt-b"]
    else:
        assert len(deliveries) == 2


async def test_DEC008_local_http_outbox_sends_required_headers_and_fanout() -> None:
    captured: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append((str(request.url), dict(request.headers)))
        return httpx.Response(200)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        adapter = LocalHttpOutboxAdapter(
            routes={
                "email.status_detected.v1": [
                    "http://127.0.0.1:8004/internal/events",
                    "http://127.0.0.1:8006/internal/events",
                ]
            },
            session_secret="sess-secret-xyz",
            client=client,
            sleep_fn=_noop_sleep,
        )
        await adapter.publish(
            _make_event(
                event_id="evt-fanout",
                event_type="email.status_detected.v1",
                correlation_id="corr-fanout",
            )
        )
        await adapter.publish(
            _make_event(
                event_id="evt-unrouted",
                event_type="workspace.unsubscribed.v1",
                correlation_id="corr-unrouted",
            )
        )
        assert await adapter.dispatch_pending() == 2

    assert [url for url, _ in captured] == [
        "http://127.0.0.1:8004/internal/events",
        "http://127.0.0.1:8006/internal/events",
    ]
    for _, headers in captured:
        assert headers["event-id"] == "evt-fanout"
        assert headers["x-correlation-id"] == "corr-fanout"
        assert headers["x-jobgers-session"] == "sess-secret-xyz"


async def test_DEC008_local_http_outbox_retries_transient_errors_and_dead_letters() -> None:
    calls: dict[str, int] = {"retry_ok": 0, "always_500": 0, "bad_400": 0, "transport": 0}
    sleep_delays: list[float] = []

    async def record_sleep(delay: float) -> None:
        sleep_delays.append(delay)

    def make_handler(mode: str) -> Callable[[httpx.Request], httpx.Response]:
        def handler(_request: httpx.Request) -> httpx.Response:
            calls[mode] += 1
            if mode == "retry_ok":
                return httpx.Response(200) if calls[mode] >= 2 else httpx.Response(503)
            if mode == "always_500":
                return httpx.Response(500)
            if mode == "bad_400":
                return httpx.Response(400)
            raise httpx.ConnectError("connection refused")

        return handler

    # 1. Transient 503 followed by 200 succeeds on attempt 2
    async with httpx.AsyncClient(transport=httpx.MockTransport(make_handler("retry_ok"))) as client:
        adapter = LocalHttpOutboxAdapter(
            routes={"evt.ok": ["http://127.0.0.1:8001/events"]},
            session_secret="s",
            client=client,
            max_attempts_per_dispatch=3,
            dead_letter_threshold=5,
            sleep_fn=record_sleep,
        )
        await adapter.publish(_make_event(event_id="e-ok", event_type="evt.ok"))
        assert await adapter.dispatch_pending() == 1
        assert calls["retry_ok"] == 2
        assert len(sleep_delays) == 1
        assert adapter.dead_letter == []

    # 2. TransportError re-queues until dead_letter_threshold is hit
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(make_handler("transport"))
    ) as client:
        adapter = LocalHttpOutboxAdapter(
            routes={"evt.net": ["http://127.0.0.1:8001/events"]},
            session_secret="s",
            client=client,
            max_attempts_per_dispatch=2,
            dead_letter_threshold=3,
            sleep_fn=record_sleep,
        )
        await adapter.publish(_make_event(event_id="e-net", event_type="evt.net"))
        assert await adapter.dispatch_pending() == 0
        assert len(adapter.pending) == 1
        assert adapter.dead_letter == []

        assert await adapter.dispatch_pending() == 0
        assert adapter.pending == []
        assert [e.event_id for e in adapter.dead_letter] == ["e-net"]

    # 3. Non-retryable 400 immediately dead-letters without further retries
    async with httpx.AsyncClient(transport=httpx.MockTransport(make_handler("bad_400"))) as client:
        adapter = LocalHttpOutboxAdapter(
            routes={"evt.bad": ["http://127.0.0.1:8001/events"]},
            session_secret="s",
            client=client,
            max_attempts_per_dispatch=3,
            dead_letter_threshold=10,
            sleep_fn=record_sleep,
        )
        await adapter.publish(_make_event(event_id="e-bad", event_type="evt.bad"))
        assert await adapter.dispatch_pending() == 0
        assert calls["bad_400"] == 1
        assert [e.event_id for e in adapter.dead_letter] == ["e-bad"]


async def test_DEC008_in_memory_event_bus_tracks_published_pending_and_dispatched() -> None:
    bus = InMemoryEventBus()
    e1 = _make_event(event_id="mem-1")
    e2 = _make_event(event_id="mem-2")
    await bus.publish(e1)
    await bus.publish(e2)
    assert [e.event_id for e in bus.published] == ["mem-1", "mem-2"]
    assert [e.event_id for e in bus.pending] == ["mem-1", "mem-2"]

    assert await bus.dispatch_pending() == 2
    assert bus.pending == []
    assert [e.event_id for e in bus.dispatched] == ["mem-1", "mem-2"]

    # Re-publishing already dispatched event_id remains deduplicated
    await bus.publish(e1)
    assert await bus.dispatch_pending() == 0
