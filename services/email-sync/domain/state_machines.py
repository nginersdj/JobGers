"""State machines SM-005 (`EmailScanEvent.match_status`) & SM-006 (`EmailConnection.status`)."""

from __future__ import annotations

from dataclasses import replace

from jobgers_shared.errors import DomainError
from services.email_sync.domain.entities import (
    VALID_RESOLVE_ACTIONS,
    EmailConnection,
    EmailConnectionStatus,
    EmailMatchStatus,
    EmailScanEvent,
    ResolveAction,
)

ALLOWED_EMAIL_REVIEW_TRANSITIONS: dict[EmailMatchStatus | None, frozenset[EmailMatchStatus]] = {
    None: frozenset({"Ignored", "AutoMatched", "NeedsReview"}),
    "NeedsReview": frozenset({"ManuallyAssigned", "Dismissed"}),
    "Ignored": frozenset(),
    "AutoMatched": frozenset(),
    "ManuallyAssigned": frozenset(),
    "Dismissed": frozenset(),
}

ALLOWED_CONNECTION_TRANSITIONS: dict[
    EmailConnectionStatus | None, frozenset[EmailConnectionStatus]
] = {
    None: frozenset({"Connected"}),
    "Disconnected": frozenset({"Connected", "Disconnected"}),
    "Connected": frozenset({"Connected", "Expired", "Disconnected"}),
    "Expired": frozenset({"Connected", "Disconnected"}),
}


def validate_email_review_transition(
    current: EmailMatchStatus | None,
    target: EmailMatchStatus,
) -> None:
    """Validate an `SM-005` transition or raise `409 INVALID_EMAIL_REVIEW_TRANSITION`."""
    allowed = ALLOWED_EMAIL_REVIEW_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        current_label = current if current is not None else "<new>"
        raise DomainError(
            "INVALID_EMAIL_REVIEW_TRANSITION",
            f"Cannot transition EmailScanEvent from '{current_label}' to '{target}'.",
            status_code=409,
        )


def resolve_email_scan_event(
    event: EmailScanEvent,
    *,
    action: ResolveAction,
    tracked_application_id: str | None = None,
) -> EmailScanEvent:
    """Apply user `assign` or `dismiss` resolution to a `NeedsReview` scan event (`SM-005`)."""
    if action not in VALID_RESOLVE_ACTIONS:
        raise DomainError(
            "VALIDATION_ERROR",
            f"Unsupported resolve action '{action}'; expected 'assign' or 'dismiss'.",
            status_code=422,
        )

    target_status: EmailMatchStatus = "ManuallyAssigned" if action == "assign" else "Dismissed"
    validate_email_review_transition(event.match_status, target_status)

    if action == "assign":
        cleaned_app_id = (tracked_application_id or "").strip()
        if not cleaned_app_id:
            raise DomainError(
                "APPLICATION_ID_REQUIRED",
                "tracked_application_id is required when action is 'assign'.",
                status_code=422,
            )
        return replace(
            event,
            match_status="ManuallyAssigned",
            matched_application_id=cleaned_app_id,
        )

    return replace(event, match_status="Dismissed")


def validate_connection_transition(
    current: EmailConnectionStatus | None,
    target: EmailConnectionStatus,
) -> None:
    """Validate an `SM-006` transition or raise `409 INVALID_CONNECTION_TRANSITION`."""
    allowed = ALLOWED_CONNECTION_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        current_label = current if current is not None else "<new>"
        raise DomainError(
            "INVALID_CONNECTION_TRANSITION",
            f"Cannot transition EmailConnection from '{current_label}' to '{target}'.",
            status_code=409,
        )


def transition_connection_status(
    connection: EmailConnection,
    target: EmailConnectionStatus,
) -> EmailConnection:
    """Return updated `EmailConnection` after enforcing `SM-006`."""
    validate_connection_transition(connection.status, target)
    return replace(connection, status=target)
