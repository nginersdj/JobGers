"""Unit tests for SVC-004 domain rules (BR-004, SM-004, FR-007, FR-011, UC-009..011)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.outbox import InMemoryEventBus, OutboxEvent

from services.tracker.application.use_cases import TrackerService
from services.tracker.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_SILENT_FOLLOWUP_DUE,
    ApplicationPage,
    ApplicationStatus,
    PackMetadataSnapshot,
    TrackedApplication,
    normalize_utc,
)
from services.tracker.domain.state_machines import (
    apply_email_status_event,
    transition_application_status,
)

FROZEN_NOW = datetime(2026, 4, 15, 10, 0, 0, tzinfo=UTC)


class _InMemoryTrackerRepo:
    """In-memory TrackerRepository double for pure unit tests."""

    def __init__(self) -> None:
        self.apps: dict[str, TrackedApplication] = {}
        self.idempotency: dict[str, TrackedApplication] = {}
        self.outbox: list[OutboxEvent] = []
        self.processed: dict[str, str] = {}

    async def ping(self) -> bool:
        return True

    async def get_idempotent_application(
        self,
        idempotency_key: str,
    ) -> TrackedApplication | None:
        return self.idempotency.get(idempotency_key)

    async def create_application(
        self,
        application: TrackedApplication,
        *,
        idempotency_key: str | None = None,
    ) -> TrackedApplication:
        self.apps[application.id] = application
        if idempotency_key is not None:
            self.idempotency[idempotency_key] = application
        return application

    async def get_application(self, app_id: str) -> TrackedApplication | None:
        return self.apps.get(app_id)

    async def list_applications(
        self,
        *,
        status: ApplicationStatus | None = None,
        q: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> ApplicationPage:
        items = list(self.apps.values())
        if status is not None:
            items = [a for a in items if a.status == status]
        if q is not None and q.strip():
            tokens = q.strip().lower().split()
            items = [
                a
                for a in items
                if all(
                    tok in f"{a.company} {a.role_title} {a.notes or ''}".lower() for tok in tokens
                )
            ]
        offset = int(cursor) if cursor is not None else 0
        page = items[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(items) else None
        return ApplicationPage(items=tuple(page), next_cursor=next_cursor)

    async def list_all_applications(
        self,
        *,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
    ) -> list[TrackedApplication]:
        items = list(self.apps.values())
        if from_date is not None:
            f_utc = normalize_utc(from_date)
            items = [a for a in items if normalize_utc(a.applied_at) >= f_utc]
        if to_date is not None:
            t_utc = normalize_utc(to_date)
            items = [a for a in items if normalize_utc(a.applied_at) <= t_utc]
        return items

    async def update_application(
        self,
        application: TrackedApplication,
    ) -> TrackedApplication:
        self.apps[application.id] = application
        return application

    async def delete_application(self, app_id: str) -> bool:
        return self.apps.pop(app_id, None) is not None

    async def save_outbox_event(self, event: OutboxEvent) -> None:
        self.outbox.append(event)

    async def is_event_processed(self, event_id: str) -> bool:
        return event_id in self.processed

    async def record_processed_event(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None:
        del processed_at
        self.processed[event_id] = event_type

    async def wipe_all(self) -> None:
        self.apps.clear()
        self.idempotency.clear()
        self.outbox.clear()


class _StubDiscoveryClient:
    def __init__(self) -> None:
        self.marked_job_ids: list[str] = []

    async def mark_job_applied(
        self,
        job_listing_id: str,
        correlation_id: str | None = None,
    ) -> None:
        del correlation_id
        self.marked_job_ids.append(job_listing_id)


class _StubPackClient:
    def __init__(self, packs: dict[str, PackMetadataSnapshot] | None = None) -> None:
        self.packs: dict[str, PackMetadataSnapshot] = dict(packs or {})
        self.requested_pack_ids: list[str] = []

    async def get_pack_metadata(
        self,
        pack_id: str,
        correlation_id: str | None = None,
    ) -> PackMetadataSnapshot | None:
        del correlation_id
        self.requested_pack_ids.append(pack_id)
        return self.packs.get(pack_id)


class _StubExporter:
    def export(self, applications: object, fmt: str) -> bytes:
        del applications
        return f"exported:{fmt}".encode()


def _make_service(
    *,
    now: datetime = FROZEN_NOW,
    packs: dict[str, PackMetadataSnapshot] | None = None,
    silent_days: int = 14,
) -> tuple[
    TrackerService,
    _InMemoryTrackerRepo,
    FrozenClock,
    _StubDiscoveryClient,
    _StubPackClient,
    InMemoryEventBus,
]:
    repo = _InMemoryTrackerRepo()
    clock = FrozenClock(now)
    discovery_client = _StubDiscoveryClient()
    pack_client = _StubPackClient(packs)
    event_bus = InMemoryEventBus()
    service = TrackerService(
        repo=repo,
        clock=clock,
        discovery_client=discovery_client,
        pack_client=pack_client,
        exporter=_StubExporter(),
        event_bus=event_bus,
        silent_days=silent_days,
    )
    return service, repo, clock, discovery_client, pack_client, event_bus


async def test_BR004_swiggy_two_roles_stored_independently() -> None:
    """BR-004, FR-007.AC1-AC2: Swiggy Data Engineer and Analytics Engineer remain isolated."""
    pack_de = new_uuid7()
    pack_ae = new_uuid7()
    job_de = new_uuid7()
    job_ae = new_uuid7()

    service, _repo, _clock, discovery_client, pack_client, _bus = _make_service(
        packs={
            pack_de: PackMetadataSnapshot(
                pack_id=pack_de,
                version_num=1,
                llm_provider_used="fake:deterministic",
                status="Exported",
            ),
            pack_ae: PackMetadataSnapshot(
                pack_id=pack_ae,
                version_num=2,
                llm_provider_used="fake:deterministic",
                status="Ready",
            ),
        }
    )

    # Explicit confirmation only: tracker starts empty until user logs Applied
    initial_page = await service.list_applications()
    assert initial_page.items == ()

    de_app = await service.create_application(
        company="Swiggy",
        role_title="Data Engineer",
        job_listing_id=job_de,
        application_pack_id=pack_de,
        job_url="https://careers.swiggy.com/jobs/de-1",
    )
    ae_app = await service.create_application(
        company="Swiggy",
        role_title="Analytics Engineer",
        job_listing_id=job_ae,
        application_pack_id=pack_ae,
        job_url="https://careers.swiggy.com/jobs/ae-2",
    )

    assert de_app.id != ae_app.id
    assert de_app.company == "Swiggy"
    assert ae_app.company == "Swiggy"
    assert de_app.role_title == "Data Engineer"
    assert ae_app.role_title == "Analytics Engineer"
    assert de_app.status == "Applied"
    assert ae_app.status == "Applied"
    assert de_app.application_pack_id == pack_de
    assert ae_app.application_pack_id == pack_ae
    assert discovery_client.marked_job_ids == [job_de, job_ae]
    assert pack_client.requested_pack_ids == [pack_de, pack_ae]

    # Updating Data Engineer must not mutate Analytics Engineer
    updated_de = await service.update_application(
        de_app.id,
        status="Interview",
        notes="Technical screen scheduled",
    )
    assert updated_de.status == "Interview"
    assert updated_de.notes == "Technical screen scheduled"
    assert len(updated_de.timeline) == 2

    all_apps = await service.list_applications(q="Swiggy")
    assert len(all_apps.items) == 2
    by_id = {item.id: item for item in all_apps.items}
    assert by_id[de_app.id].status == "Interview"
    assert by_id[de_app.id].notes == "Technical screen scheduled"
    assert by_id[ae_app.id].status == "Applied"
    assert by_id[ae_app.id].notes is None
    assert len(by_id[ae_app.id].timeline) == 1


async def test_SM004_out_of_order_email_does_not_regress_status() -> None:
    """SM-004, EVT-003: Out-of-order older email appends timeline note without regressing status."""
    service, repo, clock, _disc, _pack, _bus = _make_service()

    created = await service.create_application(
        company="Zepto",
        role_title="Backend Engineer",
    )
    clock.advance(days=2)
    interviewed = await service.update_application(created.id, status="Interview")
    assert interviewed.status == "Interview"
    interview_ts = interviewed.last_status_change_at

    # Older UnderReview email arrives late -> status must remain Interview, timeline gets note
    older_email_ts = (interview_ts - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    res_old = await service.handle_event(
        event_id=new_uuid7(),
        event_type=EVENT_EMAIL_STATUS_DETECTED,
        correlation_id=new_uuid7(),
        payload={
            "tracked_application_id": created.id,
            "new_status": "UnderReview",
            "email_date": older_email_ts,
            "subject": "Application received",
            "snippet": "Your application is under review.",
            "manual": False,
        },
    )
    assert res_old["status"] == "processed"

    after_old = await repo.get_application(created.id)
    assert after_old is not None
    assert after_old.status == "Interview"
    assert after_old.last_status_change_at == interview_ts
    assert after_old.timeline[-1].event == "EmailIgnored"
    assert "out-of-order" in after_old.timeline[-1].detail

    # Duplicate event_id is idempotent and does not append another timeline entry
    dup_evt_id = new_uuid7()
    forward_email_ts = (interview_ts + timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    first_offer = await service.handle_event(
        event_id=dup_evt_id,
        event_type=EVENT_EMAIL_STATUS_DETECTED,
        correlation_id=new_uuid7(),
        payload={
            "tracked_application_id": created.id,
            "new_status": "Offer",
            "email_date": forward_email_ts,
            "subject": "Offer letter from Zepto",
            "snippet": "Congratulations!",
            "manual": False,
        },
    )
    assert first_offer["status"] == "processed"
    dup_offer = await service.handle_event(
        event_id=dup_evt_id,
        event_type=EVENT_EMAIL_STATUS_DETECTED,
        correlation_id=new_uuid7(),
        payload={
            "tracked_application_id": created.id,
            "new_status": "Offer",
            "email_date": forward_email_ts,
            "subject": "Offer letter from Zepto",
            "snippet": "Congratulations!",
            "manual": False,
        },
    )
    assert dup_offer["status"] == "duplicate"

    after_offer = await repo.get_application(created.id)
    assert after_offer is not None
    assert after_offer.status == "Offer"
    assert len(after_offer.timeline) == 4

    # Terminal Offer ignores subsequent Rejected email even with newer timestamp
    later_ts = (interview_ts + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    updated_direct, changed = apply_email_status_event(
        after_offer,
        new_status="Rejected",
        email_date=datetime.fromisoformat(later_ts.replace("Z", "+00:00")),
        subject="Automated rejection",
        snippet="Position closed",
        manual=False,
    )
    assert changed is False
    assert updated_direct.status == "Offer"
    assert updated_direct.timeline[-1].event == "EmailIgnored"


async def test_SM004_manual_override_and_invalid_transition_409() -> None:
    """SM-004, API-009: Invalid regression raises 409 unless manual_override=True."""
    service, _repo, clock, _disc, _pack, _bus = _make_service()

    app = await service.create_application(company="Razorpay", role_title="Staff Engineer")
    clock.advance(days=1)
    app = await service.update_application(app.id, status="Interview")
    assert app.status == "Interview"

    # Regression without manual_override -> 409 INVALID_STATUS_TRANSITION
    with pytest.raises(DomainError) as exc_regress:
        await service.update_application(app.id, status="UnderReview")
    assert exc_regress.value.code == "INVALID_STATUS_TRANSITION"
    assert exc_regress.value.status_code == 409

    # Regressing via manual_override=True succeeds and records timeline override entry
    clock.advance(days=1)
    overridden = await service.update_application(
        app.id,
        status="UnderReview",
        manual_override=True,
    )
    assert overridden.status == "UnderReview"
    assert "Manual status override" in overridden.timeline[-1].detail

    # Non-terminal -> Withdrawn allowed without manual_override
    withdrawn = await service.update_application(app.id, status="Withdrawn")
    assert withdrawn.status == "Withdrawn"

    # Terminal state cannot transition without manual_override
    with pytest.raises(DomainError) as exc_terminal:
        await service.update_application(app.id, status="Offer")
    assert exc_terminal.value.code == "INVALID_STATUS_TRANSITION"
    assert exc_terminal.value.status_code == 409

    # Terminal state CAN transition with manual_override=True
    reopened = transition_application_status(
        withdrawn,
        "Interview",
        clock.now_utc(),
        manual_override=True,
        note="Recruiter reopened role",
    )
    assert reopened.status == "Interview"
    assert reopened.timeline[-1].detail == "Recruiter reopened role"

    # Missing application raises 404 APPLICATION_NOT_FOUND
    with pytest.raises(DomainError) as exc_404:
        await service.update_application(new_uuid7(), status="Interview")
    assert exc_404.value.code == "APPLICATION_NOT_FOUND"
    assert exc_404.value.status_code == 404


async def test_FR011_insights_threshold_and_14_day_silent() -> None:
    """FR-011.AC1-AC2, EVT-005: <5 threshold still returns silent list & emits EVT-005."""
    service, repo, clock, _disc, _pack, bus = _make_service(now=FROZEN_NOW, silent_days=14)

    # 1. Create 2 Applied roles at different timestamps (one 16 days ago, one 5 days ago)
    silent_app = await service.create_application(
        company="Cred",
        role_title="Platform Engineer",
        applied_at=FROZEN_NOW - timedelta(days=16),
    )
    # Simulate that last_status_change_at is also 16 days ago
    await repo.update_application(
        replace(silent_app, last_status_change_at=FROZEN_NOW - timedelta(days=16))
    )

    recent_app = await service.create_application(
        company="Meesho",
        role_title="Data Engineer",
        applied_at=FROZEN_NOW - timedelta(days=5),
    )
    await repo.update_application(
        replace(recent_app, last_status_change_at=FROZEN_NOW - timedelta(days=5))
    )

    under_threshold = await service.get_insights(correlation_id=new_uuid7())
    assert under_threshold.total_applications == 2
    assert under_threshold.min_threshold_met is False
    assert under_threshold.by_status == {"Applied": 2}
    assert under_threshold.response_rate_pct == 0.0
    assert len(under_threshold.silent_applications) == 1
    assert under_threshold.silent_applications[0].id == silent_app.id
    assert under_threshold.silent_applications[0].days_since_update == 16

    assert len(bus.published) == 1
    evt = bus.published[0]
    assert evt.event_type == EVENT_SILENT_FOLLOWUP_DUE
    assert evt.payload["tracked_application_id"] == silent_app.id
    assert evt.payload["days_silent"] == 16
    assert len(bus.dispatched) == 1

    # 2. Add 3 more applications with responses -> total 5 (>= 5 threshold met)
    for idx, target_status in enumerate(("UnderReview", "Interview", "Offer"), start=1):
        created = await service.create_application(
            company=f"Company-{idx}",
            role_title=f"Role-{idx}",
        )
        await service.update_application(created.id, status=target_status)

    # Advance clock by 14 days: UnderReview/Interview/Offer rows are now 14 days silent
    # and must STILL be excluded from silent_applications and EVT-005 (only Applied counts).
    clock.advance(days=14)
    at_threshold = await service.get_insights(correlation_id=new_uuid7())
    assert at_threshold.total_applications == 5
    assert at_threshold.min_threshold_met is True
    assert at_threshold.by_status == {
        "Applied": 2,
        "UnderReview": 1,
        "Interview": 1,
        "Offer": 1,
    }
    assert at_threshold.response_rate_pct == 60.0
    silent_days_by_id = {s.id: s.days_since_update for s in at_threshold.silent_applications}
    assert silent_days_by_id == {silent_app.id: 30, recent_app.id: 19}
    assert len(bus.published) == 3
    assert {e.payload["tracked_application_id"] for e in bus.published} == {
        silent_app.id,
        recent_app.id,
    }


async def test_FR007_UC009_manual_external_app_and_idempotency() -> None:
    """FR-007.AC1, UC-009, BR-004: Manual external apps, idempotency, validation, EVT-007."""
    service, repo, _clock, discovery_client, pack_client, _bus = _make_service()

    # Manual external application (job_listing_id=None, application_pack_id=None)
    manual_app = await service.create_application(
        company="Zerodha",
        role_title="Systems Programmer",
        job_url="https://zerodha.com/careers/systems",
        notes="Referred by alumni",
        idempotency_key="idem-zerodha-1",
    )
    assert manual_app.job_listing_id is None
    assert manual_app.application_pack_id is None
    assert manual_app.status == "Applied"
    assert discovery_client.marked_job_ids == []
    assert pack_client.requested_pack_ids == []

    # Idempotent replay returns exact existing record
    replayed = await service.create_application(
        company="Zerodha",
        role_title="Systems Programmer",
        idempotency_key="idem-zerodha-1",
    )
    assert replayed.id == manual_app.id
    assert len(repo.apps) == 1

    # Validation errors return 422 VALIDATION_ERROR
    with pytest.raises(DomainError) as exc_empty_company:
        await service.create_application(company="   ", role_title="Engineer")
    assert exc_empty_company.value.code == "VALIDATION_ERROR"
    assert exc_empty_company.value.status_code == 422

    with pytest.raises(DomainError) as exc_long_notes:
        await service.create_application(
            company="Acme",
            role_title="Engineer",
            notes="x" * 5001,
        )
    assert exc_long_notes.value.code == "VALIDATION_ERROR"
    assert exc_long_notes.value.status_code == 422

    # EVT-007 workspace clear wipes all records idempotently
    clear_evt_id = new_uuid7()
    wipe_res = await service.handle_event(
        event_id=clear_evt_id,
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id=new_uuid7(),
        payload={"requested_at": "2026-04-15T10:00:00Z"},
    )
    assert wipe_res["status"] == "wiped"
    assert len(repo.apps) == 0

    dup_wipe = await service.handle_event(
        event_id=clear_evt_id,
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id=new_uuid7(),
        payload={"requested_at": "2026-04-15T10:00:00Z"},
    )
    assert dup_wipe["status"] == "duplicate"
