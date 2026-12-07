"""FastAPI composition root for SVC-004 tracker-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, SystemClock
from jobgers_shared.errors import register_error_handlers
from jobgers_shared.logging import configure_logging
from jobgers_shared.middleware import install_security_middleware
from jobgers_shared.outbox import EventBus, LocalHttpOutboxAdapter
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import RequestResponseEndpoint

from services.tracker.adapters.db.models import Base
from services.tracker.adapters.db.repository import (
    SqlAlchemyTrackerRepository,
    create_sqlite_engine,
)
from services.tracker.adapters.http_clients import HttpDiscoveryClient, HttpPackClient
from services.tracker.adapters.spreadsheet_exporter import OpenPyxlSpreadsheetExporter
from services.tracker.api.routes import (
    SERVICE_NAME,
    TRACKER_APPLICATIONS_CREATED_TOTAL,
    TRACKER_EXPORTS_TOTAL,
    TRACKER_REQUEST_COUNT,
    TRACKER_REQUEST_LATENCY,
    TRACKER_STATUS_CHANGES_TOTAL,
    router,
)
from services.tracker.application.config import TrackerSettings
from services.tracker.application.use_cases import TrackerService
from services.tracker.ports.external_clients import (
    DiscoveryClient,
    PackClient,
    SpreadsheetExporter,
)
from services.tracker.ports.repository import TrackerRepository


def _record_status_change_metric(status: str) -> None:
    TRACKER_STATUS_CHANGES_TOTAL.labels(status=status).inc()


def _record_export_metric(fmt: str) -> None:
    TRACKER_EXPORTS_TOTAL.labels(format=fmt).inc()


def create_app(
    settings: TrackerSettings | None = None,
    *,
    clock: Clock | None = None,
    repository: TrackerRepository | None = None,
    discovery_client: DiscoveryClient | None = None,
    pack_client: PackClient | None = None,
    exporter: SpreadsheetExporter | None = None,
    event_bus: EventBus | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-004 tracker-service with hexagonal adapters and shared security middleware."""
    cfg = settings or TrackerSettings()
    configure_logging(SERVICE_NAME, level=cfg.log_level)

    engine: AsyncEngine | None = None
    if repository is not None:
        resolved_repo: TrackerRepository = repository
    else:
        engine = create_sqlite_engine(cfg.tracker_db_path)
        resolved_repo = SqlAlchemyTrackerRepository(engine)

    resolved_clock = clock or SystemClock()
    resolved_discovery_client: DiscoveryClient = discovery_client or HttpDiscoveryClient(
        base_url=cfg.discovery_service_url,
        session_secret=cfg.jobgers_session_secret,
    )
    resolved_pack_client: PackClient = pack_client or HttpPackClient(
        base_url=cfg.pack_service_url,
        session_secret=cfg.jobgers_session_secret,
    )
    resolved_exporter: SpreadsheetExporter = exporter or OpenPyxlSpreadsheetExporter()
    resolved_event_bus: EventBus = event_bus or LocalHttpOutboxAdapter(
        routes=cfg.outbox_routes(),
        session_secret=cfg.jobgers_session_secret,
    )

    tracker_service = TrackerService(
        repo=resolved_repo,
        clock=resolved_clock,
        discovery_client=resolved_discovery_client,
        pack_client=resolved_pack_client,
        exporter=resolved_exporter,
        event_bus=resolved_event_bus,
        silent_days=cfg.tracker_silent_days,
        on_application_created=TRACKER_APPLICATIONS_CREATED_TOTAL.inc,
        on_status_changed=_record_status_change_metric,
        on_export_completed=_record_export_metric,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        if engine is not None and auto_create_tables:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        try:
            yield
        finally:
            if engine is not None:
                await engine.dispose()

    app = FastAPI(
        title="Jobgers Tracker Service (SVC-004)",
        version="1.0.0",
        description=(
            "Independent per-role application tracker, SM-004 status timeline, "
            "XLSX/CSV export, and funnel insights."
        ),
        lifespan=lifespan,
    )
    app.state.tracker_service = tracker_service
    app.state.tracker_settings = cfg
    app.state.tracker_engine = engine

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        TRACKER_REQUEST_COUNT.labels(
            method=request.method,
            route=route_path,
            status_code=str(response.status_code),
        ).inc()
        TRACKER_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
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
