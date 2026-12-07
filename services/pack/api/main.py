"""FastAPI composition root for SVC-003 pack-service (Tech PRD §7.4, §8.2)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, Request, Response
from jobgers_shared.core_ports import Clock, LocalFsStorage, SecretStore, Storage, SystemClock
from jobgers_shared.errors import register_error_handlers
from jobgers_shared.logging import configure_logging
from jobgers_shared.middleware import install_security_middleware
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.middleware.base import RequestResponseEndpoint

from services.pack.adapters.db.models import Base
from services.pack.adapters.db.repository import (
    SqlAlchemyPackRepository,
    create_sqlite_engine,
)
from services.pack.adapters.llm import build_llm_provider
from services.pack.adapters.renderer import TectonicLatexAdapter
from services.pack.api.clients import HttpDiscoveryClient, HttpProfileClient
from services.pack.api.routes import (
    PACK_GENERATION_DURATION,
    PACK_LLM_COST_USD_TOTAL,
    PACK_REQUEST_COUNT,
    PACK_REQUEST_LATENCY,
    PACK_TRUTHFULNESS_TOTAL,
    SERVICE_NAME,
    router,
)
from services.pack.application.config import PackSettings
from services.pack.application.use_cases import PackService
from services.pack.ports.document_renderer import DocumentRenderer
from services.pack.ports.llm_provider import LLMProvider
from services.pack.ports.repository import PackRepository
from services.pack.ports.upstream_clients import DiscoveryClient, ProfileClient

_TASK_NAMES: tuple[str, ...] = ("tailor_resume", "draft_cover_letter", "extract_skills")


def _record_truthfulness_metric(passed: bool) -> None:
    PACK_TRUTHFULNESS_TOTAL.labels(outcome="passed" if passed else "rejected").inc()


def _record_token_cost_metric(provider: str, cost_usd: float) -> None:
    if cost_usd > 0.0:
        PACK_LLM_COST_USD_TOTAL.labels(provider=provider).inc(cost_usd)


def create_app(
    settings: PackSettings | None = None,
    *,
    clock: Clock | None = None,
    storage: Storage | None = None,
    repository: PackRepository | None = None,
    profile_client: ProfileClient | None = None,
    discovery_client: DiscoveryClient | None = None,
    llm_provider: LLMProvider | None = None,
    document_renderer: DocumentRenderer | None = None,
    secret_store: SecretStore | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Wire SVC-003 pack-service with hexagonal adapters and shared security middleware."""
    cfg = settings or PackSettings()
    configure_logging(SERVICE_NAME, level=cfg.log_level)

    engine: AsyncEngine | None = None
    if repository is not None:
        resolved_repo: PackRepository = repository
    else:
        engine = create_sqlite_engine(cfg.pack_db_path)
        resolved_repo = SqlAlchemyPackRepository(engine)

    resolved_clock = clock or SystemClock()
    resolved_storage = storage or LocalFsStorage(Path(cfg.pack_blob_dir))
    resolved_profile_client: ProfileClient = profile_client or HttpProfileClient(
        base_url=cfg.profile_service_url,
        session_secret=cfg.jobgers_session_secret,
    )
    resolved_discovery_client: DiscoveryClient = discovery_client or HttpDiscoveryClient(
        base_url=cfg.discovery_service_url,
        session_secret=cfg.jobgers_session_secret,
    )
    resolved_renderer: DocumentRenderer = document_renderer or TectonicLatexAdapter(
        tectonic_bin=cfg.tectonic_bin_path,
    )

    task_providers: dict[str, LLMProvider] = {}
    task_provider_names: dict[str, str] = {}
    if llm_provider is not None:
        resolved_llm = llm_provider
        provider_name = str(getattr(llm_provider, "provider_name", cfg.ai_provider)).lower()
    else:
        resolved_llm = build_llm_provider(cfg, secret_store=secret_store)
        provider_name = cfg.ai_provider.strip().lower()
        for task_name in _TASK_NAMES:
            t_provider, _ = cfg.resolve_task_provider_and_model(task_name)
            task_provider_names[task_name] = t_provider
            task_providers[task_name] = build_llm_provider(
                cfg,
                secret_store=secret_store,
                task=task_name,
            )

    pack_service = PackService(
        repo=resolved_repo,
        clock=resolved_clock,
        storage=resolved_storage,
        profile_client=resolved_profile_client,
        discovery_client=resolved_discovery_client,
        llm_provider=resolved_llm,
        document_renderer=resolved_renderer,
        monthly_budget_usd=cfg.ai_monthly_budget_usd,
        provider_name=provider_name,
        task_providers=task_providers or None,
        task_provider_names=task_provider_names or None,
        prompts_dir=Path(cfg.prompts_dir) if cfg.prompts_dir else None,
        on_truthfulness_result=_record_truthfulness_metric,
        on_generation_duration=PACK_GENERATION_DURATION.observe,
        on_token_cost=_record_token_cost_metric,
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
        title="Jobgers Application Pack Service (SVC-003)",
        version="1.0.0",
        description=(
            "Tailored resume & cover-letter generation with BR-001 truthfulness guard, "
            "editing, revert, and PDF export."
        ),
        lifespan=lifespan,
    )
    app.state.pack_service = pack_service
    app.state.pack_settings = cfg
    app.state.pack_engine = engine
    app.state.llm_provider = resolved_llm
    app.state.document_renderer = resolved_renderer

    @app.middleware("http")
    async def record_prometheus_metrics(
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        start = monotonic()
        response = await call_next(request)
        elapsed = monotonic() - start
        route_path = request.url.path
        PACK_REQUEST_COUNT.labels(
            method=request.method,
            route=route_path,
            status_code=str(response.status_code),
        ).inc()
        PACK_REQUEST_LATENCY.labels(method=request.method, route=route_path).observe(elapsed)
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
