"""FastAPI composition root for SVC-006 notification-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, SystemClock
from jobgers_shared.errors import register_error_handlers
from jobgers_shared.logging import configure_logging
from jobgers_shared.middleware import install_security_middleware
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import RequestResponseEndpoint

from services.notification.adapters.db.models import Base
from services.notification.adapters.db.repository import (
    SqlAlchemyNotificationRepository,
    create_sqlite_engine,
)
from services.notification.api.routes import (
    NOTIFICATION_REQUEST_COUNT,
    NOTIFICATION_REQUEST_LATENCY,
    SERVICE_NAME,
    router,
)
from services.notification.application.config import NotificationSettings
from services.notification.application.use_cases import NotificationService
from services.notification.ports.repository import NotificationRepository


def create_app(
    settings: NotificationSettings | None = None,
    *,
    clock: Clock | None = None,
    repository: NotificationRepository | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-006 notification-service with hexagonal adapters and shared security middleware."""
    cfg = settings or NotificationSettings()
    configure_logging(SERVICE_NAME, level=cfg.log_level)

    engine: AsyncEngine | None = None
    if repository is not None:
        resolved_repo: NotificationRepository = repository
    else:
        engine = create_sqlite_engine(cfg.notification_db_path)
        resolved_repo = SqlAlchemyNotificationRepository(engine)

    resolved_clock = clock or SystemClock()
    notification_service = NotificationService(
        repo=resolved_repo,
        clock=resolved_clock,
        retention_days=cfg.notification_retention_days,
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
        title="Jobgers Notification Service (SVC-006)",
        version="1.0.0",
        description="In-app notification center for COM-001..COM-005 alerts.",
        lifespan=lifespan,
    )
    app.state.notification_service = notification_service
    app.state.notification_settings = cfg
    app.state.notification_engine = engine

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        NOTIFICATION_REQUEST_COUNT.labels(
            method=request.method,
            route=route_path,
            status_code=str(response.status_code),
        ).inc()
        NOTIFICATION_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(
            elapsed
        )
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
