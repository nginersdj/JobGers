"""FastAPI routes for SVC-005 email-sync-service (API-011..API-012, /internal/events, metrics)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field
from services.email_sync.application.use_cases import EmailSyncService
from services.email_sync.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    AdapterType,
    DetectedStatus,
    EmailCheckSummary,
    EmailConnection,
    EmailConnectionStatus,
    EmailMatchStatus,
    EmailScanEvent,
    ResolveAction,
)

SERVICE_NAME = "email-sync-service"

EMAIL_SYNC_REQUEST_COUNT = Counter(
    "jobgers_email_sync_requests_total",
    "Total HTTP requests handled by email-sync-service",
    labelnames=("method", "route", "status_code"),
)
EMAIL_SYNC_REQUEST_LATENCY = Histogram(
    "jobgers_email_sync_request_duration_seconds",
    "HTTP request duration in seconds for email-sync-service",
    labelnames=("method", "route"),
)
EMAIL_SYNC_AUTO_MATCHED_TOTAL = Counter(
    "jobgers_email_sync_auto_matched_total",
    "Total email scan events auto-matched to a tracked application (MET-004)",
)
EMAIL_SYNC_AMBIGUOUS_FLAGGED_TOTAL = Counter(
    "jobgers_email_sync_ambiguous_flagged_total",
    "Total ambiguous email scan events flagged for user review (MET-004, BR-006)",
)
EMAIL_SYNC_IGNORED_TOTAL = Counter(
    "jobgers_email_sync_ignored_total",
    "Total unrelated/promotional emails ignored during scans (MET-004)",
)
EMAIL_SYNC_AUTH_EXPIRED_TOTAL = Counter(
    "jobgers_email_sync_auth_expired_total",
    "Total email provider auth-expired failures encountered (FR-008.AC3)",
)


class HealthResponse(BaseModel):
    """Health/readiness probe schema."""

    status: str
    service: str


class EmailConnectionPutDTO(BaseModel):
    """Request schema for API-011 PUT /v1/email/connection."""

    adapter_type: AdapterType
    email_address: str = Field(min_length=3, max_length=320)
    imap_host: str | None = Field(default=None, max_length=255)


class EmailConnectionDTO(BaseModel):
    """Serialized EmailConnection matching contracts/openapi/svc-005-email-sync.yaml."""

    id: str
    adapter_type: AdapterType
    email_address: str
    imap_host: str | None = None
    status: EmailConnectionStatus
    last_checked_at: str | None = None


class EmailCheckSummaryDTO(BaseModel):
    """Response schema for API-011 POST /v1/email/check."""

    auto_updated: int = Field(ge=0)
    ambiguous_flagged: int = Field(ge=0)
    ignored: int = Field(ge=0)


class EmailScanEventDTO(BaseModel):
    """Serialized EmailScanEvent matching contracts/openapi/svc-005-email-sync.yaml."""

    id: str
    provider_message_id: str
    sender: str = Field(max_length=255)
    subject: str = Field(max_length=500)
    received_at: str
    snippet: str = Field(max_length=400)
    detected_status: DetectedStatus | None = None
    confidence_score: float = Field(ge=0.0, le=1.0)
    match_status: EmailMatchStatus
    matched_application_id: str | None = None
    candidate_company: str | None = None
    candidate_app_ids: list[str] = Field(default_factory=list)


class AmbiguousEmailListResponseDTO(BaseModel):
    """Paginated response DTO for API-012 GET /v1/email/ambiguous."""

    items: list[EmailScanEventDTO]
    next_cursor: str | None = None


class AmbiguousResolveRequestDTO(BaseModel):
    """Request schema for API-012 POST /v1/email/ambiguous/{id}/resolve."""

    action: ResolveAction
    tracked_application_id: str | None = None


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


def _to_connection_dto(conn: EmailConnection) -> EmailConnectionDTO:
    return EmailConnectionDTO(
        id=conn.id,
        adapter_type=conn.adapter_type,
        email_address=conn.email_address,
        imap_host=conn.imap_host,
        status=conn.status,
        last_checked_at=_format_iso_utc(conn.last_checked_at) if conn.last_checked_at else None,
    )


def _to_scan_event_dto(event: EmailScanEvent) -> EmailScanEventDTO:
    return EmailScanEventDTO(
        id=event.id,
        provider_message_id=event.provider_message_id,
        sender=event.sender,
        subject=event.subject,
        received_at=_format_iso_utc(event.received_at),
        snippet=event.snippet,
        detected_status=event.detected_status,
        confidence_score=event.confidence_score,
        match_status=event.match_status,
        matched_application_id=event.matched_application_id,
        candidate_company=event.candidate_company,
        candidate_app_ids=list(event.candidate_app_ids),
    )


def _to_check_summary_dto(summary: EmailCheckSummary) -> EmailCheckSummaryDTO:
    return EmailCheckSummaryDTO(
        auto_updated=summary.auto_updated,
        ambiguous_flagged=summary.ambiguous_flagged,
        ignored=summary.ignored,
    )


def _extract_correlation_id(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    if isinstance(state_cid, str) and state_cid:
        return state_cid
    header_cid = request.headers.get("X-Correlation-ID")
    return header_cid if header_cid else None


def get_email_sync_service(request: Request) -> EmailSyncService:
    """Resolve `EmailSyncService` from FastAPI application state."""
    return cast(EmailSyncService, request.app.state.email_sync_service)


ServiceDep = Annotated[EmailSyncService, Depends(get_email_sync_service)]

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse, tags=["health"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["health"])
async def readyz(service: ServiceDep) -> HealthResponse:
    """Readiness probe checking DB-005 connectivity."""
    ready = await service.check_ready()
    if not ready:
        raise DomainError(
            "SERVICE_NOT_READY",
            "Email sync database is unavailable.",
            status_code=503,
        )
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus scrape endpoint (`MET-004`)."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/v1/email/connection", response_model=EmailConnectionDTO, tags=["email"])
async def get_email_connection(service: ServiceDep) -> EmailConnectionDTO:
    """API-011: Get current read-only email connection configuration and status."""
    connection = await service.get_connection()
    return _to_connection_dto(connection)


@router.put("/v1/email/connection", response_model=EmailConnectionDTO, tags=["email"])
async def put_email_connection(
    body: EmailConnectionPutDTO,
    request: Request,
    service: ServiceDep,
) -> EmailConnectionDTO:
    """API-011: Configure and verify read-only email connection (`SM-006` -> Connected)."""
    connection = await service.configure_connection(
        adapter_type=body.adapter_type,
        email_address=body.email_address,
        imap_host=body.imap_host,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_connection_dto(connection)


@router.delete("/v1/email/connection", response_model=EmailConnectionDTO, tags=["email"])
async def delete_email_connection(
    request: Request,
    service: ServiceDep,
) -> EmailConnectionDTO:
    """API-011: Disconnect read-only email connection and wipe `DB-005` connection row."""
    disconnected = await service.disconnect_connection(
        correlation_id=_extract_correlation_id(request),
    )
    return _to_connection_dto(disconnected)


@router.post("/v1/email/check", response_model=EmailCheckSummaryDTO, tags=["email"])
async def trigger_email_check(
    request: Request,
    service: ServiceDep,
) -> EmailCheckSummaryDTO:
    """API-011: Scan inbox read-only, deduplicate by RFC 822 Message-ID, and classify."""
    summary = await service.check_emails(
        correlation_id=_extract_correlation_id(request),
    )
    return _to_check_summary_dto(summary)


@router.get("/v1/email/ambiguous", response_model=AmbiguousEmailListResponseDTO, tags=["email"])
async def list_ambiguous_emails(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query()] = None,
) -> AmbiguousEmailListResponseDTO:
    """API-012: List ambiguous email events awaiting manual role assignment (`BR-006`)."""
    page = await service.list_ambiguous(limit=limit, cursor=cursor)
    return AmbiguousEmailListResponseDTO(
        items=[_to_scan_event_dto(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.post(
    "/v1/email/ambiguous/{id}/resolve",
    response_model=EmailScanEventDTO,
    tags=["email"],
)
async def resolve_ambiguous_email(
    id: str,
    body: AmbiguousResolveRequestDTO,
    request: Request,
    service: ServiceDep,
) -> EmailScanEventDTO:
    """API-012: Assign an ambiguous email to a tracked application or dismiss it (`SM-005`)."""
    resolved = await service.resolve_ambiguous(
        id,
        action=body.action,
        tracked_application_id=body.tracked_application_id,
        correlation_id=_extract_correlation_id(request),
    )
    return _to_scan_event_dto(resolved)


@router.post("/internal/events", response_model=EventAckResponseDTO, tags=["internal"])
async def receive_internal_event(
    body: IncomingEventDTO,
    request: Request,
    service: ServiceDep,
) -> EventAckResponseDTO:
    """Consume OutboxEvent envelopes or flat `EVT-007` workspace wipe payloads."""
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
