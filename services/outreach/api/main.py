"""FastAPI composition root for SVC-007 outreach-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, DotEnvSecretStore, SecretStore, SystemClock
from jobgers_shared.errors import DomainError, register_error_handlers
from jobgers_shared.logging import configure_logging
from jobgers_shared.middleware import install_security_middleware
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import RequestResponseEndpoint

from services.outreach.adapters.contacts import FakeContactFinder, PublicSearchContactAdapter
from services.outreach.adapters.db.models import Base
from services.outreach.adapters.db.repository import (
    SqlAlchemyOutreachRepository,
    create_sqlite_engine,
)
from services.outreach.adapters.http_clients import HttpProfileClient, HttpTrackerClient
from services.outreach.adapters.llm_provider import build_llm_provider
from services.outreach.api.routes import (
    OUTREACH_DISCOVER_TOTAL,
    OUTREACH_REQUEST_COUNT,
    OUTREACH_REQUEST_LATENCY,
    SERVICE_NAME,
    router,
)
from services.outreach.application.config import OutreachSettings
from services.outreach.application.use_cases import OutreachService
from services.outreach.ports.clients import LLMProvider, ProfileClient, TrackerClient
from services.outreach.ports.contact_finder import ContactFinder
from services.outreach.ports.repository import OutreachRepository


def _record_discover_metric(contact_found: bool) -> None:
    OUTREACH_DISCOVER_TOTAL.labels(contact_found=str(contact_found).lower()).inc()


def _build_contact_finder(cfg: OutreachSettings, secret_store: SecretStore) -> ContactFinder:
    provider = cfg.outreach_contact_provider.strip().lower()
    if provider == "fake":
        return FakeContactFinder()
    if provider in {"public_search", "public", "live"}:
        return PublicSearchContactAdapter(
            search_url=cfg.outreach_contact_search_url,
            secret_store=secret_store,
            timeout_seconds=cfg.outreach_contact_timeout_seconds,
        )
    raise DomainError(
        "CONTACT_PROVIDER_CONFIG_ERROR",
        f"Unsupported OUTREACH_CONTACT_PROVIDER '{cfg.outreach_contact_provider}'.",
        status_code=500,
    )


def create_app(
    settings: OutreachSettings | None = None,
    *,
    clock: Clock | None = None,
    repository: OutreachRepository | None = None,
    contact_finder: ContactFinder | None = None,
    llm_provider: LLMProvider | None = None,
    profile_client: ProfileClient | None = None,
    tracker_client: TrackerClient | None = None,
    secret_store: SecretStore | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-007 outreach-service with hexagonal adapters and shared security middleware."""
    cfg = settings or OutreachSettings()
    configure_logging(SERVICE_NAME, level=cfg.log_level)

    engine: AsyncEngine | None = None
    if repository is not None:
        resolved_repo: OutreachRepository = repository
    else:
        engine = create_sqlite_engine(cfg.outreach_db_path)
        resolved_repo = SqlAlchemyOutreachRepository(engine)

    resolved_secrets: SecretStore = secret_store or DotEnvSecretStore(Path(".env"))
    outreach_service = OutreachService(
        repo=resolved_repo,
        clock=clock or SystemClock(),
        contact_finder=contact_finder or _build_contact_finder(cfg, resolved_secrets),
        llm_provider=llm_provider or build_llm_provider(cfg, secret_store=resolved_secrets),
        profile_client=profile_client
        or HttpProfileClient(
            base_url=cfg.profile_service_url, session_secret=cfg.jobgers_session_secret
        ),
        tracker_client=tracker_client
        or HttpTrackerClient(
            base_url=cfg.tracker_service_url, session_secret=cfg.jobgers_session_secret
        ),
        feature_enabled=cfg.feature_outreach_enabled,
        prompts_dir=cfg.prompts_dir,
        on_discover_completed=_record_discover_metric,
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
        title="Jobgers Outreach Service (SVC-007 — Next Slice)",
        version="1.0.0",
        description="Hiring manager public contact lookup and manual-send outreach (BR-007).",
        lifespan=lifespan,
    )
    app.state.outreach_service = outreach_service
    app.state.outreach_settings = cfg
    app.state.outreach_engine = engine

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        OUTREACH_REQUEST_COUNT.labels(
            method=request.method, route=route_path, status_code=str(response.status_code)
        ).inc()
        OUTREACH_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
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
