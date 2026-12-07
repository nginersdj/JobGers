"""FastAPI routes for SVC-004 tracker-service (API-009..API-010, /internal/events, metrics)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from services.tracker.application.use_cases import TrackerService
from services.tracker.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_EMAIL_STATUS_DETECTED,
    ApplicationStatus,
    ResponseInsights,
    TrackedApplication,
)

SERVICE_NAME = "tracker-service"

TRACKER_REQUEST_COUNT = Counter(
    "jobgers_tracker_requests_total",
    "Total HTTP requests handled by tracker-service",
    labelnames=("method", "route", "status_code"),
)
TRACKER_REQUEST_LATENCY = Histogram(
    "jobgers_tracker_request_duration_seconds",
    "HTTP request duration in seconds for tracker-service",
    labelnames=("method", "route"),
)
TRACKER_APPLICATIONS_CREATED_TOTAL = Counter(
    "jobgers_tracker_applications_created_total",
    "Total confirmed tracked applications logged (MET-004)",
)
TRACKER_STATUS_CHANGES_TOTAL = Counter(
    "jobgers_tracker_status_changes_total",
    "Total TrackedApplication status transitions recorded (MET-004)",
    labelnames=("status",),
)
TRACKER_EXPORTS_TOTAL = Counter(
    "jobgers_tracker_exports_total",
    "Total tracker spreadsheet exports completed",
    labelnames=("format",),
)


class HealthResponse(BaseModel):
    """Health/readiness probe schema."""

    status: str
    service: str


class DeleteResponseDTO(BaseModel):
    """Delete confirmation schema."""

    deleted: bool


class TimelineEntryDTO(BaseModel):
    """Audit entry on a TrackedApplication timeline."""

    timestamp: str
    event: str
    detail: str


class ApplicationCreateDTO(BaseModel):
    """Request schema for API-009 POST /v1/applications."""

    job_listing_id: str | None = None
    application_pack_id: str | None = None
    company: str = Field(min_length=1, max_length=150)
    role_title: str = Field(min_length=1, max_length=200)
    job_url: str | None = None
    applied_at: datetime | None = None
    notes: str | None = Field(default=None, max_length=5000)


class ApplicationPatchDTO(BaseModel):
    """Request schema for API-009 PATCH /v1/applications/{id}."""

    status: ApplicationStatus | None = None
    notes: str | None = Field(default=None, max_length=5000)
    applied_at: datetime | None = None
    manual_override: bool = False


class TrackedApplicationDTO(BaseModel):
    """Serialized TrackedApplication matching contracts/openapi/svc-004-tracker.yaml."""

    id: str
    job_listing_id: str | None = None
    application_pack_id: str | None = None
    company: str
    role_title: str
    job_url: str | None = None
    applied_at: str
    status: ApplicationStatus
    notes: str | None = None
    timeline: list[TimelineEntryDTO]
    last_status_change_at: str
    days_since_update: int = Field(ge=0)


class ApplicationListResponseDTO(BaseModel):
    """Response DTO for API-009 GET /v1/applications."""

    items: list[TrackedApplicationDTO]
    next_cursor: str | None = None


class SilentApplicationSummaryDTO(BaseModel):
    """Summary of a >=14-day silent Applied application in InsightsResponse."""

    id: str
    company: str
    role_title: str
    applied_at: str
    last_status_change_at: str
    days_since_update: int = Field(ge=0)


class InsightsResponseDTO(BaseModel):
    """Response DTO for API-010 GET /v1/insights."""

    total_applications: int = Field(ge=0)
    min_threshold_met: bool
    by_status: dict[str, int]
    response_rate_pct: float = Field(ge=0.0, le=100.0)
    silent_applications: list[SilentApplicationSummaryDTO] = Field(
        default_factory=list[SilentApplicationSummaryDTO]
    )


class IncomingEventDTO(BaseModel):
    """Flexible event DTO accepting OutboxEvent envelopes and flat EVT-003/EVT-007 payloads."""

    model_config = ConfigDict(extra="allow")

    event_id: str = Field(min_length=1)
    event_type: str | None = None
    correlation_id: str | None = None
    occurred_at: datetime | str | None = None
    requested_at: datetime | str | None = None
    tracked_application_id: str | None = None
    payload: dict[str, Any] | None = None
    attempt_count: int = 0


class EventAckResponseDTO(BaseModel):
    """Acknowledgement DTO for POST /internal/events."""

    status: str
    event_id: str


def _format_iso_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_application_dto(app: TrackedApplication, now_utc: datetime) -> TrackedApplicationDTO:
    return TrackedApplicationDTO(
        id=app.id,
        job_listing_id=app.job_listing_id,
        application_pack_id=app.application_pack_id,
        company=app.company,
        role_title=app.role_title,
        job_url=app.job_url,
        applied_at=_format_iso_utc(app.applied_at),
        status=app.status,
        notes=app.notes,
        timeline=[
            TimelineEntryDTO(
                timestamp=_format_iso_utc(entry.timestamp),
                event=entry.event,
                detail=entry.detail,
            )
            for entry in app.timeline
        ],
        last_status_change_at=_format_iso_utc(app.last_status_change_at),
        days_since_update=app.days_since_update(now_utc),
    )


def _to_insights_dto(insights: ResponseInsights) -> InsightsResponseDTO:
    return InsightsResponseDTO(
        total_applications=insights.total_applications,
        min_threshold_met=insights.min_threshold_met,
        by_status=dict(insights.by_status),
        response_rate_pct=insights.response_rate_pct,
        silent_applications=[
            SilentApplicationSummaryDTO(
                id=item.id,
                company=item.company,
                role_title=item.role_title,
                applied_at=_format_iso_utc(item.applied_at),
                last_status_change_at=_format_iso_utc(item.last_status_change_at),
                days_since_update=item.days_since_update,
            )
            for item in insights.silent_applications
        ],
    )


def _extract_correlation_id(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    if isinstance(state_cid, str) and state_cid:
        return state_cid
    header_cid = request.headers.get("X-Correlation-ID")
    return header_cid if header_cid else None


def get_tracker_service(request: Request) -> TrackerService:
    """Resolve `TrackerService` from FastAPI application state."""
    return cast(TrackerService, request.app.state.tracker_service)


ServiceDep = Annotated[TrackerService, Depends(get_tracker_service)]

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse, tags=["health"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["health"])
async def readyz(service: ServiceDep) -> HealthResponse:
    """Readiness probe checking DB-004 connectivity."""
    ready = await service.check_ready()
    if not ready:
        raise DomainError(
            "SERVICE_NOT_READY",
            "Tracker database is unavailable.",
            status_code=503,
        )
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus scrape endpoint (MET-004)."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/v1/applications", response_model=ApplicationListResponseDTO, tags=["applications"])
async def list_applications(
    service: ServiceDep,
    status: Annotated[ApplicationStatus | None, Query()] = None,
    q: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query()] = None,
) -> ApplicationListResponseDTO:
    """API-009: List tracked applications with cursor pagination, status filter, and FTS5 search."""
    page = await service.list_applications(
        status=status,
        q=q,
        limit=limit,
        cursor=cursor,
    )
    now = service.now_utc()
    return ApplicationListResponseDTO(
        items=[_to_application_dto(item, now) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/v1/applications",
    response_model=TrackedApplicationDTO,
    status_code=201,
    tags=["applications"],
)
async def create_application(
    body: ApplicationCreateDTO,
    request: Request,
    service: ServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> TrackedApplicationDTO:
    """API-009: Log a confirmed or external application (BR-004)."""
    created = await service.create_application(
        company=body.company,
        role_title=body.role_title,
        job_listing_id=body.job_listing_id,
        application_pack_id=body.application_pack_id,
        job_url=body.job_url,
        applied_at=body.applied_at,
        notes=body.notes,
        idempotency_key=idempotency_key,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_application_dto(created, service.now_utc())


# Registered before /v1/applications/{id} so "export" is never captured as an {id}.
@router.get("/v1/applications/export", tags=["applications"])
async def export_applications(
    request: Request,
    service: ServiceDep,
    fmt: Annotated[str, Query(alias="format")],
    from_date: Annotated[datetime | None, Query()] = None,
    to_date: Annotated[datetime | None, Query()] = None,
) -> Response:
    """API-010: Export tracked applications as binary `.xlsx` or `.csv` file."""
    result = await service.export_applications(
        fmt=fmt,
        from_date=from_date,
        to_date=to_date,
        correlation_id=_extract_correlation_id(request),
    )
    return Response(
        content=result.content,
        media_type=result.media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{result.filename}"',
        },
    )


@router.patch(
    "/v1/applications/{id}",
    response_model=TrackedApplicationDTO,
    tags=["applications"],
)
async def update_application(
    id: str,
    body: ApplicationPatchDTO,
    request: Request,
    service: ServiceDep,
) -> TrackedApplicationDTO:
    """API-009: Update status (with optional manual_override), notes, or applied_at."""
    updated = await service.update_application(
        id,
        status=body.status,
        notes=body.notes,
        notes_provided="notes" in body.model_fields_set,
        applied_at=body.applied_at,
        manual_override=body.manual_override,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_application_dto(updated, service.now_utc())


@router.delete(
    "/v1/applications/{id}",
    response_model=DeleteResponseDTO,
    tags=["applications"],
)
async def delete_application(
    id: str,
    request: Request,
    service: ServiceDep,
) -> DeleteResponseDTO:
    """API-009: Delete an individual tracked application."""
    await service.delete_application(
        id,
        correlation_id=_extract_correlation_id(request),
    )
    return DeleteResponseDTO(deleted=True)


@router.get("/v1/insights", response_model=InsightsResponseDTO, tags=["insights"])
async def get_insights(
    request: Request,
    service: ServiceDep,
) -> InsightsResponseDTO:
    """API-010: Return application funnel insights and >=14-day silent reminders."""
    insights = await service.get_insights(
        correlation_id=_extract_correlation_id(request),
    )
    return _to_insights_dto(insights)


@router.post("/internal/events", response_model=EventAckResponseDTO, tags=["internal"])
async def receive_internal_event(
    body: IncomingEventDTO,
    request: Request,
    service: ServiceDep,
) -> EventAckResponseDTO:
    """Consume OutboxEvent envelopes (EVT-003) or flat EVT-003/EVT-007 payloads."""
    state_cid = _extract_correlation_id(request)
    correlation_id = body.correlation_id or state_cid or body.event_id

    if body.event_type is not None:
        event_type = body.event_type
        payload: dict[str, Any] = body.payload if body.payload is not None else {}
    elif body.requested_at is not None:
        event_type = EVENT_DATA_CLEAR_REQUESTED
        payload = body.model_dump(mode="json")
    elif body.tracked_application_id is not None:
        event_type = EVENT_EMAIL_STATUS_DETECTED
        payload = body.model_dump(mode="json")
    else:
        raise DomainError(
            "INVALID_EVENT_ENVELOPE",
            "Event payload must include 'event_type', 'requested_at', or 'tracked_application_id'.",
            status_code=422,
        )

    result = await service.handle_event(
        event_id=body.event_id,
        event_type=event_type,
        correlation_id=correlation_id,
        payload=payload,
    )
    return EventAckResponseDTO(status=result["status"], event_id=result["event_id"])
