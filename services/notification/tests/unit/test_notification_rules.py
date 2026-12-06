"""Unit tests for SVC-006 domain rules (COM-001..COM-005), UC-015, and UC-016."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError

from services.notification.application.config import NotificationSettings
from services.notification.application.use_cases import NotificationService
from services.notification.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_FETCH_COMPLETED,
    EVENT_INTEGRATION_ISSUE,
    EVENT_SILENT_FOLLOWUP_DUE,
    Notification,
    NotificationDedupWindow,
    NotificationPage,
    ProcessedEvent,
)
from services.notification.domain.rules import (
    MAX_BODY_LENGTH,
    MAX_TITLE_LENGTH,
    build_notification_draft,
    is_dedup_window_active,
    normalize_utc,
    truncate_text,
)

FROZEN_NOW = datetime(2026, 3, 10, 9, 0, 0, tzinfo=UTC)


class InMemoryNotificationRepository:
    """In-memory test double for `NotificationRepository` port."""

    def __init__(self) -> None:
        self.notifications: dict[str, Notification] = {}
        self.dedup_windows: dict[str, NotificationDedupWindow] = {}
        self.processed_events: dict[str, ProcessedEvent] = {}
        self.wipe_count: int = 0

    async def ping(self) -> bool:
        return True

    async def is_event_processed(self, event_id: str) -> bool:
        return event_id in self.processed_events

    async def get_by_source_event_id(self, source_event_id: str) -> Notification | None:
        for notif in self.notifications.values():
            if notif.source_event_id == source_event_id:
                return notif
        return None

    async def get_notification(self, notification_id: str) -> Notification | None:
        return self.notifications.get(notification_id)

    async def get_dedup_window(self, dedup_key: str) -> NotificationDedupWindow | None:
        return self.dedup_windows.get(dedup_key)

    async def create_notification_with_dedup(
        self,
        notification: Notification,
        dedup_window: NotificationDedupWindow,
        processed_event: ProcessedEvent,
    ) -> Notification:
        self.notifications[notification.id] = notification
        self.dedup_windows[dedup_window.dedup_key] = dedup_window
        self.processed_events[processed_event.event_id] = processed_event
        return notification

    async def update_notification_and_record_event(
        self,
        notification: Notification,
        dedup_key: str,
        new_batch_count: int,
        processed_event: ProcessedEvent,
    ) -> Notification:
        self.notifications[notification.id] = notification
        existing_win = self.dedup_windows.get(dedup_key)
        if existing_win is not None:
            self.dedup_windows[dedup_key] = NotificationDedupWindow(
                dedup_key=existing_win.dedup_key,
                com_type=existing_win.com_type,
                notification_id=existing_win.notification_id,
                window_expires_at=existing_win.window_expires_at,
                created_at=existing_win.created_at,
                batch_count=new_batch_count,
            )
        self.processed_events[processed_event.event_id] = processed_event
        return notification

    async def record_processed_event(self, processed_event: ProcessedEvent) -> None:
        self.processed_events[processed_event.event_id] = processed_event

    async def list_notifications(
        self,
        *,
        unread_only: bool = False,
        limit: int = 30,
        cursor: str | None = None,
    ) -> NotificationPage:
        active = sorted(
            (n for n in self.notifications.values() if not n.is_dismissed),
            key=lambda n: (n.created_at, n.id),
            reverse=True,
        )
        unread_count = sum(1 for n in active if not n.is_read)
        filtered = [n for n in active if not n.is_read] if unread_only else active
        offset = int(cursor) if cursor is not None else 0
        page = filtered[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(filtered) else None
        return NotificationPage(
            unread_count=unread_count,
            items=tuple(page),
            next_cursor=next_cursor,
        )

    async def dismiss_notification(self, notification_id: str) -> Notification | None:
        existing = self.notifications.get(notification_id)
        if existing is None:
            return None
        updated = Notification(
            id=existing.id,
            source_event_id=existing.source_event_id,
            com_type=existing.com_type,
            title=existing.title,
            body=existing.body,
            target_route=existing.target_route,
            is_read=True,
            is_dismissed=True,
            created_at=existing.created_at,
        )
        self.notifications[notification_id] = updated
        return updated

    async def mark_all_read(self) -> int:
        count = 0
        for nid, notif in list(self.notifications.items()):
            if not notif.is_dismissed and not notif.is_read:
                self.notifications[nid] = Notification(
                    id=notif.id,
                    source_event_id=notif.source_event_id,
                    com_type=notif.com_type,
                    title=notif.title,
                    body=notif.body,
                    target_route=notif.target_route,
                    is_read=True,
                    is_dismissed=notif.is_dismissed,
                    created_at=notif.created_at,
                )
                count += 1
        return count

    async def prune_expired(self, cutoff: datetime) -> int:
        expired_ids = [
            nid for nid, notif in self.notifications.items() if notif.created_at < cutoff
        ]
        for nid in expired_ids:
            del self.notifications[nid]
        expired_windows = [
            key for key, win in self.dedup_windows.items() if win.created_at < cutoff
        ]
        for key in expired_windows:
            del self.dedup_windows[key]
        return len(expired_ids)

    async def wipe_all(self) -> None:
        self.notifications.clear()
        self.dedup_windows.clear()
        self.processed_events.clear()
        self.wipe_count += 1


async def test_FR009_AC1_in_product_notifications_and_deep_links(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-009.AC1: Every COM type stores an in-product alert with deep link and zero network I/O."""

    def _forbid_network(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("SVC-006 must never make outbound network calls")

    monkeypatch.setattr(socket, "create_connection", _forbid_network)
    monkeypatch.setattr(httpx.AsyncClient, "send", _forbid_network)

    repo = InMemoryNotificationRepository()
    clock = FrozenClock(FROZEN_NOW)
    svc = NotificationService(repo, clock)

    events: list[tuple[str, str, dict[str, Any], str, str]] = [
        (
            "evt-com1-1",
            EVENT_FETCH_COMPLETED,
            {
                "run_id": "run-1",
                "new_unique_count": 24,
                "below_target_20": False,
                "failed_sources": [],
            },
            "COM-001",
            "/feed",
        ),
        (
            "evt-com2-1",
            EVENT_EMAIL_STATUS_DETECTED,
            {
                "tracked_application_id": "app-111",
                "new_status": "Interview",
                "email_date": "2026-03-10T08:00:00Z",
                "subject": "Interview invite for Backend Engineer",
                "snippet": "We would like to schedule a technical round.",
                "manual": False,
                "company": "Flipkart",
                "role_title": "Senior SWE",
                "old_status": "Applied",
            },
            "COM-002",
            "/tracker/app-111",
        ),
        (
            "evt-com3-1",
            EVENT_EMAIL_AMBIGUOUS_FLAGGED,
            {
                "email_event_id": "email-222",
                "sender": "recruiting@zepto.com",
                "subject": "Update on your Zepto application",
                "candidate_company": "Zepto",
                "candidate_app_ids": ["app-a", "app-b"],
            },
            "COM-003",
            "/tracker?ambiguous=email-222",
        ),
        (
            "evt-com4-1",
            EVENT_INTEGRATION_ISSUE,
            {
                "component": "discovery-service",
                "target_name": "Razorpay Careers",
                "reason": "HTTP 403 from career portal",
                "action_route": "/settings/sources",
            },
            "COM-004",
            "/settings/sources",
        ),
        (
            "evt-com5-1",
            EVENT_SILENT_FOLLOWUP_DUE,
            {
                "tracked_application_id": "app-555",
                "company": "Swiggy",
                "role_title": "Staff Engineer",
                "days_silent": 14,
            },
            "COM-005",
            "/tracker/app-555",
        ),
    ]

    for idx, (event_id, event_type, payload, expected_com, expected_route) in enumerate(events):
        result = await svc.ingest_event(
            event_id=event_id,
            event_type=event_type,
            correlation_id=f"corr-{idx}",
            payload=payload,
        )
        assert result.status == "created"
        assert result.notification_id is not None
        notif = repo.notifications[result.notification_id]
        assert notif.com_type == expected_com
        assert notif.target_route == expected_route
        assert notif.target_route.startswith("/")
        assert 0 < len(notif.title) <= MAX_TITLE_LENGTH
        assert 0 < len(notif.body) <= MAX_BODY_LENGTH
        assert notif.is_read is False
        assert notif.is_dismissed is False

    page = await svc.list_notifications()
    assert page.unread_count == 5
    assert len(page.items) == 5


async def test_COM001_to_COM005_frequency_limits_and_idempotency() -> None:
    """COM-001..COM-005: Enforces all 5 PRD frequency caps and duplicate event_id idempotency."""
    repo = InMemoryNotificationRepository()
    clock = FrozenClock(FROZEN_NOW)
    svc = NotificationService(repo, clock)

    # --- COM-001: Once per run_id; count + below-20 + failed-sources notices ---
    com1_first = await svc.ingest_event(
        event_id="evt-c1-a",
        event_type=EVENT_FETCH_COMPLETED,
        correlation_id="corr-c1",
        payload={
            "run_id": "run-alpha",
            "new_unique_count": 1,
            "below_target_20": True,
            "failed_sources": ["Greenhouse", "Lever"],
        },
    )
    assert com1_first.status == "created"
    assert com1_first.notification_id is not None
    com1_notif = repo.notifications[com1_first.notification_id]
    assert "1 new opening found" in com1_notif.title
    assert "Fewer than 20 matches" in com1_notif.body
    assert "Greenhouse, Lever" in com1_notif.body

    # Duplicate event_id returns duplicate idempotently
    com1_dup = await svc.ingest_event(
        event_id="evt-c1-a",
        event_type=EVENT_FETCH_COMPLETED,
        correlation_id="corr-c1",
        payload={
            "run_id": "run-alpha",
            "new_unique_count": 1,
            "below_target_20": True,
            "failed_sources": ["Greenhouse", "Lever"],
        },
    )
    assert com1_dup.status == "duplicate"
    assert com1_dup.notification_id == com1_first.notification_id

    # Second distinct event_id for same run_id is suppressed
    com1_sup = await svc.ingest_event(
        event_id="evt-c1-b",
        event_type=EVENT_FETCH_COMPLETED,
        correlation_id="corr-c1",
        payload={
            "run_id": "run-alpha",
            "new_unique_count": 12,
            "below_target_20": True,
            "failed_sources": [],
        },
    )
    assert com1_sup.status == "suppressed"
    assert com1_sup.notification_id == com1_first.notification_id

    # Replaying the suppressed event_id returns duplicate via processed_events
    com1_sup_replay = await svc.ingest_event(
        event_id="evt-c1-b",
        event_type=EVENT_FETCH_COMPLETED,
        correlation_id="corr-c1",
        payload={
            "run_id": "run-alpha",
            "new_unique_count": 12,
            "below_target_20": True,
            "failed_sources": [],
        },
    )
    assert com1_sup_replay.status == "duplicate"
    assert com1_sup_replay.notification_id is None

    # --- COM-002: Batches multiple status updates in the same email check run ---
    com2_first = await svc.ingest_event(
        event_id="evt-c2-a",
        event_type=EVENT_EMAIL_STATUS_DETECTED,
        correlation_id="email-run-1",
        payload={
            "tracked_application_id": "app-1",
            "new_status": "UnderReview",
            "email_date": "2026-03-10T08:00:00Z",
            "subject": "Application received",
            "snippet": "Thanks for applying.",
            "manual": False,
            "company": "PhonePe",
        },
    )
    assert com2_first.status == "created"
    assert com2_first.notification_id is not None
    assert "PhonePe" in repo.notifications[com2_first.notification_id].title

    com2_second = await svc.ingest_event(
        event_id="evt-c2-b",
        event_type=EVENT_EMAIL_STATUS_DETECTED,
        correlation_id="email-run-1",
        payload={
            "tracked_application_id": "app-2",
            "new_status": "Offer",
            "email_date": "2026-03-10T08:05:00Z",
            "subject": "Offer letter",
            "snippet": "Congratulations!",
            "manual": False,
        },
    )
    assert com2_second.status == "batched"
    assert com2_second.notification_id == com2_first.notification_id
    batched = repo.notifications[com2_first.notification_id]
    assert batched.title == "2 application updates from email"
    assert batched.target_route == "/tracker"
    assert "UnderReview" in batched.body
    assert "Offer" in batched.body

    # --- COM-003: Once per email_event_id until dismissed ---
    com3_first = await svc.ingest_event(
        event_id="evt-c3-a",
        event_type=EVENT_EMAIL_AMBIGUOUS_FLAGGED,
        correlation_id="corr-c3",
        payload={
            "email_event_id": "em-ambig-1",
            "sender": "hr@zepto.com",
            "subject": "Your application",
            "candidate_company": "Zepto",
            "candidate_app_ids": ["app-z1", "app-z2"],
        },
    )
    assert com3_first.status == "created"
    assert com3_first.notification_id is not None

    com3_sup = await svc.ingest_event(
        event_id="evt-c3-b",
        event_type=EVENT_EMAIL_AMBIGUOUS_FLAGGED,
        correlation_id="corr-c3-2",
        payload={
            "email_event_id": "em-ambig-1",
            "sender": "hr@zepto.com",
            "subject": "Your application",
            "candidate_company": "Zepto",
            "candidate_app_ids": ["app-z1", "app-z2"],
        },
    )
    assert com3_sup.status == "suppressed"

    # Dismissing allows a new alert if re-flagged later
    await svc.dismiss_notification(com3_first.notification_id)
    com3_after_dismiss = await svc.ingest_event(
        event_id="evt-c3-c",
        event_type=EVENT_EMAIL_AMBIGUOUS_FLAGGED,
        correlation_id="corr-c3-3",
        payload={
            "email_event_id": "em-ambig-1",
            "sender": "hr@zepto.com",
            "subject": "Your application",
            "candidate_company": "Zepto",
            "candidate_app_ids": ["app-z1", "app-z2"],
        },
    )
    assert com3_after_dismiss.status == "created"
    assert com3_after_dismiss.notification_id != com3_first.notification_id

    # --- COM-004: Once per affected source/connection per failed run ---
    com4_first = await svc.ingest_event(
        event_id="evt-c4-a",
        event_type=EVENT_INTEGRATION_ISSUE,
        correlation_id="fail-run-1",
        payload={
            "component": "email-sync",
            "target_name": "Gmail IMAP",
            "reason": "App password expired",
            "action_route": "",
        },
    )
    assert com4_first.status == "created"
    assert com4_first.notification_id is not None
    assert repo.notifications[com4_first.notification_id].target_route == "/settings"

    com4_sup = await svc.ingest_event(
        event_id="evt-c4-b",
        event_type=EVENT_INTEGRATION_ISSUE,
        correlation_id="fail-run-1",
        payload={
            "component": "email-sync",
            "target_name": "Gmail IMAP",
            "reason": "App password expired",
            "action_route": "/settings/email",
        },
    )
    assert com4_sup.status == "suppressed"

    com4_other_run = await svc.ingest_event(
        event_id="evt-c4-c",
        event_type=EVENT_INTEGRATION_ISSUE,
        correlation_id="fail-run-2",
        payload={
            "component": "email-sync",
            "target_name": "Gmail IMAP",
            "reason": "App password expired",
            "action_route": "/settings/email",
        },
    )
    assert com4_other_run.status == "created"

    # --- COM-005: At most once per tracked_application_id per 14-day quiet window ---
    com5_first = await svc.ingest_event(
        event_id="evt-c5-a",
        event_type=EVENT_SILENT_FOLLOWUP_DUE,
        correlation_id="corr-c5-1",
        payload={
            "tracked_application_id": "app-silent-1",
            "company": "Meesho",
            "role_title": "Backend Engineer",
            "days_silent": 14,
        },
    )
    assert com5_first.status == "created"

    # Advance 13 days 23 hours: still within 14-day quiet window -> suppressed
    clock.advance(days=13, hours=23)
    com5_sup = await svc.ingest_event(
        event_id="evt-c5-b",
        event_type=EVENT_SILENT_FOLLOWUP_DUE,
        correlation_id="corr-c5-2",
        payload={
            "tracked_application_id": "app-silent-1",
            "company": "Meesho",
            "role_title": "Backend Engineer",
            "days_silent": 27,
        },
    )
    assert com5_sup.status == "suppressed"

    # Advance past 14 days -> allowed again
    clock.advance(hours=1)
    com5_allowed = await svc.ingest_event(
        event_id="evt-c5-c",
        event_type=EVENT_SILENT_FOLLOWUP_DUE,
        correlation_id="corr-c5-3",
        payload={
            "tracked_application_id": "app-silent-1",
            "company": "Meesho",
            "role_title": "Backend Engineer",
            "days_silent": 28,
        },
    )
    assert com5_allowed.status == "created"
    assert com5_allowed.notification_id != com5_first.notification_id


async def test_retention_pruning_and_uc016_edge_cases() -> None:
    """Retention >90d pruned, <=90d kept; UC-016 empty, unread_only, read-all, dismiss 404."""
    repo = InMemoryNotificationRepository()
    clock = FrozenClock(FROZEN_NOW)
    svc = NotificationService(repo, clock, retention_days=90)

    assert await svc.check_ready() is True

    # Empty state
    empty_page = await svc.list_notifications()
    assert empty_page.unread_count == 0
    assert empty_page.items == ()
    assert empty_page.next_cursor is None

    # Invalid limit raises 422
    with pytest.raises(DomainError) as limit_err:
        await svc.list_notifications(limit=0)
    assert limit_err.value.code == "INVALID_LIMIT"
    assert limit_err.value.status_code == 422

    with pytest.raises(DomainError) as limit_high_err:
        await svc.list_notifications(limit=101)
    assert limit_high_err.value.code == "INVALID_LIMIT"

    # Dismiss unknown ID raises 404 NOTIFICATION_NOT_FOUND
    with pytest.raises(DomainError) as not_found_err:
        await svc.dismiss_notification("01950000-0000-7000-8000-000000000099")
    assert not_found_err.value.code == "NOTIFICATION_NOT_FOUND"
    assert not_found_err.value.status_code == 404

    # Seed old notification at day 0
    old_res = await svc.ingest_event(
        event_id="evt-old",
        event_type=EVENT_FETCH_COMPLETED,
        correlation_id="corr-old",
        payload={
            "run_id": "run-old",
            "new_unique_count": 5,
            "below_target_20": True,
            "failed_sources": [],
        },
    )
    assert old_res.notification_id is not None

    # Advance 1 day, seed a second notification (will be exactly 90 days old at prune time)
    clock.advance(days=1)
    kept_res = await svc.ingest_event(
        event_id="evt-kept",
        event_type=EVENT_FETCH_COMPLETED,
        correlation_id="corr-kept",
        payload={
            "run_id": "run-kept",
            "new_unique_count": 20,
            "below_target_20": False,
            "failed_sources": [],
        },
    )
    assert kept_res.notification_id is not None

    # Advance 90 days from kept_res (91 days from old_res)
    clock.advance(days=90)
    pruned = await svc.prune_expired()
    assert pruned == 1
    assert old_res.notification_id not in repo.notifications
    assert kept_res.notification_id in repo.notifications

    # Mark all read + unread_only filter
    unread_before = await svc.list_notifications(unread_only=True)
    assert unread_before.unread_count == 1
    assert len(unread_before.items) == 1

    marked = await svc.mark_all_read()
    assert marked == 1
    unread_after = await svc.list_notifications(unread_only=True)
    assert unread_after.unread_count == 0
    assert len(unread_after.items) == 0

    all_after = await svc.list_notifications(unread_only=False)
    assert len(all_after.items) == 1
    assert all_after.items[0].is_read is True

    # EVT-007 wipes everything
    wipe_res = await svc.ingest_event(
        event_id="evt-wipe-1",
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id="corr-wipe",
        payload={"requested_at": "2026-06-09T09:00:00Z"},
    )
    assert wipe_res.status == "wiped"
    assert repo.wipe_count == 1
    assert len(repo.notifications) == 0


async def test_unsupported_and_invalid_events_and_domain_helpers() -> None:
    """Unsupported event_type is ignored; malformed payloads raise 422; helper edge cases pass."""
    repo = InMemoryNotificationRepository()
    clock = FrozenClock(FROZEN_NOW)
    svc = NotificationService(repo, clock)

    ignored = await svc.ingest_event(
        event_id="evt-unknown-1",
        event_type="discovery.job_approved.v1",
        correlation_id="corr-u1",
        payload={"job_listing_id": "j1"},
    )
    assert ignored.status == "ignored"
    assert await repo.is_event_processed("evt-unknown-1") is True

    with pytest.raises(DomainError) as bad_payload:
        await svc.ingest_event(
            event_id="evt-bad-1",
            event_type=EVENT_FETCH_COMPLETED,
            correlation_id="corr-b1",
            payload={"run_id": "", "new_unique_count": -1},
        )
    assert bad_payload.value.code == "INVALID_EVENT_PAYLOAD"
    assert bad_payload.value.status_code == 422

    with pytest.raises(DomainError) as bad_int:
        await svc.ingest_event(
            event_id="evt-bad-2",
            event_type=EVENT_FETCH_COMPLETED,
            correlation_id="corr-b2",
            payload={"run_id": "r1", "new_unique_count": True},
        )
    assert bad_int.value.code == "INVALID_EVENT_PAYLOAD"

    # Domain helper edge cases
    naive = datetime(2026, 3, 10, 9, 0, 0)
    assert normalize_utc(naive).tzinfo == UTC
    assert truncate_text("   hello   world  ", 20) == "hello world"
    assert truncate_text("abcdef", 3) == "abc"
    assert truncate_text("abcdefghij", 8) == "abcde..."

    with pytest.raises(ValueError, match="Unsupported"):
        build_notification_draft("unknown.event.v1", "c1", {}, FROZEN_NOW)

    # is_dedup_window_active when COM-005 has window_expires_at=None
    win_no_exp = NotificationDedupWindow(
        dedup_key="COM-005:app-x",
        com_type="COM-005",
        notification_id="n1",
        window_expires_at=None,
        created_at=FROZEN_NOW,
    )
    assert is_dedup_window_active(win_no_exp, FROZEN_NOW, None) is True

    # NotificationSettings defaults
    settings = NotificationSettings()
    assert settings.notification_host == "127.0.0.1"
    assert settings.notification_port == 8006
    assert settings.notification_retention_days == 90
    assert settings.parsed_cors_origins() == ("http://127.0.0.1:3000",)
