"""State machine SM-004 for TrackedApplication status progression & out-of-order email guard."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from jobgers_shared.errors import DomainError

from services.tracker.domain.entities import (
    VALID_APPLICATION_STATUSES,
    ApplicationStatus,
    TimelineEntry,
    TrackedApplication,
    normalize_utc,
)

_STAGE_RANK: dict[ApplicationStatus, int] = {
    "Applied": 0,
    "UnderReview": 1,
    "Interview": 2,
    "Offer": 3,
    "Rejected": 3,
    "Withdrawn": 3,
}

TERMINAL_STATUSES: frozenset[ApplicationStatus] = frozenset(
    {
        "Offer",
        "Rejected",
        "Withdrawn",
    }
)


def transition_application_status(
    app: TrackedApplication,
    target_status: ApplicationStatus,
    now_utc: datetime,
    *,
    manual_override: bool = False,
    note: str | None = None,
) -> TrackedApplication:
    """Transition `TrackedApplication.status` per SM-004 or raise 409 INVALID_STATUS_TRANSITION."""
    if target_status not in VALID_APPLICATION_STATUSES:
        raise DomainError(
            "INVALID_STATUS_TRANSITION",
            f"Unsupported application status '{target_status}'.",
            status_code=409,
        )

    if target_status == app.status:
        return app

    now = normalize_utc(now_utc)
    if manual_override:
        detail = note or f"Manual status override from {app.status} to {target_status}"
        entry = TimelineEntry(timestamp=now, event=target_status, detail=detail)
        return replace(
            app,
            status=target_status,
            last_status_change_at=now,
            timeline=(*app.timeline, entry),
        )

    if app.status in TERMINAL_STATUSES:
        raise DomainError(
            "INVALID_STATUS_TRANSITION",
            f"Cannot transition from terminal status {app.status} without manual_override.",
            status_code=409,
        )

    if target_status != "Withdrawn" and _STAGE_RANK[target_status] <= _STAGE_RANK[app.status]:
        raise DomainError(
            "INVALID_STATUS_TRANSITION",
            (
                f"Cannot transition status from {app.status} to {target_status} "
                "without manual_override."
            ),
            status_code=409,
        )

    detail = note or f"Status updated from {app.status} to {target_status}"
    entry = TimelineEntry(timestamp=now, event=target_status, detail=detail)
    return replace(
        app,
        status=target_status,
        last_status_change_at=now,
        timeline=(*app.timeline, entry),
    )


def apply_email_status_event(
    app: TrackedApplication,
    *,
    new_status: ApplicationStatus,
    email_date: datetime,
    subject: str,
    snippet: str,
    manual: bool = False,
    now_utc: datetime | None = None,
) -> tuple[TrackedApplication, bool]:
    """Apply EVT-003 forward-only update while guarding against out-of-order regressions.

    Returns `(updated_application, status_changed)`.
    """
    if new_status not in VALID_APPLICATION_STATUSES:
        raise DomainError(
            "INVALID_EVENT_PAYLOAD",
            f"Unsupported email status '{new_status}'.",
            status_code=422,
        )

    email_ts = normalize_utc(email_date)
    last_ts = normalize_utc(app.last_status_change_at)
    entry_ts = normalize_utc(now_utc) if now_utc is not None else email_ts

    clean_subject = subject.strip()[:200] or "(no subject)"
    clean_snippet = snippet.strip()[:400]
    source_label = "manual email assignment" if manual else "email"

    is_out_of_order = email_ts < last_ts
    is_terminal = app.status in TERMINAL_STATUSES
    is_not_forward = _STAGE_RANK[new_status] <= _STAGE_RANK[app.status]

    if is_out_of_order or is_terminal or is_not_forward:
        reason = (
            "out-of-order older email"
            if is_out_of_order
            else f"non-forward or terminal state ({app.status} -> {new_status})"
        )
        detail = (
            f"Ignored {source_label} ({reason}; dated {email_ts.strftime('%Y-%m-%dT%H:%M:%SZ')}): "
            f"{clean_subject}"
        )
        if clean_snippet:
            detail = f"{detail} — {clean_snippet}"
        entry = TimelineEntry(timestamp=entry_ts, event="EmailIgnored", detail=detail)
        return replace(app, timeline=(*app.timeline, entry)), False

    detail = f"Updated to {new_status} via {source_label}: {clean_subject}"
    if clean_snippet:
        detail = f"{detail} — {clean_snippet}"
    entry = TimelineEntry(timestamp=email_ts, event=new_status, detail=detail)
    return (
        replace(
            app,
            status=new_status,
            last_status_change_at=email_ts,
            timeline=(*app.timeline, entry),
        ),
        True,
    )
