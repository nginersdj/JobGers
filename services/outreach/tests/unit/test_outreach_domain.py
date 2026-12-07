"""Unit tests for SVC-007 domain rules and OutreachService (FR-010, BR-001, BR-007, UC-017..018)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any

import pytest
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7

from contracts.fakes.profile_fake import create_seeded_resume_bullets
from contracts.ports.protocols import ProviderCapabilities, PublicContact, StructuredResult
from services.outreach.application.config import OutreachSettings
from services.outreach.application.use_cases import OutreachService
from services.outreach.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    HiringManagerContact,
    MasterBulletSnapshot,
    OutreachDraft,
    TrackedApplicationSnapshot,
)
from services.outreach.domain.rules import (
    build_fallback_outreach_template,
    cap_public_contacts,
    validate_draft_message,
    verify_outreach_truthfulness,
)

FROZEN_NOW = datetime(2026, 5, 10, 9, 30, 0, tzinfo=UTC)


class _InMemoryOutreachRepo:
    """In-memory OutreachRepository double for pure unit tests."""

    def __init__(self) -> None:
        self.drafts: dict[str, OutreachDraft] = {}
        self.idempotency: dict[str, OutreachDraft] = {}
        self.processed_events: dict[str, str] = {}
        self.ping_calls = 0

    async def ping(self) -> bool:
        self.ping_calls += 1
        return True

    async def create_draft(
        self,
        draft: OutreachDraft,
        *,
        idempotency_key: str | None = None,
    ) -> OutreachDraft:
        self.drafts[draft.id] = draft
        if idempotency_key is not None:
            self.idempotency[idempotency_key] = draft
        return draft

    async def get_draft(self, draft_id: str) -> OutreachDraft | None:
        return self.drafts.get(draft_id)

    async def get_idempotent_draft(self, idempotency_key: str) -> OutreachDraft | None:
        return self.idempotency.get(idempotency_key)

    async def update_draft(self, draft: OutreachDraft) -> OutreachDraft:
        self.drafts[draft.id] = draft
        return draft

    async def delete_draft(self, draft_id: str) -> bool:
        return self.drafts.pop(draft_id, None) is not None

    async def has_processed_event(self, event_id: str) -> bool:
        return event_id in self.processed_events

    async def mark_event_processed(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None:
        del processed_at
        self.processed_events[event_id] = event_type

    async def clear_all(self) -> None:
        self.drafts.clear()
        self.idempotency.clear()


class _StubContactFinder:
    def __init__(
        self,
        contacts: Sequence[PublicContact] = (),
        *,
        raise_error: Exception | None = None,
    ) -> None:
        self.contacts = list(contacts)
        self.raise_error = raise_error
        self.calls: list[tuple[str, str, str]] = []

    async def find_hiring_managers(
        self,
        company: str,
        role: str,
        location: str,
    ) -> list[PublicContact]:
        self.calls.append((company, role, location))
        if self.raise_error is not None:
            raise self.raise_error
        return list(self.contacts)


class _StubLLMProvider:
    def __init__(
        self,
        *,
        draft_message: str,
        cited_bullet_ids: list[str],
        raise_error: Exception | None = None,
    ) -> None:
        self._draft_message = draft_message
        self._cited_bullet_ids = list(cited_bullet_ids)
        self._raise_error = raise_error
        self.calls: list[dict[str, Any]] = []

    @property
    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            max_context_tokens=8192,
            supports_json_schema=True,
            cost_per_1k_input_usd=0.0,
            cost_per_1k_output_usd=0.0,
            requests_per_minute=600,
        )

    async def generate_structured(
        self,
        task: str,
        schema: Mapping[str, Any],
        input_data: Mapping[str, Any],
        model_override: str | None = None,
    ) -> StructuredResult:
        self.calls.append(
            {
                "task": task,
                "schema": dict(schema),
                "input_data": dict(input_data),
                "model_override": model_override,
            }
        )
        if self._raise_error is not None:
            raise self._raise_error
        return StructuredResult(
            provider="fake",
            model="deterministic-v1",
            data={
                "draft_message": self._draft_message,
                "cited_bullet_ids": self._cited_bullet_ids,
            },
        )


class _StubProfileClient:
    def __init__(self, bullets: Sequence[MasterBulletSnapshot] = ()) -> None:
        self.bullets = list(bullets)
        self.calls = 0

    async def get_master_bullets(
        self,
        correlation_id: str | None = None,
    ) -> list[MasterBulletSnapshot]:
        del correlation_id
        self.calls += 1
        return list(self.bullets)


class _StubTrackerClient:
    def __init__(self, apps: Mapping[str, TrackedApplicationSnapshot] | None = None) -> None:
        self.apps: dict[str, TrackedApplicationSnapshot] = dict(apps or {})
        self.logged_outreach: list[dict[str, Any]] = []

    async def get_application(
        self,
        tracked_application_id: str,
        correlation_id: str | None = None,
    ) -> TrackedApplicationSnapshot | None:
        del correlation_id
        return self.apps.get(tracked_application_id)

    async def log_manual_outreach_sent(
        self,
        tracked_application_id: str,
        sent_at: datetime,
        contacts: Sequence[HiringManagerContact],
        existing_notes: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        self.logged_outreach.append(
            {
                "tracked_application_id": tracked_application_id,
                "sent_at": sent_at,
                "contacts": list(contacts),
                "existing_notes": existing_notes,
                "correlation_id": correlation_id,
            }
        )


def _seeded_bullet_snapshots() -> list[MasterBulletSnapshot]:
    return [
        MasterBulletSnapshot(
            id=b.id,
            org_or_title=b.org_or_title,
            content_text=b.content_text,
            skills_tags=tuple(b.skills_tags),
        )
        for b in create_seeded_resume_bullets()
    ]


def _make_service(
    *,
    feature_enabled: bool = True,
    apps: Mapping[str, TrackedApplicationSnapshot] | None = None,
    bullets: Sequence[MasterBulletSnapshot] | None = None,
    contacts: Sequence[PublicContact] = (),
    contact_error: Exception | None = None,
    llm_draft: str = (
        "Hi Ananya Rao, I applied for the Senior Backend Engineer role at PhonePe. "
        "At Flipkart, I led a 6-engineer checkout reliability squad delivering UPI intent "
        "flows for 14M daily orders. "
        "I also cut checkout p99 latency from 420ms to 145ms using Redis caching. "
        "I would welcome a brief conversation if your team is hiring."
    ),
    llm_cited_ids: list[str] | None = None,
    llm_error: Exception | None = None,
    discover_metrics: list[bool] | None = None,
) -> tuple[
    OutreachService,
    _InMemoryOutreachRepo,
    FrozenClock,
    _StubContactFinder,
    _StubLLMProvider,
    _StubProfileClient,
    _StubTrackerClient,
]:
    repo = _InMemoryOutreachRepo()
    clock = FrozenClock(FROZEN_NOW)
    resolved_bullets = list(bullets) if bullets is not None else _seeded_bullet_snapshots()
    cited = llm_cited_ids if llm_cited_ids is not None else [b.id for b in resolved_bullets[:2]]
    contact_finder = _StubContactFinder(contacts, raise_error=contact_error)
    llm_provider = _StubLLMProvider(
        draft_message=llm_draft,
        cited_bullet_ids=cited,
        raise_error=llm_error,
    )
    profile_client = _StubProfileClient(resolved_bullets)
    tracker_client = _StubTrackerClient(apps)
    service = OutreachService(
        repo=repo,
        clock=clock,
        contact_finder=contact_finder,
        llm_provider=llm_provider,
        profile_client=profile_client,
        tracker_client=tracker_client,
        feature_enabled=feature_enabled,
        on_discover_completed=discover_metrics.append if discover_metrics is not None else None,
    )
    return service, repo, clock, contact_finder, llm_provider, profile_client, tracker_client


# ---------------------------------------------------------------------------
# BR-007: PhonePe Worked Example & Strict Manual-Send-Only Invariant
# ---------------------------------------------------------------------------


async def test_BR007_phonepe_worked_example_manual_send_only() -> None:
    """BR-007, FR-010.AC1, UC-017/UC-018: PhonePe 2 contacts + 4-sentence draft + manual send."""
    app_id = new_uuid7()
    phonepe_app = TrackedApplicationSnapshot(
        id=app_id,
        company="PhonePe",
        role_title="Senior Backend Engineer",
        notes="Applied via careers portal",
    )
    phonepe_contacts = [
        PublicContact(
            name="Ananya Rao",
            title="Engineering Manager, Payments Platform at PhonePe",
            profile_url="https://www.linkedin.com/in/ananya-rao-phonepe",
        ),
        PublicContact(
            name="Vikram Mehta",
            title="Senior Engineering Manager, Core UPI at PhonePe",
            profile_url="https://www.linkedin.com/in/vikram-mehta-phonepe",
        ),
    ]
    metrics_events: list[bool] = []
    service, repo, clock, finder, llm, profile, tracker = _make_service(
        apps={app_id: phonepe_app},
        contacts=phonepe_contacts,
        discover_metrics=metrics_events,
    )

    draft = await service.discover_outreach(
        tracked_application_id=app_id,
        correlation_id=new_uuid7(),
    )

    assert draft.tracked_application_id == app_id
    assert len(draft.contacts) == 2
    assert draft.contacts[0].name == "Ananya Rao"
    assert draft.contacts[1].name == "Vikram Mehta"
    assert draft.sent_manually_at is None
    assert draft.created_at == FROZEN_NOW
    assert len([s for s in draft.draft_message.split(".") if s.strip()]) == 4
    assert "14M" in draft.draft_message
    assert finder.calls == [("PhonePe", "Senior Backend Engineer", "India")]
    assert profile.calls == 1
    assert len(llm.calls) == 1
    assert metrics_events == [True]
    assert tracker.logged_outreach == []

    # User edits sentence 2, copies manually outside Jobgers, and marks manually sent
    clock.advance(hours=2)
    edited_message = (
        "Hi Ananya Rao, I applied for the Senior Backend Engineer role at PhonePe. "
        "I previously led a 6-engineer UPI checkout squad handling 14M daily orders at Flipkart. "
        "I also cut checkout p99 latency from 420ms to 145ms using Redis caching. "
        "I would welcome a brief conversation if your team is hiring."
    )
    updated = await service.update_outreach(
        draft.id,
        draft_message=edited_message,
        mark_sent_manually=True,
        correlation_id=new_uuid7(),
    )

    assert updated.draft_message == edited_message
    assert updated.sent_manually_at == clock.now_utc()
    assert len(tracker.logged_outreach) == 1
    logged = tracker.logged_outreach[0]
    assert logged["tracked_application_id"] == app_id
    assert logged["sent_at"] == clock.now_utc()
    assert logged["existing_notes"] == "Applied via careers portal"
    assert len(logged["contacts"]) == 2

    # UC-018 discard deletes draft without mutating tracker
    await service.delete_outreach(draft.id)
    assert await repo.get_draft(draft.id) is None
    assert len(tracker.logged_outreach) == 1

    # BR-007 / NFR-007 structural check: zero automated send/SMTP/LinkedIn methods
    banned_tokens = ("auto_send", "send_email", "send_message", "smtp", "linkedin_write")
    service_methods = {name.lower() for name in dir(service) if not name.startswith("_")}
    for method_name in service_methods:
        for banned in banned_tokens:
            assert banned not in method_name, f"Forbidden auto-send method exposed: {method_name}"


# ---------------------------------------------------------------------------
# BR-001 / FR-010.AC1: Truthful Drafting Guard
# ---------------------------------------------------------------------------


async def test_FR010_AC1_truthful_draft_rejects_fabricated_claims() -> None:
    """BR-001, FR-010.AC1: Rejects fabricated bullet citations & unmapped numeric metrics."""
    bullets = _seeded_bullet_snapshots()[:2]

    # 1. Valid citation and matching numbers passes and deduplicates cited IDs
    verified = verify_outreach_truthfulness(
        bullets,
        "Led a 6-engineer squad for 14M daily orders and cut latency from 420ms to 145ms.",
        [bullets[0].id, bullets[1].id, bullets[0].id],
    )
    assert verified == (bullets[0].id, bullets[1].id)

    # 2. Empty cited_bullet_ids rejected when master bullets exist
    with pytest.raises(DomainError) as exc_empty_cite:
        verify_outreach_truthfulness(
            bullets,
            "I am interested in the backend engineering opening.",
            [],
        )
    assert exc_empty_cite.value.code == "BR001_TRUTHFULNESS_VIOLATION"
    assert exc_empty_cite.value.status_code == 422

    # 3. Unknown source bullet ID rejected
    with pytest.raises(DomainError) as exc_unknown_id:
        verify_outreach_truthfulness(
            bullets,
            "Led checkout engineering.",
            ["01950000-0000-7000-8000-999999999999"],
        )
    assert exc_unknown_id.value.code == "BR001_TRUTHFULNESS_VIOLATION"
    assert exc_unknown_id.value.status_code == 422

    # 4. Fabricated metric token (99% or 50M) not in cited master bullets rejected
    with pytest.raises(DomainError) as exc_fabricated_metric:
        verify_outreach_truthfulness(
            bullets,
            "I improved reliability by 99% across 50M daily transactions.",
            [bullets[0].id, bullets[1].id],
        )
    assert exc_fabricated_metric.value.code == "BR001_TRUTHFULNESS_VIOLATION"
    assert exc_fabricated_metric.value.status_code == 422

    # 5. End-to-end UC-017 falls back to real master-bullet template if LLM hallucinates
    app_id = new_uuid7()
    service, _repo, _clock, _finder, _llm, _profile, _tracker = _make_service(
        apps={
            app_id: TrackedApplicationSnapshot(
                id=app_id,
                company="PhonePe",
                role_title="Senior Backend Engineer",
            )
        },
        bullets=bullets,
        llm_draft="I grew revenue by 999% for 80M users.",
        llm_cited_ids=[bullets[0].id],
    )
    draft = await service.discover_outreach(tracked_application_id=app_id)
    assert "999%" not in draft.draft_message
    assert "80M" not in draft.draft_message
    assert "PhonePe" in draft.draft_message
    assert "14M" in draft.draft_message


# ---------------------------------------------------------------------------
# FR-010.AC2: Zero Contacts & Provider Timeout Fallback
# ---------------------------------------------------------------------------


async def test_FR010_AC2_zero_contacts_returns_editable_template() -> None:
    """FR-010.AC2, MET-005: Empty contact list or lookup error yields role-tailored template."""
    app_id = new_uuid7()
    app_snapshot = TrackedApplicationSnapshot(
        id=app_id,
        company="Zerodha",
        role_title="Platform Engineer",
    )

    # Case A: ContactFinder returns []
    metrics_empty: list[bool] = []
    service_empty, _repo_a, _clk_a, _f_a, _l_a, _p_a, _t_a = _make_service(
        apps={app_id: app_snapshot},
        contacts=[],
        llm_error=RuntimeError("Force template builder"),
        discover_metrics=metrics_empty,
    )
    draft_empty = await service_empty.discover_outreach(tracked_application_id=app_id)
    assert draft_empty.contacts == ()
    assert "Zerodha" in draft_empty.draft_message
    assert "Platform Engineer" in draft_empty.draft_message
    assert "Hiring Team" in draft_empty.draft_message
    assert 10 <= len(draft_empty.draft_message) <= 2000
    assert draft_empty.sent_manually_at is None
    assert metrics_empty == [False]

    # Case B: ContactFinder times out
    metrics_timeout: list[bool] = []
    service_timeout, _repo_b, _clk_b, _f_b, _l_b, _p_b, _t_b = _make_service(
        apps={app_id: app_snapshot},
        contact_error=TimeoutError("Search provider timed out"),
        llm_error=RuntimeError("Force template builder"),
        discover_metrics=metrics_timeout,
    )
    draft_timeout = await service_timeout.discover_outreach(tracked_application_id=app_id)
    assert draft_timeout.contacts == ()
    assert "Zerodha" in draft_timeout.draft_message
    assert "Platform Engineer" in draft_timeout.draft_message
    assert metrics_timeout == [False]

    # Case C: Empty master bullets skips LLM and still generates editable template
    service_no_bullets, _repo_c, _clk_c, _f_c, llm_c, _p_c, _t_c = _make_service(
        apps={app_id: app_snapshot},
        bullets=[],
        contacts=[],
    )
    draft_no_bullets = await service_no_bullets.discover_outreach(tracked_application_id=app_id)
    assert llm_c.calls == []
    assert "Zerodha" in draft_no_bullets.draft_message
    assert "Platform Engineer" in draft_no_bullets.draft_message


# ---------------------------------------------------------------------------
# Feature Flag Disabled + Domain Validation & Error Edge Cases
# ---------------------------------------------------------------------------


async def test_FEATURE_OUTREACH_disabled_guards_use_cases_but_allows_evt007() -> None:
    """API-014, EVT-007: Disabled flag raises 503 FEATURE_DISABLED; EVT-007 wipe still runs."""
    app_id = new_uuid7()
    service, repo, _clock, finder, llm, profile, _tracker = _make_service(
        feature_enabled=False,
        apps={app_id: TrackedApplicationSnapshot(id=app_id, company="Swiggy", role_title="SDE-2")},
    )
    # Seed a pre-existing draft in repo to prove API methods do not mutate or read it
    existing = OutreachDraft(
        id=new_uuid7(),
        tracked_application_id=app_id,
        contacts=(),
        draft_message="Existing stored outreach message for Swiggy.",
        sent_manually_at=None,
        created_at=FROZEN_NOW,
    )
    repo.drafts[existing.id] = existing

    with pytest.raises(DomainError) as exc_discover:
        await service.discover_outreach(tracked_application_id=app_id)
    assert exc_discover.value.code == "FEATURE_DISABLED"
    assert exc_discover.value.status_code == 503

    with pytest.raises(DomainError) as exc_get:
        await service.get_outreach(existing.id)
    assert exc_get.value.code == "FEATURE_DISABLED"
    assert exc_get.value.status_code == 503

    with pytest.raises(DomainError) as exc_patch:
        await service.update_outreach(existing.id, draft_message="Updated message text here.")
    assert exc_patch.value.code == "FEATURE_DISABLED"
    assert exc_patch.value.status_code == 503

    with pytest.raises(DomainError) as exc_delete:
        await service.delete_outreach(existing.id)
    assert exc_delete.value.code == "FEATURE_DISABLED"
    assert exc_delete.value.status_code == 503

    assert finder.calls == []
    assert llm.calls == []
    assert profile.calls == 0
    assert existing.id in repo.drafts

    # EVT-007 wipe still executes cleanly even when feature flag is disabled
    evt_id = new_uuid7()
    res1 = await service.handle_event(
        event_id=evt_id,
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id=new_uuid7(),
        payload={"requested_at": "2026-05-10T09:30:00Z"},
    )
    assert res1 == {"status": "wiped", "event_id": evt_id}
    assert repo.drafts == {}

    res2 = await service.handle_event(
        event_id=evt_id,
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id=new_uuid7(),
        payload={"requested_at": "2026-05-10T09:30:00Z"},
    )
    assert res2 == {"status": "duplicate", "event_id": evt_id}


async def test_FR010_domain_limits_idempotency_and_not_found() -> None:
    """FR-010, API-014: Contact cap (<=5), message bounds (10..2000), idempotency, 404s."""
    # cap_public_contacts caps at 5
    many_contacts = [
        HiringManagerContact(
            name=f"Manager {idx}",
            title="Engineering Manager",
            profile_url=f"https://www.linkedin.com/in/manager-{idx}",
        )
        for idx in range(8)
    ]
    assert len(cap_public_contacts(many_contacts)) == 5
    assert cap_public_contacts(many_contacts, max_contacts=0) == ()

    # validate_draft_message bounds
    assert validate_draft_message("  1234567890  ") == "1234567890"
    assert len(validate_draft_message("x" * 2000)) == 2000
    for invalid in ("short", "   ", "x" * 2001):
        with pytest.raises(DomainError) as exc_val:
            validate_draft_message(invalid)
        assert exc_val.value.code == "VALIDATION_ERROR"
        assert exc_val.value.status_code == 422

    # build_fallback_outreach_template truncates safely if bullet text is huge
    long_bullet = MasterBulletSnapshot(
        id=new_uuid7(),
        org_or_title="BigOrg",
        content_text="x" * 2500,
    )
    tmpl = build_fallback_outreach_template(
        company="Cred",
        role_title="Staff Engineer",
        contacts=(),
        master_bullets=[long_bullet],
    )
    assert 10 <= len(tmpl) <= 2000

    # Settings defaults (feature flag disabled by default, port 8007)
    settings = OutreachSettings()
    assert settings.feature_outreach_enabled is False
    assert settings.outreach_port == 8007
    assert settings.outreach_host == "127.0.0.1"

    # Service 404s & Idempotency-Key replay
    app_id = new_uuid7()
    service, _repo, _clock, finder, _llm, _profile, _tracker = _make_service(
        apps={app_id: TrackedApplicationSnapshot(id=app_id, company="Cred", role_title="SDE")},
        contacts=[
            PublicContact(
                name=f"Mgr {i}",
                title="EM",
                profile_url=f"https://www.linkedin.com/in/mgr-{i}",
            )
            for i in range(7)
        ],
    )

    with pytest.raises(DomainError) as exc_app_404:
        await service.discover_outreach(tracked_application_id=new_uuid7())
    assert exc_app_404.value.code == "APPLICATION_NOT_FOUND"
    assert exc_app_404.value.status_code == 404

    first = await service.discover_outreach(
        tracked_application_id=app_id,
        idempotency_key="idem-cred-1",
    )
    second = await service.discover_outreach(
        tracked_application_id=app_id,
        idempotency_key="idem-cred-1",
    )
    assert len(first.contacts) == 5
    assert second.id == first.id
    assert len(finder.calls) == 1

    for missing_call in (
        service.get_outreach(new_uuid7()),
        service.update_outreach(new_uuid7(), draft_message="Valid draft message text."),
        service.delete_outreach(new_uuid7()),
    ):
        with pytest.raises(DomainError) as exc_404:
            await missing_call
        assert exc_404.value.code == "OUTREACH_NOT_FOUND"
        assert exc_404.value.status_code == 404
