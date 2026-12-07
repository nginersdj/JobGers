"""In-memory fake for SVC-005 (email-sync-service: API-011..API-012, SM-005, SM-006)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from pydantic import BaseModel, Field

AdapterType = Literal["imap", "gmail_oauth"]
EmailConnectionStatus = Literal["Connected", "Expired", "Disconnected"]
DetectedStatus = Literal["UnderReview", "Interview", "Offer", "Rejected"]
EmailMatchStatus = Literal[
    "Ignored",
    "AutoMatched",
    "NeedsReview",
    "ManuallyAssigned",
    "Dismissed",
]
ResolveAction = Literal["assign", "dismiss"]

CONFIDENCE_THRESHOLD = 0.85


def _utc_now_iso() -> str:
    return datetime.now(tz=UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class EmailConnection(BaseModel):
    """Read-only email connection metadata (DB-005; no secrets stored)."""

    id: str
    adapter_type: AdapterType = "imap"
    email_address: str
    imap_host: str | None = None
    status: EmailConnectionStatus = "Connected"
    last_checked_at: str | None = None


class IncomingEmailInput(BaseModel):
    """Input fixture representing a read-only fetched email header/snippet."""

    provider_message_id: str
    sender: str
    subject: str
    received_at: str
    snippet: str = Field(max_length=400)
    detected_status: DetectedStatus | None = None
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    candidate_company: str | None = None
    candidate_app_ids: list[str] = Field(default_factory=list)


class EmailScanEvent(BaseModel):
    """Processed email scan record (DB-005)."""

    id: str
    provider_message_id: str
    sender: str
    subject: str
    received_at: str
    snippet: str = Field(max_length=400)
    detected_status: DetectedStatus | None = None
    confidence_score: float = Field(default=0.0, ge=0.0, le=1.0)
    match_status: EmailMatchStatus
    matched_application_id: str | None = None
    candidate_company: str | None = None
    candidate_app_ids: list[str] = Field(default_factory=list)


class EmailCheckSummary(BaseModel):
    """Response DTO for API-011 POST /v1/email/check."""

    auto_updated: int
    ambiguous_flagged: int
    ignored: int


class PaginatedEmailEvents(BaseModel):
    """Paginated response DTO for API-012 GET /v1/email/ambiguous."""

    items: list[EmailScanEvent]
    next_cursor: str | None = None


class EmailSyncFake:
    """In-memory fake for SVC-005 (`API-011`..`API-012`, `SM-005`, `SM-006`)."""

    service_name: str = "email-sync-service"

    def __init__(self) -> None:
        self._disconnected_id: str = new_uuid7()
        self._connection: EmailConnection | None = None
        self._events: dict[str, EmailScanEvent] = {}
        self._seen_message_ids: set[str] = set()

    def _disconnected_dto(self) -> EmailConnection:
        return EmailConnection(
            id=self._disconnected_id,
            adapter_type="imap",
            email_address="",
            imap_host=None,
            status="Disconnected",
            last_checked_at=None,
        )

    def get_connection(self) -> EmailConnection:
        """Handle API-011 GET /v1/email/connection (returns Disconnected DTO if unconfigured)."""
        if self._connection is None:
            return self._disconnected_dto()
        return self._connection.model_copy(deep=True)

    def put_connection(
        self,
        *,
        adapter_type: AdapterType,
        email_address: str,
        imap_host: str | None = None,
    ) -> EmailConnection:
        """Handle API-011 PUT /v1/email/connection (SM-006 -> Connected)."""
        conn_id = self._connection.id if self._connection else new_uuid7()
        self._connection = EmailConnection(
            id=conn_id,
            adapter_type=adapter_type,
            email_address=email_address.strip(),
            imap_host=imap_host,
            status="Connected",
            last_checked_at=self._connection.last_checked_at if self._connection else None,
        )
        return self._connection.model_copy(deep=True)

    def mark_connection_expired(self) -> None:
        """Test helper to simulate expired IMAP/OAuth credentials (SM-006 -> Expired)."""
        if self._connection is not None:
            self._connection.status = "Expired"

    def delete_connection(self) -> EmailConnection:
        """Handle API-011 DELETE /v1/email/connection (SM-006 -> Disconnected)."""
        self._connection = None
        return self._disconnected_dto()

    def check_emails(
        self,
        *,
        incoming_messages: list[IncomingEmailInput] | None = None,
        simulate_auth_error: bool = False,
    ) -> EmailCheckSummary:
        """Handle API-011 POST /v1/email/check enforcing BR-006 and RFC 822 dedup."""
        if self._connection is None or self._connection.status == "Disconnected":
            raise DomainError(
                "EMAIL_PROVIDER_UNREACHABLE",
                "No read-only email connection is configured",
                503,
            )
        if simulate_auth_error or self._connection.status == "Expired":
            self._connection.status = "Expired"
            raise DomainError(
                "EMAIL_AUTH_EXPIRED",
                "Email credentials expired; please reconnect in Settings",
                401,
            )

        auto_updated = 0
        ambiguous_flagged = 0
        ignored = 0

        for msg in incoming_messages or []:
            if msg.provider_message_id in self._seen_message_ids:
                continue
            self._seen_message_ids.add(msg.provider_message_id)

            if not msg.candidate_app_ids and msg.candidate_company is None:
                match_status: EmailMatchStatus = "Ignored"
                matched_id: str | None = None
                ignored += 1
            elif (
                msg.confidence_score >= CONFIDENCE_THRESHOLD
                and len(msg.candidate_app_ids) == 1
                and msg.detected_status is not None
            ):
                match_status = "AutoMatched"
                matched_id = msg.candidate_app_ids[0]
                auto_updated += 1
            else:
                match_status = "NeedsReview"
                matched_id = None
                ambiguous_flagged += 1

            event = EmailScanEvent(
                id=new_uuid7(),
                provider_message_id=msg.provider_message_id,
                sender=msg.sender[:255],
                subject=msg.subject[:500],
                received_at=msg.received_at,
                snippet=msg.snippet[:400],
                detected_status=msg.detected_status,
                confidence_score=msg.confidence_score,
                match_status=match_status,
                matched_application_id=matched_id,
                candidate_company=msg.candidate_company,
                candidate_app_ids=list(msg.candidate_app_ids),
            )
            self._events[event.id] = event

        self._connection.last_checked_at = _utc_now_iso()
        return EmailCheckSummary(
            auto_updated=auto_updated,
            ambiguous_flagged=ambiguous_flagged,
            ignored=ignored,
        )

    def list_ambiguous(
        self,
        *,
        limit: int = 25,
        cursor: str | None = None,
    ) -> PaginatedEmailEvents:
        """Handle API-012 GET /v1/email/ambiguous."""
        items = [e for e in self._events.values() if e.match_status == "NeedsReview"]
        offset = int(cursor) if cursor is not None else 0
        page = items[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(items) else None
        return PaginatedEmailEvents(
            items=[e.model_copy(deep=True) for e in page],
            next_cursor=next_cursor,
        )

    def resolve_ambiguous(
        self,
        event_id: str,
        *,
        action: ResolveAction,
        tracked_application_id: str | None = None,
    ) -> EmailScanEvent:
        """Handle API-012 POST /v1/email/ambiguous/{id}/resolve enforcing SM-005."""
        event = self._events.get(event_id)
        if event is None:
            raise DomainError(
                "EMAIL_EVENT_NOT_FOUND",
                f"Email scan event {event_id} not found",
                404,
            )
        if event.match_status != "NeedsReview":
            raise DomainError(
                "INVALID_EMAIL_REVIEW_TRANSITION",
                f"Email scan event in status {event.match_status} cannot be resolved",
                409,
            )

        if action == "assign":
            if not tracked_application_id:
                raise DomainError(
                    "APPLICATION_ID_REQUIRED",
                    "tracked_application_id is required when action is 'assign'",
                    422,
                )
            event.match_status = "ManuallyAssigned"
            event.matched_application_id = tracked_application_id
        else:
            event.match_status = "Dismissed"
        return event.model_copy(deep=True)

    def clear_data(self) -> None:
        """Clear connection and email scan events (EVT-007)."""
        self._connection = None
        self._events.clear()
        self._seen_message_ids.clear()


InMemoryEmailSyncClient = EmailSyncFake
