"""FastAPI routes for SVC-002 discovery-service (API-004..API-006, /internal/events, metrics)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Body, Depends, Header, Query, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from services.discovery.application.use_cases import DiscoveryService
from services.discovery.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    DiscoverySourceState,
    FetchRun,
    FetchRunStatus,
    JobListing,
    JobListingStatus,
    JobSource,
    JobSourceStatus,
    SourceType,
)

SERVICE_NAME = "discovery-service"

DISCOVERY_REQUEST_COUNT = Counter(
    "jobgers_discovery_requests_total",
    "Total HTTP requests handled by discovery-service",
    labelnames=("method", "route", "status_code"),
)
DISCOVERY_REQUEST_LATENCY = Histogram(
    "jobgers_discovery_request_duration_seconds",
    "HTTP request duration in seconds for discovery-service",
    labelnames=("method", "route"),
)
DISCOVERY_UNIQUE_JOBS_TOTAL = Counter(
    "jobgers_discovery_unique_jobs_total",
    "Total unique new job listings discovered by discovery-service (MET-001)",
)


class HealthResponse(BaseModel):
    """Health/readiness probe schema."""

    status: str
    service: str


class DeleteResponseDTO(BaseModel):
    """Delete confirmation schema."""

    deleted: bool


class JobSourceCreateDTO(BaseModel):
    """Request schema for API-004 POST /v1/sources."""

    source_type: SourceType
    company_name: str = Field(min_length=1, max_length=120)
    source_url: str = Field(min_length=1)


class JobSourcePatchDTO(BaseModel):
    """Request schema for API-004 PATCH /v1/sources/{id}."""

    company_name: str | None = Field(default=None, min_length=1, max_length=120)
    source_url: str | None = None
    status: JobSourceStatus | None = None


class JobSourceDTO(BaseModel):
    """Serialized JobSource matching contracts/openapi/svc-002-discovery.yaml."""

    id: str
    source_type: SourceType
    company_name: str
    source_url: str
    status: JobSourceStatus
    consecutive_failures: int = Field(ge=0)
    last_error: str | None = None
    last_checked_at: str | None = None


class JobSourceListResponseDTO(BaseModel):
    """Response DTO for API-004 GET /v1/sources."""

    items: list[JobSourceDTO]
    next_cursor: str | None = None


class FetchTriggerRequestDTO(BaseModel):
    """Optional empty request body for API-005 POST /v1/discovery/fetch."""

    model_config = ConfigDict(extra="forbid")


class FetchAcceptedResponseDTO(BaseModel):
    """Response DTO for API-005 POST /v1/discovery/fetch."""

    run_id: str


class DiscoverySourceProgressDTO(BaseModel):
    """Per-source progress DTO for API-005 GET /v1/discovery/runs/{run_id}."""

    source_id: str
    company_name: str
    state: DiscoverySourceState
    found_count: int = Field(ge=0)
    error: str | None = None


class DiscoveryRunStatusDTO(BaseModel):
    """Response DTO for API-005 GET /v1/discovery/runs/{run_id}."""

    run_id: str
    status: FetchRunStatus
    new_unique_count: int = Field(ge=0)
    sources: list[DiscoverySourceProgressDTO]
    partial_errors: list[str]


class JobListingDTO(BaseModel):
    """Serialized JobListing matching contracts/openapi/svc-002-discovery.yaml."""

    id: str
    source_id: str | None = None
    title: str = Field(min_length=1, max_length=200)
    company: str = Field(min_length=1, max_length=150)
    location_india: str
    salary_inr_min: int | None = Field(default=None, ge=0)
    salary_inr_max: int | None = Field(default=None, ge=0)
    job_url: str
    description_text: str | None = Field(default=None, max_length=50_000)
    status: JobListingStatus
    first_seen_at: str
    archived_at: str | None = None
    age_days: int = Field(ge=0)


class JobListResponseDTO(BaseModel):
    """Response DTO for API-006 GET /v1/jobs."""

    items: list[JobListingDTO]
    next_cursor: str | None = None


class JobStatusPatchDTO(BaseModel):
    """Request schema for API-006 PATCH /v1/jobs/{id}/status."""

    status: JobListingStatus
    description_text: str | None = Field(default=None, max_length=50_000)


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


def _to_source_dto(source: JobSource) -> JobSourceDTO:
    return JobSourceDTO(
        id=source.id,
        source_type=source.source_type,
        company_name=source.company_name,
        source_url=source.source_url,
        status=source.status,
        consecutive_failures=source.consecutive_failures,
        last_error=source.last_error,
        last_checked_at=(
            _format_iso_utc(source.last_checked_at) if source.last_checked_at is not None else None
        ),
    )


def _to_listing_dto(listing: JobListing, now_utc: datetime) -> JobListingDTO:
    return JobListingDTO(
        id=listing.id,
        source_id=listing.source_id,
        title=listing.title,
        company=listing.company,
        location_india=listing.location_india,
        salary_inr_min=listing.salary_inr_min,
        salary_inr_max=listing.salary_inr_max,
        job_url=listing.job_url,
        description_text=listing.description_text,
        status=listing.status,
        first_seen_at=_format_iso_utc(listing.first_seen_at),
        archived_at=(
            _format_iso_utc(listing.archived_at) if listing.archived_at is not None else None
        ),
        age_days=listing.age_days(now_utc),
    )


def _to_run_dto(run: FetchRun) -> DiscoveryRunStatusDTO:
    return DiscoveryRunStatusDTO(
        run_id=run.run_id,
        status=run.status,
        new_unique_count=run.new_unique_count,
        sources=[
            DiscoverySourceProgressDTO(
                source_id=item.source_id,
                company_name=item.company_name,
                state=item.state,
                found_count=item.found_count,
                error=item.error,
            )
            for item in run.sources
        ],
        partial_errors=list(run.partial_errors),
    )


def _extract_correlation_id(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    if isinstance(state_cid, str) and state_cid:
        return state_cid
    header_cid = request.headers.get("X-Correlation-ID")
    return header_cid if header_cid else None


def get_discovery_service(request: Request) -> DiscoveryService:
    """Resolve `DiscoveryService` from FastAPI application state."""
    return cast(DiscoveryService, request.app.state.discovery_service)


ServiceDep = Annotated[DiscoveryService, Depends(get_discovery_service)]

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse, tags=["health"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["health"])
async def readyz(service: ServiceDep) -> HealthResponse:
    """Readiness probe checking DB-002 connectivity."""
    ready = await service.check_ready()
    if not ready:
        raise DomainError(
            "SERVICE_NOT_READY",
            "Discovery database is unavailable.",
            status_code=503,
        )
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus scrape endpoint (includes MET-001 counter)."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/v1/sources", response_model=JobSourceListResponseDTO, tags=["sources"])
async def list_sources(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 100,
    cursor: Annotated[str | None, Query()] = None,
) -> JobSourceListResponseDTO:
    """API-004: List watched job sources with cursor pagination."""
    page = await service.list_sources(limit=limit, cursor=cursor)
    return JobSourceListResponseDTO(
        items=[_to_source_dto(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/v1/sources",
    response_model=JobSourceDTO,
    status_code=201,
    tags=["sources"],
)
async def create_source(
    body: JobSourceCreateDTO,
    service: ServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> JobSourceDTO:
    """API-004: Add a watched job source (max 50)."""
    created = await service.create_source(
        source_type=body.source_type,
        company_name=body.company_name,
        source_url=body.source_url,
        idempotency_key=idempotency_key,
    )
    return _to_source_dto(created)


@router.patch("/v1/sources/{id}", response_model=JobSourceDTO, tags=["sources"])
async def update_source(
    id: str,
    body: JobSourcePatchDTO,
    service: ServiceDep,
) -> JobSourceDTO:
    """API-004: Update, pause, or resume a watched job source."""
    updated = await service.update_source(
        id,
        company_name=body.company_name,
        source_url=body.source_url,
        status=body.status,
    )
    return _to_source_dto(updated)


@router.delete("/v1/sources/{id}", response_model=DeleteResponseDTO, tags=["sources"])
async def delete_source(
    id: str,
    service: ServiceDep,
) -> DeleteResponseDTO:
    """API-004: Delete a watched job source."""
    await service.delete_source(id)
    return DeleteResponseDTO(deleted=True)


@router.post(
    "/v1/discovery/fetch",
    response_model=FetchAcceptedResponseDTO,
    status_code=202,
    tags=["discovery"],
)
async def trigger_discovery_fetch(
    request: Request,
    service: ServiceDep,
    _body: Annotated[FetchTriggerRequestDTO | None, Body()] = None,
) -> FetchAcceptedResponseDTO:
    """API-005 (BR-003): Manually trigger an on-demand job discovery run."""
    run = await service.trigger_fetch(correlation_id=_extract_correlation_id(request))
    return FetchAcceptedResponseDTO(run_id=run.run_id)


@router.get(
    "/v1/discovery/runs/{run_id}",
    response_model=DiscoveryRunStatusDTO,
    tags=["discovery"],
)
async def get_discovery_run(
    run_id: str,
    service: ServiceDep,
) -> DiscoveryRunStatusDTO:
    """API-005: Poll live discovery run progress and partial errors."""
    run = await service.get_fetch_run(run_id)
    return _to_run_dto(run)


@router.get("/v1/jobs", response_model=JobListResponseDTO, tags=["jobs"])
async def list_jobs(
    service: ServiceDep,
    status: Annotated[JobListingStatus | None, Query()] = None,
    company: Annotated[str | None, Query()] = None,
    source: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    cursor: Annotated[str | None, Query()] = None,
) -> JobListResponseDTO:
    """API-006: List discovered jobs with cursor pagination, filters, and FTS5 search."""
    page = await service.list_jobs(
        status=status,
        company=company,
        source=source,
        q=q,
        limit=limit,
        cursor=cursor,
    )
    now = service.now_utc()
    return JobListResponseDTO(
        items=[_to_listing_dto(item, now) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.patch("/v1/jobs/{id}/status", response_model=JobListingDTO, tags=["jobs"])
async def update_job_status(
    id: str,
    body: JobStatusPatchDTO,
    request: Request,
    service: ServiceDep,
) -> JobListingDTO:
    """API-006: Transition JobListing status per SM-002 (optionally supply JD text)."""
    updated = await service.update_job_status(
        id,
        status=body.status,
        description_text=body.description_text,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_listing_dto(updated, service.now_utc())


@router.post("/internal/events", response_model=EventAckResponseDTO, tags=["internal"])
async def receive_internal_event(
    body: IncomingEventDTO,
    request: Request,
    service: ServiceDep,
) -> EventAckResponseDTO:
    """Consume OutboxEvent envelopes or flat EVT-007 workspace wipe payloads."""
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

    result = await service.handle_internal_event(
        event_id=body.event_id,
        event_type=event_type,
        correlation_id=correlation_id,
        payload=payload,
    )
    return EventAckResponseDTO(status=result["status"], event_id=result["event_id"])
