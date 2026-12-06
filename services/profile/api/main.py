"""FastAPI composition root for SVC-001 profile-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

import httpx
from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, LocalFsStorage, Storage, SystemClock
from jobgers_shared.errors import register_error_handlers
from jobgers_shared.logging import configure_logging
from jobgers_shared.middleware import install_security_middleware
from jobgers_shared.outbox import EventBus, LocalHttpOutboxAdapter
from starlette.middleware.base import RequestResponseEndpoint

from services.profile.adapters.db.models import Base
from services.profile.adapters.db.repository import (
    SqlAlchemyProfileRepository,
    create_sqlite_engine,
)
from services.profile.adapters.file_parser import ResumeFileParser
from services.profile.adapters.http_clear_fanout import HttpDataClearFanout
from services.profile.api.routes import (
    PROFILE_REQUEST_COUNT,
    PROFILE_REQUEST_LATENCY,
    SERVICE_NAME,
    router,
)
from services.profile.application.config import ProfileSettings
from services.profile.application.use_cases import ProfileService
from services.profile.ports.peer_notifier import DataClearFanout


def create_app(
    settings: ProfileSettings | None = None,
    *,
    storage: Storage | None = None,
    clock: Clock | None = None,
    clear_fanout: DataClearFanout | None = None,
    event_bus: EventBus | None = None,
    peer_http_client: httpx.AsyncClient | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-001 profile-service with hexagonal adapters and shared security middleware."""
    cfg = settings or ProfileSettings()
    configure_logging(SERVICE_NAME, level=cfg.jobgers_log_level)

    engine = create_sqlite_engine(cfg.profile_db_path)
    repo = SqlAlchemyProfileRepository(engine)
    resolved_storage = storage or LocalFsStorage(
        Path(cfg.profile_blob_dir),
        max_bytes=cfg.max_upload_bytes,
    )
    resolved_clock = clock or SystemClock()
    resolved_fanout = clear_fanout or HttpDataClearFanout(
        targets=cfg.parsed_peer_targets(),
        session_secret=cfg.jobgers_session_secret,
        timeout_seconds=cfg.clear_fanout_timeout_seconds,
        client=peer_http_client,
    )
    resolved_event_bus = event_bus or LocalHttpOutboxAdapter(
        routes={},
        session_secret=cfg.jobgers_session_secret,
    )
    file_parser = ResumeFileParser(max_upload_bytes=cfg.max_upload_bytes)
    profile_service = ProfileService(
        repo=repo,
        storage=resolved_storage,
        clock=resolved_clock,
        clear_fanout=resolved_fanout,
        event_bus=resolved_event_bus,
        text_extractor=file_parser,
        max_upload_bytes=cfg.max_upload_bytes,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        if auto_create_tables:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Jobgers Profile Service (SVC-001)",
        version="1.0.0",
        description="Master profile, master resume parsing, and full workspace data-clear saga.",
        lifespan=lifespan,
    )
    app.state.profile_service = profile_service
    app.state.profile_settings = cfg
    app.state.profile_engine = engine
    app.state.max_upload_bytes = cfg.max_upload_bytes

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        PROFILE_REQUEST_COUNT.labels(
            method=request.method,
            route=route_path,
            status_code=str(response.status_code),
        ).inc()
        PROFILE_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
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
