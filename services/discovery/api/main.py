"""FastAPI composition root for SVC-002 discovery-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from time import monotonic

from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, SystemClock
from jobgers_shared.errors import register_error_handlers
from jobgers_shared.logging import configure_logging, get_logger
from jobgers_shared.middleware import install_security_middleware
from jobgers_shared.outbox import EventBus, LocalHttpOutboxAdapter
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import RequestResponseEndpoint

from services.discovery.adapters.db.models import Base
from services.discovery.adapters.db.repository import (
    SqlAlchemyDiscoveryRepository,
    create_sqlite_engine,
)
from services.discovery.adapters.sources import build_job_source_registry
from services.discovery.api.routes import (
    DISCOVERY_REQUEST_COUNT,
    DISCOVERY_REQUEST_LATENCY,
    DISCOVERY_UNIQUE_JOBS_TOTAL,
    SERVICE_NAME,
    router,
)
from services.discovery.application.config import DiscoverySettings
from services.discovery.application.use_cases import DiscoveryService
from services.discovery.ports.job_source import JobSourceRegistry, RecordedFixtureJobSource
from services.discovery.ports.profile_client import HttpProfileClient, ProfileClient
from services.discovery.ports.repository import DiscoveryRepository

_logger = get_logger("services.discovery.main")
_DAILY_ARCHIVE_INTERVAL_SECONDS = 86_400


async def _daily_archive_loop(service: DiscoveryService) -> None:
    """Run local BR-005 14-day auto-archive check once per day (zero job fetching)."""
    while True:
        await asyncio.sleep(_DAILY_ARCHIVE_INTERVAL_SECONDS)
        try:
            await service.archive_stale_jobs()
        except Exception as exc:
            _logger.warning("daily_archive_check_failed", error=type(exc).__name__)


def create_app(
    settings: DiscoverySettings | None = None,
    *,
    clock: Clock | None = None,
    repository: DiscoveryRepository | None = None,
    profile_client: ProfileClient | None = None,
    source_registry: JobSourceRegistry | None = None,
    event_bus: EventBus | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-002 discovery-service with hexagonal adapters and shared security middleware."""
    cfg = settings or DiscoverySettings()
    configure_logging(SERVICE_NAME, level=cfg.log_level)

    engine: AsyncEngine | None = None
    if repository is not None:
        resolved_repo: DiscoveryRepository = repository
    else:
        engine = create_sqlite_engine(cfg.discovery_db_path)
        resolved_repo = SqlAlchemyDiscoveryRepository(engine)

    resolved_clock = clock or SystemClock()
    resolved_profile_client: ProfileClient = profile_client or HttpProfileClient(
        base_url=cfg.profile_service_url,
        session_secret=cfg.jobgers_session_secret,
    )
    if source_registry is not None:
        resolved_registry = source_registry
    elif cfg.discovery_source_mode == "live":
        resolved_registry = build_job_source_registry(
            timeout_seconds=cfg.discovery_source_timeout_seconds,
            max_retries=cfg.discovery_source_max_retries,
        )
    else:
        resolved_registry = JobSourceRegistry()
        resolved_registry.register(RecordedFixtureJobSource())

    resolved_event_bus: EventBus = event_bus or LocalHttpOutboxAdapter(
        routes=cfg.outbox_routes(),
        session_secret=cfg.jobgers_session_secret,
    )

    discovery_service = DiscoveryService(
        repo=resolved_repo,
        clock=resolved_clock,
        profile_client=resolved_profile_client,
        source_registry=resolved_registry,
        event_bus=resolved_event_bus,
        daily_target_max=cfg.discovery_daily_target_max,
        dedup_days=cfg.discovery_dedup_days,
        archive_days=cfg.discovery_archive_days,
        fetch_concurrency=cfg.discovery_fetch_concurrency,
        source_timeout_seconds=cfg.discovery_source_timeout_seconds,
        source_max_retries=cfg.discovery_source_max_retries,
        on_new_jobs_recorded=DISCOVERY_UNIQUE_JOBS_TOTAL.inc,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        if engine is not None and auto_create_tables:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

        await discovery_service.archive_stale_jobs()
        archive_task = asyncio.create_task(_daily_archive_loop(discovery_service))
        try:
            yield
        finally:
            archive_task.cancel()
            with suppress(asyncio.CancelledError):
                await archive_task
            if engine is not None:
                await engine.dispose()

    app = FastAPI(
        title="Jobgers Discovery Service (SVC-002)",
        version="1.0.0",
        description=(
            "Watched job sources, strictly manual discovery, 60-day dedup, and Daily Feed triage."
        ),
        lifespan=lifespan,
    )
    app.state.discovery_service = discovery_service
    app.state.discovery_settings = cfg
    app.state.discovery_engine = engine
    app.state.source_registry = resolved_registry

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        DISCOVERY_REQUEST_COUNT.labels(
            method=request.method,
            route=route_path,
            status_code=str(response.status_code),
        ).inc()
        DISCOVERY_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
        return response

    install_security_middleware(
        app,
        session_secret=cfg.jobgers_session_secret,
        allowed_origins=cfg.parsed_cors_origins(),
    )
    register_error_handlers(app)
    app.include_router(router)
    return app


app = create_app()
