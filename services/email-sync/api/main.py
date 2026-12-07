"""FastAPI composition root for SVC-005 email-sync-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, DotEnvSecretStore, SecretStore, SystemClock
from jobgers_shared.errors import register_error_handlers
from jobgers_shared.logging import configure_logging
from jobgers_shared.middleware import install_security_middleware
from jobgers_shared.outbox import EventBus, LocalHttpOutboxAdapter
from services.email_sync.adapters.db.models import Base
from services.email_sync.adapters.db.repository import (
    SqlAlchemyEmailSyncRepository,
    create_sqlite_engine,
)
from services.email_sync.adapters.email.fake_inbox import FakeReadOnlyInbox
from services.email_sync.adapters.email.gmail_oauth_adapter import GmailOAuthAdapter
from services.email_sync.adapters.email.imap_adapter import ImapReadOnlyAdapter
from services.email_sync.adapters.http_tracker_client import HttpTrackerClient
from services.email_sync.api.routes import (
    EMAIL_SYNC_AMBIGUOUS_FLAGGED_TOTAL,
    EMAIL_SYNC_AUTH_EXPIRED_TOTAL,
    EMAIL_SYNC_AUTO_MATCHED_TOTAL,
    EMAIL_SYNC_IGNORED_TOTAL,
    EMAIL_SYNC_REQUEST_COUNT,
    EMAIL_SYNC_REQUEST_LATENCY,
    SERVICE_NAME,
    router,
)
from services.email_sync.application.config import EmailSyncSettings
from services.email_sync.application.use_cases import EmailSyncService
from services.email_sync.domain.entities import EmailConnection
from services.email_sync.ports.email_reader import EmailReader
from services.email_sync.ports.repository import EmailSyncRepository
from services.email_sync.ports.tracker_client import EmailLlmClassifier, TrackerClient
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import RequestResponseEndpoint


def _build_reader_factory(
    cfg: EmailSyncSettings,
    secret_store: SecretStore,
) -> Callable[[EmailConnection], EmailReader]:
    default_fake_inbox = (
        FakeReadOnlyInbox() if cfg.email_adapter.strip().lower() == "fake" else None
    )

    def _reader_factory(connection: EmailConnection) -> EmailReader:
        if default_fake_inbox is not None:
            return default_fake_inbox
        if connection.adapter_type == "gmail_oauth" or cfg.email_adapter.strip().lower() in {
            "gmail_oauth",
            "gmail",
        }:
            return GmailOAuthAdapter(secret_store=secret_store)
        return ImapReadOnlyAdapter(
            secret_store=secret_store,
            imap_host=connection.imap_host or cfg.email_imap_host or None,
            imap_port=cfg.email_imap_port,
            username=connection.email_address or cfg.email_imap_username or None,
            folder=cfg.imap_folder,
        )

    return _reader_factory


def create_app(
    settings: EmailSyncSettings | None = None,
    *,
    clock: Clock | None = None,
    secret_store: SecretStore | None = None,
    repository: EmailSyncRepository | None = None,
    tracker_client: TrackerClient | None = None,
    email_reader: EmailReader | None = None,
    llm_classifier: EmailLlmClassifier | None = None,
    event_bus: EventBus | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-005 email-sync-service with hexagonal adapters and shared security middleware."""
    cfg = settings or EmailSyncSettings()
    configure_logging(SERVICE_NAME, level=cfg.log_level)

    engine: AsyncEngine | None = None
    if repository is not None:
        resolved_repo: EmailSyncRepository = repository
    else:
        engine = create_sqlite_engine(cfg.email_sync_db_path)
        resolved_repo = SqlAlchemyEmailSyncRepository(engine)

    resolved_clock = clock or SystemClock()
    resolved_secret_store: SecretStore = secret_store or DotEnvSecretStore(Path(cfg.env_file_path))
    resolved_tracker_client: TrackerClient = tracker_client or HttpTrackerClient(
        base_url=cfg.tracker_service_url,
        session_secret=cfg.jobgers_session_secret,
    )
    resolved_event_bus: EventBus = event_bus or LocalHttpOutboxAdapter(
        routes=cfg.outbox_routes(),
        session_secret=cfg.jobgers_session_secret,
    )

    reader_factory = _build_reader_factory(cfg, resolved_secret_store)

    email_sync_service = EmailSyncService(
        repo=resolved_repo,
        clock=resolved_clock,
        tracker_client=resolved_tracker_client,
        event_bus=resolved_event_bus,
        email_reader=email_reader,
        reader_factory=reader_factory,
        llm_classifier=llm_classifier,
        lookback_days=cfg.email_lookback_days,
        confidence_threshold=cfg.email_confidence_threshold,
        on_auto_matched=EMAIL_SYNC_AUTO_MATCHED_TOTAL.inc,
        on_ambiguous_flagged=EMAIL_SYNC_AMBIGUOUS_FLAGGED_TOTAL.inc,
        on_ignored=EMAIL_SYNC_IGNORED_TOTAL.inc,
        on_auth_expired=EMAIL_SYNC_AUTH_EXPIRED_TOTAL.inc,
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
        title="Jobgers Email Sync Service (SVC-005)",
        version="1.0.0",
        description=(
            "Strictly read-only IMAP/Gmail email sync, BR-006 status classification, "
            "and SM-005/SM-006 ambiguous review queue."
        ),
        lifespan=lifespan,
    )
    app.state.email_sync_service = email_sync_service
    app.state.email_sync_settings = cfg
    app.state.email_sync_engine = engine

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        EMAIL_SYNC_REQUEST_COUNT.labels(
            method=request.method,
            route=route_path,
            status_code=str(response.status_code),
        ).inc()
        EMAIL_SYNC_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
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
