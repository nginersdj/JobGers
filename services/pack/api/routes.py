"""FastAPI routes for SVC-003 pack-service (API-007..API-008, /internal/events, metrics)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Header, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from services.pack.application.use_cases import PackService
from services.pack.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    ApplicationPack,
    PackStatus,
)

SERVICE_NAME = "pack-service"

PACK_REQUEST_COUNT = Counter(
    "jobgers_pack_requests_total",
    "Total HTTP requests handled by pack-service",
    labelnames=("method", "route", "status_code"),
)
PACK_REQUEST_LATENCY = Histogram(
    "jobgers_pack_request_duration_seconds",
    "HTTP request duration in seconds for pack-service",
    labelnames=("method", "route"),
)
PACK_GENERATION_DURATION = Histogram(
    "jobgers_pack_generation_duration_seconds",
    "Application pack generation duration in seconds (MET-002)",
)
PACK_TRUTHFULNESS_TOTAL = Counter(
    "jobgers_pack_truthfulness_checks_total",
    "Deterministic BR-001 truthfulness verification outcomes (MET-003)",
    labelnames=("outcome",),
)
PACK_LLM_COST_USD_TOTAL = Counter(
    "jobgers_pack_llm_cost_usd_total",
    "Cumulative LLM token spend in USD recorded by pack-service (DEC-027)",
    labelnames=("provider",),
)


class HealthResponse(BaseModel):
    """Health/readiness probe schema."""

    status: str
    service: str


class PackGenerateRequestDTO(BaseModel):
    """Request schema for API-007 POST /v1/packs/generate."""

    job_listing_id: str = Field(min_length=1)
    manual_jd_text: str | None = Field(default=None, max_length=50_000)


class PackRegenerateRequestDTO(BaseModel):
    """Request schema for API-007 POST /v1/packs/{id}/regenerate."""

    guidance: str = Field(min_length=1, max_length=300)


class PackEditRequestDTO(BaseModel):
    """Request schema for API-008 PATCH /v1/packs/{id}."""

    resume_tex_source: str
    cover_letter_text: str
    recommended_skills: list[str]


class ApplicationPackDTO(BaseModel):
    """Serialized ApplicationPack matching contracts/openapi/svc-003-pack.yaml."""

    id: str
    job_listing_id: str
    version_num: int = Field(ge=1)
    status: PackStatus
    selected_bullet_ids: list[str]
    resume_tex_source: str
    cover_letter_text: str
    recommended_skills: list[str]
    guidance_prompt: str | None = Field(default=None, max_length=300)
    pdf_blob_path: str | None = None
    llm_provider_used: str
    token_cost_usd: float = Field(ge=0.0)
    created_at: str


class IncomingEventDTO(BaseModel):
    """Flexible event DTO accepting OutboxEvent envelopes and flat EVT-007 payloads."""

    model_config = ConfigDict(extra="allow")

    event_id: str = Field(min_length=1)
    event_type: str | None = None
    correlation_id: str | None = None
    occurred_at: datetime | str | None = None
    requested_at: datetime | str | None = None
    payload: dict[str, Any] | None = None
    attempt_count: int = 0


class EventAckResponseDTO(BaseModel):
    """Acknowledgement DTO for POST /internal/events."""

    status: str
    event_id: str


def _format_iso_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_pack_dto(pack: ApplicationPack) -> ApplicationPackDTO:
    return ApplicationPackDTO(
        id=pack.id,
        job_listing_id=pack.job_listing_id,
        version_num=pack.version_num,
        status=pack.status,
        selected_bullet_ids=list(pack.selected_bullet_ids),
        resume_tex_source=pack.resume_tex_source,
        cover_letter_text=pack.cover_letter_text,
        recommended_skills=list(pack.recommended_skills),
        guidance_prompt=pack.guidance_prompt,
        pdf_blob_path=pack.pdf_blob_path,
        llm_provider_used=pack.llm_provider_used,
        token_cost_usd=pack.token_cost_usd,
        created_at=_format_iso_utc(pack.created_at),
    )


def _extract_correlation_id(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    if isinstance(state_cid, str) and state_cid:
        return state_cid
    header_cid = request.headers.get("X-Correlation-ID")
    return header_cid if header_cid else None


def get_pack_service(request: Request) -> PackService:
    """Resolve `PackService` from FastAPI application state."""
    return cast(PackService, request.app.state.pack_service)


ServiceDep = Annotated[PackService, Depends(get_pack_service)]

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse, tags=["health"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["health"])
async def readyz(service: ServiceDep) -> HealthResponse:
    """Readiness probe checking DB-003 connectivity."""
    ready = await service.check_ready()
    if not ready:
        raise DomainError(
            "SERVICE_NOT_READY",
            "Pack database is unavailable.",
            status_code=503,
        )
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus scrape endpoint (MET-002, MET-003, LLM USD spend)."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.post(
    "/v1/packs/generate",
    response_model=ApplicationPackDTO,
    status_code=201,
    tags=["packs"],
)
async def generate_pack(
    body: PackGenerateRequestDTO,
    request: Request,
    service: ServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ApplicationPackDTO:
    """API-007: Generate tailored ApplicationPack verified against SVC-001 ResumeBullets."""
    pack = await service.generate_pack(
        job_listing_id=body.job_listing_id,
        manual_jd_text=body.manual_jd_text,
        idempotency_key=idempotency_key,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_pack_dto(pack)


@router.post(
    "/v1/packs/{id}/regenerate",
    response_model=ApplicationPackDTO,
    status_code=201,
    tags=["packs"],
)
async def regenerate_pack(
    id: str,
    body: PackRegenerateRequestDTO,
    request: Request,
    service: ServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> ApplicationPackDTO:
    """API-007: Regenerate ApplicationPack with user guidance prompt (<=300 chars)."""
    pack = await service.regenerate_pack(
        id,
        guidance=body.guidance,
        idempotency_key=idempotency_key,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_pack_dto(pack)


@router.get("/v1/packs/{id}", response_model=ApplicationPackDTO, tags=["packs"])
async def get_pack(id: str, service: ServiceDep) -> ApplicationPackDTO:
    """API-008: Fetch ApplicationPack details."""
    pack = await service.get_pack(id)
    return _to_pack_dto(pack)


@router.patch("/v1/packs/{id}", response_model=ApplicationPackDTO, tags=["packs"])
async def edit_pack(
    id: str,
    body: PackEditRequestDTO,
    service: ServiceDep,
) -> ApplicationPackDTO:
    """API-008: Save user edits to LaTeX resume, cover letter, and recommended skills."""
    pack = await service.edit_pack(
        id,
        resume_tex_source=body.resume_tex_source,
        cover_letter_text=body.cover_letter_text,
        recommended_skills=body.recommended_skills,
    )
    return _to_pack_dto(pack)


@router.post("/v1/packs/{id}/revert", response_model=ApplicationPackDTO, tags=["packs"])
async def revert_pack(id: str, service: ServiceDep) -> ApplicationPackDTO:
    """API-008: Revert ApplicationPack to previous saved version."""
    pack = await service.revert_pack(id)
    return _to_pack_dto(pack)


@router.post("/v1/packs/{id}/export/pdf", tags=["packs"])
async def export_pack_pdf(
    id: str,
    request: Request,
    service: ServiceDep,
) -> Response:
    """API-008: Compile and download PDF (or return 500 PDF_RENDER_FAILED with .tex fallback)."""
    result = await service.export_pdf(
        id,
        correlation_id=_extract_correlation_id(request),
    )
    return Response(
        content=result.pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
        },
    )


@router.post("/internal/events", response_model=EventAckResponseDTO, tags=["internal"])
async def receive_internal_event(
    body: IncomingEventDTO,
    request: Request,
    service: ServiceDep,
) -> EventAckResponseDTO:
    """Consume OutboxEvent envelopes (EVT-002) or flat EVT-007 workspace wipe payloads."""
    state_cid = _extract_correlation_id(request)
    correlation_id = body.correlation_id or state_cid or body.event_id

    if body.event_type is not None:
        event_type = body.event_type
        payload: dict[str, Any] = body.payload if body.payload is not None else {}
    elif body.requested_at is not None:
        event_type = EVENT_DATA_CLEAR_REQUESTED
        payload = body.model_dump(mode="json")
    else:
        raise DomainError(
            "INVALID_EVENT_ENVELOPE",
            "Event payload must include 'event_type' or flat EVT-007 'requested_at'.",
            status_code=422,
        )

    result = await service.handle_event(
        event_id=body.event_id,
        event_type=event_type,
        correlation_id=correlation_id,
        payload=payload,
    )
    return EventAckResponseDTO(status=result["status"], event_id=result["event_id"])
