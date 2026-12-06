"""FastAPI routes for SVC-006 notification-service (API-013, /internal/events, health, metrics)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Query, Request, Response
from jobgers_shared.errors import DomainError
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from services.notification.application.use_cases import NotificationService
from services.notification.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    ComType,
    IngestStatus,
    Notification,
)

SERVICE_NAME = "notification-service"

NOTIFICATION_REQUEST_COUNT = Counter(
    "jobgers_notification_requests_total",
    "Total HTTP requests handled by notification-service",
    labelnames=("method", "route", "status_code"),
)
NOTIFICATION_REQUEST_LATENCY = Histogram(
    "jobgers_notification_request_duration_seconds",
    "HTTP request duration in seconds for notification-service",
    labelnames=("method", "route"),
)


class HealthResponse(BaseModel):
    """Health/readiness response schema."""

    status: str
    service: str


class NotificationDTO(BaseModel):
    """Serialized Notification matching contracts/openapi/svc-006-notification.yaml."""

    id: str
    source_event_id: str
    com_type: ComType
    title: str = Field(max_length=160)
    body: str = Field(max_length=500)
    target_route: str
    is_read: bool
    is_dismissed: bool
    created_at: str


class NotificationListResponseDTO(BaseModel):
    """Response DTO for API-013 GET /v1/notifications."""

    unread_count: int = Field(ge=0)
    items: list[NotificationDTO]
    next_cursor: str | None = None


class ReadAllResponseDTO(BaseModel):
    """Response DTO for API-013 POST /v1/notifications/read-all."""

    marked_read: int = Field(ge=0)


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


class EventIngestResponseDTO(BaseModel):
    """Response DTO for POST /internal/events."""

    status: IngestStatus
    event_id: str
    notification_id: str | None = None
    reason: str | None = None


def _format_iso_utc(dt: datetime) -> str:
    utc_dt = dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_notification_dto(notif: Notification) -> NotificationDTO:
    return NotificationDTO(
        id=notif.id,
        source_event_id=notif.source_event_id,
        com_type=notif.com_type,
        title=notif.title,
        body=notif.body,
        target_route=notif.target_route,
        is_read=notif.is_read,
        is_dismissed=notif.is_dismissed,
        created_at=_format_iso_utc(notif.created_at),
    )


def get_notification_service(request: Request) -> NotificationService:
    """Resolve `NotificationService` from FastAPI application state."""
    return cast(NotificationService, request.app.state.notification_service)


ServiceDep = Annotated[NotificationService, Depends(get_notification_service)]

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse, tags=["health"])
async def healthz() -> HealthResponse:
    """Liveness probe."""
    return HealthResponse(status="ok", service=SERVICE_NAME)


@router.get("/readyz", response_model=HealthResponse, tags=["health"])
async def readyz(service: ServiceDep) -> HealthResponse:
    """Readiness probe checking DB-006 connectivity."""
    ready = await service.check_ready()
    if not ready:
        raise DomainError(
            "SERVICE_NOT_READY",
            "Notification database is unavailable.",
            status_code=503,
        )
    return HealthResponse(status="ready", service=SERVICE_NAME)


@router.get("/metrics", tags=["observability"])
async def metrics() -> Response:
    """Prometheus scrape endpoint."""
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.post("/internal/events", response_model=EventIngestResponseDTO, tags=["internal"])
async def receive_internal_event(
    body: IncomingEventDTO,
    request: Request,
    service: ServiceDep,
) -> EventIngestResponseDTO:
    """UC-015: Consume OutboxEvent envelopes (EVT-001/003..007) or flat EVT-007 wipe payloads."""
    state_cid = getattr(request.state, "correlation_id", None)
    correlation_id = body.correlation_id or (
        state_cid if isinstance(state_cid, str) and state_cid else body.event_id
    )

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

    result = await service.ingest_event(
        event_id=body.event_id,
        event_type=event_type,
        correlation_id=correlation_id,
        payload=payload,
    )
    return EventIngestResponseDTO(
        status=result.status,
        event_id=result.event_id,
        notification_id=result.notification_id,
        reason=result.reason,
    )


@router.get("/v1/notifications", response_model=NotificationListResponseDTO, tags=["notifications"])
async def list_notifications(
    service: ServiceDep,
    unread_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    cursor: Annotated[str | None, Query()] = None,
) -> NotificationListResponseDTO:
    """API-013: List active notifications with unread count and cursor pagination."""
    page = await service.list_notifications(
        unread_only=unread_only,
        limit=limit,
        cursor=cursor,
    )
    return NotificationListResponseDTO(
        unread_count=page.unread_count,
        items=[_to_notification_dto(item) for item in page.items],
        next_cursor=page.next_cursor,
    )


@router.patch(
    "/v1/notifications/{notification_id}/dismiss",
    response_model=NotificationDTO,
    tags=["notifications"],
)
async def dismiss_notification(
    notification_id: str,
    service: ServiceDep,
) -> NotificationDTO:
    """API-013: Dismiss a single notification."""
    dismissed = await service.dismiss_notification(notification_id)
    return _to_notification_dto(dismissed)


@router.post(
    "/v1/notifications/read-all",
    response_model=ReadAllResponseDTO,
    tags=["notifications"],
)
async def mark_all_notifications_read(service: ServiceDep) -> ReadAllResponseDTO:
    """API-013: Mark all active unread notifications as read."""
    marked_read = await service.mark_all_read()
    return ReadAllResponseDTO(marked_read=marked_read)
