"""Pure domain rules for COM-001..COM-005 copy, deep links, and frequency-cap throttling."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from services.notification.domain.entities import (
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_FETCH_COMPLETED,
    EVENT_INTEGRATION_ISSUE,
    EVENT_SILENT_FOLLOWUP_DUE,
    Notification,
    NotificationDedupWindow,
    NotificationDraft,
)

MAX_TITLE_LENGTH = 160
MAX_BODY_LENGTH = 500
COM005_QUIET_WINDOW_DAYS = 14


def normalize_utc(dt: datetime) -> datetime:
    """Ensure a datetime is timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def truncate_text(text: str, max_length: int) -> str:
    """Strip whitespace and truncate text cleanly to `max_length`."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_length:
        return cleaned
    if max_length <= 3:
        return cleaned[:max_length]
    return f"{cleaned[: max_length - 3].rstrip()}..."


def _require_str(payload: Mapping[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid required string field '{field}'.")
    return value.strip()


def _optional_str(payload: Mapping[str, Any], field: str) -> str | None:
    value = payload.get(field)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _require_non_negative_int(payload: Mapping[str, Any], field: str) -> int:
    value = payload.get(field)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Missing or invalid non-negative integer field '{field}'.")
    return value


def _build_com001(payload: Mapping[str, Any]) -> NotificationDraft:
    run_id = _require_str(payload, "run_id")
    new_unique_count = _require_non_negative_int(payload, "new_unique_count")
    below_target_20 = bool(payload.get("below_target_20", False))
    raw_failed = payload.get("failed_sources", [])
    failed_sources = [str(src).strip() for src in raw_failed if str(src).strip()]

    noun = "opening" if new_unique_count == 1 else "openings"
    title = truncate_text(f"{new_unique_count} new {noun} found", MAX_TITLE_LENGTH)

    parts = [f"Job fetch finished with {new_unique_count} new unique {noun} added to your feed."]
    if below_target_20:
        parts.append("Fewer than 20 matches were found for your current preferences.")
    if failed_sources:
        parts.append(f"Some sources failed to load: {', '.join(failed_sources)}.")

    return NotificationDraft(
        com_type="COM-001",
        title=title,
        body=truncate_text(" ".join(parts), MAX_BODY_LENGTH),
        target_route="/feed",
        dedup_key=f"COM-001:{run_id}",
        window_expires_at=None,
        batch_mergeable=False,
    )


def _build_com002(payload: Mapping[str, Any], correlation_id: str) -> NotificationDraft:
    app_id = _require_str(payload, "tracked_application_id")
    new_status = _require_str(payload, "new_status")
    subject = _require_str(payload, "subject")
    company = _optional_str(payload, "company")
    role_title = _optional_str(payload, "role_title")
    old_status = _optional_str(payload, "old_status")
    run_key = _optional_str(payload, "run_id") or correlation_id

    if company and role_title:
        title = f"{company} ({role_title}) moved to {new_status}"
    elif company:
        title = f"{company} application updated: {new_status}"
    else:
        title = f"Application status updated: {new_status}"

    transition = f"{old_status} -> {new_status}" if old_status else new_status
    body_prefix = f"{company} — {role_title}: " if company and role_title else ""
    body = f'{body_prefix}Status updated to {transition} from email "{subject}".'

    return NotificationDraft(
        com_type="COM-002",
        title=truncate_text(title, MAX_TITLE_LENGTH),
        body=truncate_text(body, MAX_BODY_LENGTH),
        target_route=f"/tracker/{app_id}",
        dedup_key=f"COM-002:{run_key}",
        window_expires_at=None,
        batch_mergeable=True,
    )


def _build_com003(payload: Mapping[str, Any]) -> NotificationDraft:
    email_event_id = _require_str(payload, "email_event_id")
    sender = _require_str(payload, "sender")
    subject = _require_str(payload, "subject")
    candidate_company = _require_str(payload, "candidate_company")

    title = truncate_text(
        f"Ambiguous email needs review: {candidate_company}",
        MAX_TITLE_LENGTH,
    )
    body = truncate_text(
        f'Email from {sender} ("{subject}") matched {candidate_company}. '
        "Assign it to the right tracked role or dismiss.",
        MAX_BODY_LENGTH,
    )
    return NotificationDraft(
        com_type="COM-003",
        title=title,
        body=body,
        target_route=f"/tracker?ambiguous={email_event_id}",
        dedup_key=f"COM-003:{email_event_id}",
        window_expires_at=None,
        batch_mergeable=False,
    )


def _build_com004(payload: Mapping[str, Any], correlation_id: str) -> NotificationDraft:
    component = _require_str(payload, "component")
    target_name = _require_str(payload, "target_name")
    reason = _require_str(payload, "reason")
    action_route = _optional_str(payload, "action_route") or "/settings"
    run_key = _optional_str(payload, "run_id") or correlation_id

    title = truncate_text(f"Connection issue: {target_name}", MAX_TITLE_LENGTH)
    body = truncate_text(
        f"{component} ({target_name}) needs attention: {reason}",
        MAX_BODY_LENGTH,
    )
    return NotificationDraft(
        com_type="COM-004",
        title=title,
        body=body,
        target_route=action_route,
        dedup_key=f"COM-004:{component}:{target_name}:{run_key}",
        window_expires_at=None,
        batch_mergeable=False,
    )


def _build_com005(payload: Mapping[str, Any], now: datetime) -> NotificationDraft:
    app_id = _require_str(payload, "tracked_application_id")
    company = _require_str(payload, "company")
    role_title = _require_str(payload, "role_title")
    days_silent = _require_non_negative_int(payload, "days_silent")

    title = truncate_text(
        f"Follow-up reminder: {company} — {role_title}",
        MAX_TITLE_LENGTH,
    )
    body = truncate_text(
        f"No updates on your {role_title} application at {company} for {days_silent} days. "
        "Open the tracker to mark followed-up or dismiss.",
        MAX_BODY_LENGTH,
    )
    expires_at = normalize_utc(now) + timedelta(days=COM005_QUIET_WINDOW_DAYS)
    return NotificationDraft(
        com_type="COM-005",
        title=title,
        body=body,
        target_route=f"/tracker/{app_id}",
        dedup_key=f"COM-005:{app_id}",
        window_expires_at=expires_at,
        batch_mergeable=False,
    )


def build_notification_draft(
    event_type: str,
    correlation_id: str,
    payload: Mapping[str, Any],
    now: datetime,
) -> NotificationDraft:
    """Map a supported domain event to its COM-001..COM-005 notification draft."""
    if event_type == EVENT_FETCH_COMPLETED:
        return _build_com001(payload)
    if event_type == EVENT_EMAIL_STATUS_DETECTED:
        return _build_com002(payload, correlation_id)
    if event_type == EVENT_EMAIL_AMBIGUOUS_FLAGGED:
        return _build_com003(payload)
    if event_type == EVENT_INTEGRATION_ISSUE:
        return _build_com004(payload, correlation_id)
    if event_type == EVENT_SILENT_FOLLOWUP_DUE:
        return _build_com005(payload, now)
    raise ValueError(f"Unsupported notification event_type '{event_type}'.")


def is_dedup_window_active(
    window: NotificationDedupWindow,
    now: datetime,
    existing_notification: Notification | None,
) -> bool:
    """Return True if the frequency-cap window blocks creating a new notification."""
    if window.com_type == "COM-003":
        return existing_notification is not None and not existing_notification.is_dismissed

    if window.com_type == "COM-005":
        if window.window_expires_at is None:
            return True
        return normalize_utc(now) < normalize_utc(window.window_expires_at)

    if window.com_type in ("COM-001", "COM-004"):
        return True

    if window.com_type == "COM-002":
        return existing_notification is not None and not existing_notification.is_dismissed

    return False


def merge_com002_notification(
    existing: Notification,
    incoming: NotificationDraft,
    new_batch_count: int,
) -> Notification:
    """Merge an additional COM-002 email update into an active batched notification."""
    title = truncate_text(
        f"{new_batch_count} application updates from email",
        MAX_TITLE_LENGTH,
    )
    combined_body = truncate_text(
        f"{existing.body} | {incoming.body}",
        MAX_BODY_LENGTH,
    )
    return Notification(
        id=existing.id,
        source_event_id=existing.source_event_id,
        com_type=existing.com_type,
        title=title,
        body=combined_body,
        target_route="/tracker",
        is_read=False,
        is_dismissed=False,
        created_at=existing.created_at,
    )
