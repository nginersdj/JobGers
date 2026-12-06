"""PORT-002 real job source adapters and registry factory (INT-002..INT-004)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from jobgers_shared.core_ports import SecretStore

from services.discovery.adapters.sources._common import SourceAdapterError
from services.discovery.adapters.sources.apify_adapter import (
    ApifyLinkedInAdapter,
    ApifyNaukriAdapter,
)
from services.discovery.adapters.sources.ats_adapters import (
    AshbyApiAdapter,
    GreenhouseApiAdapter,
    LeverApiAdapter,
)
from services.discovery.adapters.sources.career_page_adapter import CareerPageHtmlAdapter
from services.discovery.ports.job_source import JobSourceRegistry

__all__ = [
    "ApifyLinkedInAdapter",
    "ApifyNaukriAdapter",
    "AshbyApiAdapter",
    "CareerPageHtmlAdapter",
    "GreenhouseApiAdapter",
    "LeverApiAdapter",
    "SourceAdapterError",
    "build_job_source_registry",
]


def build_job_source_registry(
    *,
    secret_store: SecretStore | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    client: httpx.AsyncClient | None = None,
    apify_client_factory: Callable[[str], Any] | None = None,
    on_credit_warning: Callable[[float], None] | None = None,
    timeout_seconds: float = 30.0,
    max_retries: int = 3,
    sleep_fn: Callable[[float], Awaitable[None]] | None = None,
) -> JobSourceRegistry:
    """Create and populate a `JobSourceRegistry` with all 6 `PORT-002` source adapters."""
    registry = JobSourceRegistry()
    registry.register(
        ApifyLinkedInAdapter(
            secret_store=secret_store,
            client_factory=apify_client_factory,
            on_credit_warning=on_credit_warning,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
    )
    registry.register(
        ApifyNaukriAdapter(
            secret_store=secret_store,
            client_factory=apify_client_factory,
            on_credit_warning=on_credit_warning,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
    )
    registry.register(
        GreenhouseApiAdapter(
            transport=transport,
            client=client,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
    )
    registry.register(
        LeverApiAdapter(
            transport=transport,
            client=client,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
    )
    registry.register(
        AshbyApiAdapter(
            transport=transport,
            client=client,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
    )
    registry.register(
        CareerPageHtmlAdapter(
            transport=transport,
            client=client,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
            sleep_fn=sleep_fn,
        )
    )
    return registry
