"""FastAPI routes for SVC-007 outreach-service (API-014, /internal/events, metrics)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Header, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from services.outreach.application.use_cases import OutreachService
from services.outreach.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    MAX_CONTACTS,
    MAX_DRAFT_MESSAGE_LEN,
    MIN_DRAFT_MESSAGE_LEN,
    OutreachDraft,
)

SERVICE_NAME = "outreach-service"
OUTREACH_REQUEST_COUNT = Counter(
    "jobgers_outreach_requests_total",
    "Total HTTP requests handled by outreach-service",
    labelnames=("method", "route", "status_code"),
)
OUTREACH_REQUEST_LATENCY = Histogram(
    "jobgers_outreach_request_duration_seconds",
    "HTTP request duration in seconds for outreach-service",
    labelnames=("method", "route"),
)
OUTREACH_DISCOVER_TOTAL = Counter(
    "jobgers_outreach_discover_total",
    "Total cold outreach discovery attempts with contact hit status (MET-005)",
    labelnames=("contact_found",),
)


class HealthResponse(BaseModel):
    """Health/readiness probe schema."""

    status: str
    service: str


class DeleteResponseDTO(BaseModel):
    """Delete confirmation schema."""

    deleted: bool


class PublicContactDTO(BaseModel):
    """Public hiring manager contact schema matching svc-007-outreach.yaml."""

    name: str
    title: str
    profile_url: str


class OutreachDiscoverRequestDTO(BaseModel):
    """Request schema for API-014 POST /v1/outreach/discover."""

    tracked_application_id: str = Field(min_length=1)
    guidance: str | None = Field(default=None, max_length=300)


class OutreachDraftPatchDTO(BaseModel):
    """Request schema for API-014 PATCH /v1/outreach/{id} (BR-007)."""

    draft_message: str | None = Field(
        default=None, min_length=MIN_DRAFT_MESSAGE_LEN, max_length=MAX_DRAFT_MESSAGE_LEN
    )
    mark_sent_manually: bool = False


class OutreachDraftDTO(BaseModel):
    """Serialized OutreachDraft matching contracts/openapi/svc-007-outreach.yaml."""

    id: str
    tracked_application_id: str
    contacts: list[PublicContactDTO] = Field(
        default_factory=list[PublicContactDTO], max_length=MAX_CONTACTS
    )
    draft_message: str
    sent_manually_at: str | None = None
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


def _fmt_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_draft_dto(draft: OutreachDraft) -> OutreachDraftDTO:
    return OutreachDraftDTO(
        id=draft.id,
        tracked_application_id=draft.tracked_application_id,
        contacts=[
            PublicContactDTO(name=c.name, title=c.title, profile_url=c.profile_url)
            for c in draft.contacts
        ],
        draft_message=draft.draft_message,
        sent_manually_at=_fmt_utc(draft.sent_manually_at) if draft.sent_manually_at else None,
        created_at=_fmt_utc(draft.created_at),
    )


def _cid(request: Request) -> str | None:
    state_cid = getattr(request.state, "correlation_id", None)
    return (
        state_cid
        if isinstance(state_cid, str) and state_cid
        else (request.headers.get("X-Correlation-ID") or None)
    )


def get_outreach_service(request: Request) -> OutreachService:
    """Resolve `OutreachService` from FastAPI application state."""
    return cast(OutreachService, request.app.state.outreach_service)


ServiceDep = Annotated[OutreachService, Depends(get_outreach_service)]
router = APIRouter()


@router.get("/healthz", response_model=HealthResponse, tags=["health"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["health"])
async def readyz(service: ServiceDep) -> HealthResponse:
    """Readiness probe checking DB-007 connectivity."""
    if not await service.check_ready():
        raise DomainError("SERVICE_NOT_READY", "Outreach database is unavailable.", status_code=503)
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus scrape endpoint (MET-005)."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.post(
    "/v1/outreach/discover", response_model=OutreachDraftDTO, status_code=201, tags=["outreach"]
)
async def discover_outreach(
    body: OutreachDiscoverRequestDTO,
    request: Request,
    service: ServiceDep,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> OutreachDraftDTO:
    """API-014: Discover up to 5 public hiring manager contacts and draft cold outreach."""
    return _to_draft_dto(
        await service.discover_outreach(
            tracked_application_id=body.tracked_application_id,
            guidance=body.guidance,
            idempotency_key=idempotency_key,
            correlation_id=_cid(request),
        )
    )


@router.get("/v1/outreach/{id}", response_model=OutreachDraftDTO, tags=["outreach"])
async def get_outreach(id: str, service: ServiceDep) -> OutreachDraftDTO:
    """API-014: Fetch an OutreachDraft by ID."""
    return _to_draft_dto(await service.get_outreach(id))


@router.patch("/v1/outreach/{id}", response_model=OutreachDraftDTO, tags=["outreach"])
async def update_outreach(
    id: str, body: OutreachDraftPatchDTO, request: Request, service: ServiceDep
) -> OutreachDraftDTO:
    """API-014: Edit outreach draft message or record manual send date (BR-007)."""
    return _to_draft_dto(
        await service.update_outreach(
            id,
            draft_message=body.draft_message,
            mark_sent_manually=body.mark_sent_manually,
            correlation_id=_cid(request),
        )
    )


@router.delete("/v1/outreach/{id}", response_model=DeleteResponseDTO, tags=["outreach"])
async def delete_outreach(id: str, request: Request, service: ServiceDep) -> DeleteResponseDTO:
    """API-014: Discard an OutreachDraft without modifying TrackedApplication."""
    await service.delete_outreach(id, correlation_id=_cid(request))
    return DeleteResponseDTO(deleted=True)


@router.post("/internal/events", response_model=EventAckResponseDTO, tags=["internal"])
async def receive_internal_event(
    body: IncomingEventDTO, request: Request, service: ServiceDep
) -> EventAckResponseDTO:
    """Consume EVT-007 workspace clear events idempotently."""
    cid = body.correlation_id or _cid(request) or body.event_id
    if body.event_type is not None:
        event_type = body.event_type
        payload: dict[str, Any] = body.payload if body.payload is not None else {}
    elif body.requested_at is not None:
        event_type, payload = EVENT_DATA_CLEAR_REQUESTED, body.model_dump(mode="json")
    else:
        raise DomainError(
            "INVALID_EVENT_ENVELOPE",
            "Event payload must include 'event_type' or 'requested_at'.",
            status_code=422,
        )
    res = await service.handle_event(
        event_id=body.event_id, event_type=event_type, correlation_id=cid, payload=payload
    )
    return EventAckResponseDTO(status=res["status"], event_id=res["event_id"])
