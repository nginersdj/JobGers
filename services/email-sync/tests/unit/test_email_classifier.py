"""Unit tests for SVC-005 domain rules (BR-006, EC-003, FR-008.AC1-AC3, SM-005, SM-006)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import cast

import pytest
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.errors import DomainError
from jobgers_shared.ids import new_uuid7
from jobgers_shared.outbox import InMemoryEventBus, OutboxEvent
from services.email_sync.application.use_cases import EmailSyncService
from services.email_sync.domain.classifier import (
    LlmClassificationHint,
    classify_email_message,
)
from services.email_sync.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_INTEGRATION_ISSUE,
    MAX_SNIPPET_LENGTH,
    EmailConnection,
    EmailScanEvent,
    PaginatedEmailEvents,
    TrackedApplicationCandidate,
    normalize_utc,
    truncate_snippet,
)
from services.email_sync.domain.state_machines import (
    resolve_email_scan_event,
    transition_connection_status,
    validate_connection_transition,
    validate_email_review_transition,
)
from services.email_sync.ports.email_reader import (
    EmailAuthExpiredError,
    EmailProviderUnreachableError,
)

from contracts.fakes.tracker_fake import TrackerFake
from contracts.ports.protocols import EmailHeader, EmailSnippet

EML_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "eml"
FROZEN_NOW = datetime(2026, 4, 21, 12, 0, 0, tzinfo=UTC)


def _load_eml_tuple(filename: str) -> tuple[EmailHeader, EmailSnippet]:
    raw_bytes = (EML_FIXTURES_DIR / filename).read_bytes()
    msg = BytesParser(policy=policy.default).parsebytes(raw_bytes)
    msg_id = str(msg["Message-ID"] or f"<{filename}@fixture>").strip()
    sender = str(msg["From"] or "").strip()
    subject = str(msg["Subject"] or "").strip()
    date_hdr = str(msg["Date"] or "")
    received_at = normalize_utc(parsedate_to_datetime(date_hdr)) if date_hdr else FROZEN_NOW
    plain_part = msg.get_body(preferencelist=("plain",))
    body_text = plain_part.get_content() if plain_part is not None else str(msg.get_payload())
    snippet = truncate_snippet(str(body_text), MAX_SNIPPET_LENGTH)
    header = EmailHeader(
        provider_message_id=msg_id,
        sender=sender,
        subject=subject,
        received_at=received_at,
    )
    email_snippet = EmailSnippet(
        provider_message_id=msg_id,
        sender=sender,
        subject=subject,
        received_at=received_at,
        snippet=snippet,
    )
    return header, email_snippet


class _InMemoryEmailSyncRepo:
    """In-memory EmailSyncRepository double for pure unit tests."""

    def __init__(self) -> None:
        self.connection: EmailConnection | None = None
        self.events: dict[str, EmailScanEvent] = {}
        self.seen_message_ids: set[str] = set()
        self.outbox: list[OutboxEvent] = []
        self.processed: dict[str, str] = {}

    async def ping(self) -> bool:
        return True

    async def get_connection(self) -> EmailConnection | None:
        return self.connection

    async def save_connection(self, connection: EmailConnection) -> EmailConnection:
        self.connection = connection
        return connection

    async def delete_connection(self) -> EmailConnection | None:
        existing = self.connection
        self.connection = None
        return existing

    async def has_message_id(self, provider_message_id: str) -> bool:
        return provider_message_id in self.seen_message_ids

    async def save_scan_event(self, event: EmailScanEvent) -> EmailScanEvent:
        self.events[event.id] = event
        self.seen_message_ids.add(event.provider_message_id)
        return event

    async def get_scan_event(self, event_id: str) -> EmailScanEvent | None:
        return self.events.get(event_id)

    async def update_scan_event(self, event: EmailScanEvent) -> EmailScanEvent:
        self.events[event.id] = event
        return event

    async def list_ambiguous_events(
        self,
        *,
        limit: int = 25,
        cursor: str | None = None,
    ) -> PaginatedEmailEvents:
        needs_review = [e for e in self.events.values() if e.match_status == "NeedsReview"]
        offset = int(cursor) if cursor is not None else 0
        page = needs_review[offset : offset + limit]
        next_cursor = str(offset + limit) if offset + limit < len(needs_review) else None
        return PaginatedEmailEvents(items=tuple(page), next_cursor=next_cursor)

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
        self.connection = None
        self.events.clear()
        self.seen_message_ids.clear()
        self.outbox.clear()


class _StubEmailReader:
    """Configurable read-only EmailReader stub."""

    def __init__(
        self,
        messages: list[tuple[EmailHeader, EmailSnippet]] | None = None,
        *,
        connect_ok: bool = True,
        connect_error: Exception | None = None,
        list_error: Exception | None = None,
        snippet_error: Exception | None = None,
    ) -> None:
        self._headers = [h for h, _s in (messages or [])]
        self._snippets = {s.provider_message_id: s for _h, s in (messages or [])}
        self._connect_ok = connect_ok
        self._connect_error = connect_error
        self._list_error = list_error
        self._snippet_error = snippet_error

    async def test_connection(self) -> bool:
        if self._connect_error is not None:
            raise self._connect_error
        return self._connect_ok

    async def list_messages(self, since: datetime) -> list[EmailHeader]:
        if self._list_error is not None:
            raise self._list_error
        since_utc = normalize_utc(since)
        return [h for h in self._headers if normalize_utc(h.received_at) >= since_utc]

    async def get_snippet(self, msg_id: str) -> EmailSnippet:
        if self._snippet_error is not None:
            raise self._snippet_error
        return self._snippets[msg_id]


class _StubTrackerClient:
    """TrackerClient stub backed by TrackerFake so zero mutations can be proven."""

    def __init__(self, tracker: TrackerFake | None = None) -> None:
        self.tracker = tracker or TrackerFake()

    async def list_active_applications(
        self,
        *,
        correlation_id: str | None = None,
    ) -> list[TrackedApplicationCandidate]:
        del correlation_id
        page = self.tracker.list_applications(limit=100)
        return [
            TrackedApplicationCandidate(
                id=app.id,
                company=app.company,
                role_title=app.role_title,
                status=app.status,
            )
            for app in page.items
            if app.status not in {"Offer", "Rejected", "Withdrawn"}
        ]


class _StubLlmClassifier:
    def __init__(self, hint: LlmClassificationHint | None) -> None:
        self.hint = hint
        self.calls: int = 0

    async def classify_email(
        self,
        *,
        sender: str,
        subject: str,
        snippet: str,
        candidates: object,
    ) -> LlmClassificationHint | None:
        del sender, subject, snippet, candidates
        self.calls += 1
        return self.hint


# ---------------------------------------------------------------------------
# Required Tests (§7.1): FR-008.AC1, BR-006 / EC-003 (Zepto), FR-008.AC3
# ---------------------------------------------------------------------------


async def test_FR008_AC1_clear_acme_interview_auto_updates() -> None:
    """FR-008.AC1, SM-005: Clear Acme India Senior Engineer interview auto-updates + EVT-003."""
    acme_header, acme_snippet = _load_eml_tuple("acme_interview.eml")
    tracker = TrackerFake()
    acme_app = tracker.create_application(
        company="Acme India",
        role_title="Senior Engineer",
        now=FROZEN_NOW - timedelta(days=3),
    )
    other_app = tracker.create_application(
        company="Flipkart",
        role_title="Platform Engineer",
        now=FROZEN_NOW - timedelta(days=2),
    )

    # 1. Pure domain classifier verification
    decision = classify_email_message(
        sender=acme_snippet.sender,
        subject=acme_snippet.subject,
        snippet=acme_snippet.snippet,
        candidates=[
            TrackedApplicationCandidate(
                id=acme_app.id,
                company=acme_app.company,
                role_title=acme_app.role_title,
                status=acme_app.status,
            ),
            TrackedApplicationCandidate(
                id=other_app.id,
                company=other_app.company,
                role_title=other_app.role_title,
                status=other_app.status,
            ),
        ],
    )
    assert decision.match_status == "AutoMatched"
    assert decision.detected_status == "Interview"
    assert decision.confidence_score >= 0.85
    assert decision.matched_application_id == acme_app.id

    # 2. Application service orchestration + EVT-003 verification
    repo = _InMemoryEmailSyncRepo()
    bus = InMemoryEventBus()
    reader = _StubEmailReader([(acme_header, acme_snippet)])
    service = EmailSyncService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_StubTrackerClient(tracker),
        event_bus=bus,
        email_reader=reader,
    )
    await service.configure_connection(
        adapter_type="imap",
        email_address="candidate@example.com",
        imap_host="imap.gmail.com",
    )

    summary = await service.check_emails(correlation_id="01950000-0000-7000-8000-000000000901")
    assert summary.auto_updated == 1
    assert summary.ambiguous_flagged == 0
    assert summary.ignored == 0

    evt003 = [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]
    assert len(evt003) == 1
    payload = evt003[0].payload
    assert payload["tracked_application_id"] == acme_app.id
    assert payload["new_status"] == "Interview"
    assert payload["manual"] is False
    assert len(str(payload["snippet"])) <= MAX_SNIPPET_LENGTH

    # Duplicate scan of the same Message-ID must be ignored (no second EVT-003)
    second_summary = await service.check_emails(
        correlation_id="01950000-0000-7000-8000-000000000902"
    )
    assert second_summary.auto_updated == 0
    assert second_summary.ambiguous_flagged == 0
    assert second_summary.ignored == 0
    assert len([e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]) == 1


async def test_BR006_EC003_zepto_two_roles_flags_ambiguous_never_overwrites() -> None:
    """BR-006, EC-003, FR-008.AC2: Zepto 2-role email -> NeedsReview; resolve emits EVT-003."""
    zepto_header, zepto_snippet = _load_eml_tuple("zepto_ambiguous.eml")
    tracker = TrackerFake()
    zepto_be = tracker.create_application(
        company="Zepto",
        role_title="Backend Engineer",
        now=FROZEN_NOW - timedelta(days=5),
    )
    zepto_de = tracker.create_application(
        company="Zepto",
        role_title="Data Engineer",
        now=FROZEN_NOW - timedelta(days=4),
    )
    candidates = [
        TrackedApplicationCandidate(
            id=zepto_be.id,
            company=zepto_be.company,
            role_title=zepto_be.role_title,
            status=zepto_be.status,
        ),
        TrackedApplicationCandidate(
            id=zepto_de.id,
            company=zepto_de.company,
            role_title=zepto_de.role_title,
            status=zepto_de.status,
        ),
    ]

    # Even with an aggressive LLM hint, BR-006/EC-003 forbids auto-updating multi-role ambiguity
    decision = classify_email_message(
        sender=zepto_snippet.sender,
        subject=zepto_snippet.subject,
        snippet=zepto_snippet.snippet,
        candidates=candidates,
        llm_hint=LlmClassificationHint(
            detected_status="UnderReview",
            confidence_score=0.99,
            matched_application_id=zepto_be.id,
        ),
    )
    assert decision.match_status == "NeedsReview"
    assert decision.matched_application_id is None
    assert decision.candidate_company == "Zepto"
    assert set(decision.candidate_app_ids) == {zepto_be.id, zepto_de.id}

    # Add a second generic Zepto email to verify dismiss flow as well
    second_header = EmailHeader(
        provider_message_id="<zepto-ambiguous-002@mail.zeptonow.com>",
        sender="Zepto Careers <careers@zeptonow.com>",
        subject="Your Zepto application status",
        received_at=FROZEN_NOW - timedelta(hours=2),
    )
    second_snippet = EmailSnippet(
        provider_message_id=second_header.provider_message_id,
        sender=second_header.sender,
        subject=second_header.subject,
        received_at=second_header.received_at,
        snippet="Our hiring team at Zepto has an update on your application.",
    )

    repo = _InMemoryEmailSyncRepo()
    bus = InMemoryEventBus()
    service = EmailSyncService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_StubTrackerClient(tracker),
        event_bus=bus,
        email_reader=_StubEmailReader(
            [(zepto_header, zepto_snippet), (second_header, second_snippet)]
        ),
    )
    await service.configure_connection(
        adapter_type="imap",
        email_address="candidate@example.com",
        imap_host="imap.gmail.com",
    )

    summary = await service.check_emails()
    assert summary.auto_updated == 0
    assert summary.ambiguous_flagged == 2
    assert summary.ignored == 0

    # Zero EVT-003 emitted before manual user assignment; 2 EVT-004 emitted
    assert [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED] == []
    evt004 = [e for e in bus.published if e.event_type == EVENT_EMAIL_AMBIGUOUS_FLAGGED]
    assert len(evt004) == 2
    assert evt004[0].payload["candidate_company"] == "Zepto"
    assert set(cast(list[str], evt004[0].payload["candidate_app_ids"])) == {
        zepto_be.id,
        zepto_de.id,
    }

    # Both tracker records remain untouched in Applied
    assert tracker.get_application(zepto_be.id).status == "Applied"
    assert tracker.get_application(zepto_de.id).status == "Applied"

    # API-012 list ambiguous -> 2 NeedsReview items
    ambiguous = await service.list_ambiguous()
    assert len(ambiguous.items) == 2
    first_event = next(
        e for e in ambiguous.items if e.provider_message_id == zepto_header.provider_message_id
    )
    second_event = next(
        e for e in ambiguous.items if e.provider_message_id == second_header.provider_message_id
    )

    # API-012 resolve (assign) -> ManuallyAssigned + emits EVT-003 with manual=True
    assigned = await service.resolve_ambiguous(
        first_event.id,
        action="assign",
        tracked_application_id=zepto_de.id,
    )
    assert assigned.match_status == "ManuallyAssigned"
    assert assigned.matched_application_id == zepto_de.id

    evt003_after_assign = [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]
    assert len(evt003_after_assign) == 1
    assert evt003_after_assign[0].payload["tracked_application_id"] == zepto_de.id
    assert evt003_after_assign[0].payload["manual"] is True

    # API-012 resolve (dismiss) -> Dismissed + zero additional EVT-003
    dismissed = await service.resolve_ambiguous(second_event.id, action="dismiss")
    assert dismissed.match_status == "Dismissed"
    assert len([e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]) == 1

    # Queue is now empty
    assert (await service.list_ambiguous()).items == ()


async def test_FR008_AC3_expired_auth_leaves_tracker_untouched() -> None:
    """FR-008.AC3, SM-006: Auth error -> Expired, emits EVT-006, leaves tracker untouched."""
    tracker = TrackerFake()
    app_before = tracker.create_application(
        company="Swiggy",
        role_title="Data Engineer",
        now=FROZEN_NOW - timedelta(days=5),
    )
    snapshot_before = tracker.get_application(app_before.id).model_copy(deep=True)

    repo = _InMemoryEmailSyncRepo()
    bus = InMemoryEventBus()
    service = EmailSyncService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_StubTrackerClient(tracker),
        event_bus=bus,
        email_reader=_StubEmailReader(connect_ok=True),
    )
    conn = await service.configure_connection(
        adapter_type="imap",
        email_address="candidate@example.com",
        imap_host="imap.gmail.com",
    )
    assert conn.status == "Connected"

    # Simulate credential revocation / expiration before check_emails
    expired_service = EmailSyncService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_StubTrackerClient(tracker),
        event_bus=bus,
        email_reader=_StubEmailReader(
            list_error=EmailAuthExpiredError("IMAP authentication failed: invalid app password")
        ),
    )

    with pytest.raises(DomainError) as exc_info:
        await expired_service.check_emails(correlation_id="01950000-0000-7000-8000-000000000903")
    assert exc_info.value.code == "EMAIL_AUTH_EXPIRED"
    assert exc_info.value.status_code == 401

    updated_conn = await expired_service.get_connection()
    assert updated_conn.status == "Expired"

    evt006 = [e for e in bus.published if e.event_type == EVENT_INTEGRATION_ISSUE]
    assert len(evt006) == 1
    assert evt006[0].payload["component"] == "email-sync-service"
    assert evt006[0].payload["action_route"] == "/settings"

    # Zero EVT-003 / EVT-004 emitted and tracker records 100% untouched
    assert [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED] == []
    assert [e for e in bus.published if e.event_type == EVENT_EMAIL_AMBIGUOUS_FLAGGED] == []
    assert tracker.get_application(app_before.id) == snapshot_before

    # Calling check_emails again while Expired immediately raises 401 without modifying tracker
    with pytest.raises(DomainError) as second_exc:
        await expired_service.check_emails()
    assert second_exc.value.code == "EMAIL_AUTH_EXPIRED"
    assert second_exc.value.status_code == 401

    # Re-authorizing transitions Expired -> Connected (SM-006)
    reconnected = await service.configure_connection(
        adapter_type="imap",
        email_address="candidate@example.com",
        imap_host="imap.gmail.com",
    )
    assert reconnected.status == "Connected"


# ---------------------------------------------------------------------------
# Additional Domain Classifier, Snippet Cap, LLM Fallback & SM-005/006 Tests
# ---------------------------------------------------------------------------


def test_BR006_promotional_and_negated_offer_classified_safely() -> None:
    """BR-006, NFR-003: Promo -> Ignored; marketing -> Ignored; negated offer != Offer."""
    _promo_hdr, promo_snippet = _load_eml_tuple("promo_newsletter.eml")
    candidates = [
        TrackedApplicationCandidate(
            id=new_uuid7(),
            company="Zepto",
            role_title="Backend Engineer",
            status="Applied",
        )
    ]

    promo_decision = classify_email_message(
        sender=promo_snippet.sender,
        subject=promo_snippet.subject,
        snippet=promo_snippet.snippet,
        candidates=candidates,
    )
    assert promo_decision.match_status == "Ignored"
    assert promo_decision.detected_status is None

    # Promotional newsletter mentioning a tracked company without recruiting status stays Ignored
    marketing_decision = classify_email_message(
        sender="deals@zeptonow.com",
        subject="Zepto Weekend Flash Sale — 50% off groceries",
        snippet="Claim your promotional coupon before midnight. Unsubscribe anytime.",
        candidates=candidates,
    )
    assert marketing_decision.match_status == "Ignored"

    # Negated offer ("cannot extend an offer") must be Rejected, never Offer
    negated = classify_email_message(
        sender="careers@zeptonow.com",
        subject="Zepto Backend Engineer Application Update",
        snippet=(
            "Unfortunately we cannot extend an offer for the Backend Engineer role "
            "and decided not to move forward."
        ),
        candidates=candidates,
    )
    assert negated.detected_status == "Rejected"
    assert negated.match_status == "AutoMatched"


def test_BR006_multi_role_same_company_disambiguates_when_role_named() -> None:
    """BR-006: Two roles at Zepto auto-matches ONLY when the exact role name is clear."""
    be_id = new_uuid7()
    de_id = new_uuid7()
    candidates = [
        TrackedApplicationCandidate(
            id=be_id,
            company="Zepto",
            role_title="Backend Engineer",
            status="Applied",
        ),
        TrackedApplicationCandidate(
            id=de_id,
            company="Zepto",
            role_title="Data Engineer",
            status="Applied",
        ),
    ]

    decision = classify_email_message(
        sender="Zepto Recruiting <talent@zeptonow.com>",
        subject="Interview Invitation: Zepto — Backend Engineer",
        snippet=(
            "We would like to invite you to schedule your technical interview for Backend Engineer."
        ),
        candidates=candidates,
    )
    assert decision.match_status == "AutoMatched"
    assert decision.detected_status == "Interview"
    assert decision.matched_application_id == be_id
    assert decision.confidence_score >= 0.85


def test_NFR003_snippet_truncation_caps_at_400_chars() -> None:
    """NFR-003: truncate_snippet collapses whitespace and enforces <= 400-char limit."""
    long_text = ("word " * 120).strip()
    assert len(long_text) > MAX_SNIPPET_LENGTH
    capped = truncate_snippet(long_text, MAX_SNIPPET_LENGTH)
    assert len(capped) <= MAX_SNIPPET_LENGTH
    assert capped.endswith("...")


async def test_BR006_low_confidence_single_role_uses_optional_llm_or_flags_review() -> None:
    """BR-006: Confidence < 0.85 -> NeedsReview unless optional PORT-001 raises confidence."""
    app_id = new_uuid7()
    repo_no_llm = _InMemoryEmailSyncRepo()
    bus_no_llm = InMemoryEventBus()

    ambiguous_hdr = EmailHeader(
        provider_message_id="<razorpay-vague-001@mail.razorpay.com>",
        sender="hr@razorpay.com",
        subject="Following up from Razorpay",
        received_at=FROZEN_NOW,
    )
    ambiguous_snip = EmailSnippet(
        provider_message_id=ambiguous_hdr.provider_message_id,
        sender=ambiguous_hdr.sender,
        subject=ambiguous_hdr.subject,
        received_at=ambiguous_hdr.received_at,
        snippet="Hi, wanted to share a quick note regarding your profile with Razorpay.",
    )

    class _SingleCandidateTracker:
        async def list_active_applications(
            self,
            *,
            correlation_id: str | None = None,
        ) -> list[TrackedApplicationCandidate]:
            del correlation_id
            return [
                TrackedApplicationCandidate(
                    id=app_id,
                    company="Razorpay",
                    role_title="Staff Backend Engineer",
                    status="Applied",
                )
            ]

    svc_no_llm = EmailSyncService(
        repo=repo_no_llm,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_SingleCandidateTracker(),
        event_bus=bus_no_llm,
        email_reader=_StubEmailReader([(ambiguous_hdr, ambiguous_snip)]),
    )
    await svc_no_llm.configure_connection(
        adapter_type="imap",
        email_address="me@example.com",
        imap_host="imap.gmail.com",
    )
    res_no_llm = await svc_no_llm.check_emails()
    assert res_no_llm.ambiguous_flagged == 1
    assert res_no_llm.auto_updated == 0

    # With optional PORT-001 LLM hint providing high-confidence Interview for the single candidate
    repo_with_llm = _InMemoryEmailSyncRepo()
    bus_with_llm = InMemoryEventBus()
    llm_stub = _StubLlmClassifier(
        LlmClassificationHint(
            detected_status="Interview",
            confidence_score=0.92,
            matched_application_id=app_id,
        )
    )
    svc_with_llm = EmailSyncService(
        repo=repo_with_llm,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_SingleCandidateTracker(),
        event_bus=bus_with_llm,
        email_reader=_StubEmailReader([(ambiguous_hdr, ambiguous_snip)]),
        llm_classifier=llm_stub,
    )
    await svc_with_llm.configure_connection(
        adapter_type="imap",
        email_address="me@example.com",
        imap_host="imap.gmail.com",
    )
    res_with_llm = await svc_with_llm.check_emails()
    assert llm_stub.calls == 1
    assert res_with_llm.auto_updated == 1
    assert res_with_llm.ambiguous_flagged == 0


async def test_SM005_SM006_error_transitions_and_evt007_wipe() -> None:
    """SM-005, SM-006, UC-012, EVT-007: Illegal transitions -> 409/422/404/503; EVT-007 wipes DB."""
    # SM-005 terminal state transitions raise 409 INVALID_EMAIL_REVIEW_TRANSITION
    with pytest.raises(DomainError) as sm005_exc:
        validate_email_review_transition("AutoMatched", "NeedsReview")
    assert sm005_exc.value.code == "INVALID_EMAIL_REVIEW_TRANSITION"
    assert sm005_exc.value.status_code == 409

    needs_review_event = EmailScanEvent(
        id=new_uuid7(),
        provider_message_id="<msg-1@example.com>",
        sender="careers@zeptonow.com",
        subject="Update on your Zepto application",
        received_at=FROZEN_NOW,
        snippet="Reviewing profile.",
        detected_status="UnderReview",
        confidence_score=0.45,
        match_status="NeedsReview",
        matched_application_id=None,
    )
    with pytest.raises(DomainError) as missing_id_exc:
        resolve_email_scan_event(needs_review_event, action="assign", tracked_application_id=" ")
    assert missing_id_exc.value.code == "APPLICATION_ID_REQUIRED"
    assert missing_id_exc.value.status_code == 422

    # SM-006 Disconnected -> Expired is illegal (409 INVALID_CONNECTION_TRANSITION)
    disconnected = EmailConnection(
        id=new_uuid7(),
        adapter_type="imap",
        email_address="me@example.com",
        imap_host="imap.gmail.com",
        status="Disconnected",
        last_checked_at=None,
    )
    with pytest.raises(DomainError) as sm006_exc:
        transition_connection_status(disconnected, "Expired")
    assert sm006_exc.value.code == "INVALID_CONNECTION_TRANSITION"
    assert sm006_exc.value.status_code == 409
    validate_connection_transition("Expired", "Connected")

    # Service-level 503 when unconfigured, 404 on unknown event, disconnect, and EVT-007 wipe
    repo = _InMemoryEmailSyncRepo()
    bus = InMemoryEventBus()
    service = EmailSyncService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_StubTrackerClient(),
        event_bus=bus,
        email_reader=_StubEmailReader(),
    )
    assert (await service.get_connection()).status == "Disconnected"

    with pytest.raises(DomainError) as unconf_exc:
        await service.check_emails()
    assert unconf_exc.value.code == "EMAIL_PROVIDER_UNREACHABLE"
    assert unconf_exc.value.status_code == 503

    with pytest.raises(DomainError) as not_found_exc:
        await service.resolve_ambiguous(new_uuid7(), action="dismiss")
    assert not_found_exc.value.code == "EMAIL_EVENT_NOT_FOUND"
    assert not_found_exc.value.status_code == 404

    # Unreachable during configure_connection raises 503
    unreachable_svc = EmailSyncService(
        repo=repo,
        clock=FrozenClock(FROZEN_NOW),
        tracker_client=_StubTrackerClient(),
        event_bus=bus,
        email_reader=_StubEmailReader(
            connect_error=EmailProviderUnreachableError("Connection timed out")
        ),
    )
    with pytest.raises(DomainError) as conn_unreach_exc:
        await unreachable_svc.configure_connection(
            adapter_type="imap",
            email_address="me@example.com",
            imap_host="imap.gmail.com",
        )
    assert conn_unreach_exc.value.code == "EMAIL_PROVIDER_UNREACHABLE"
    assert conn_unreach_exc.value.status_code == 503

    # Connect, disconnect -> Disconnected, reconnect, then EVT-007 wipe
    await service.configure_connection(
        adapter_type="imap",
        email_address="me@example.com",
        imap_host="imap.gmail.com",
    )
    disc = await service.disconnect_connection()
    assert disc.status == "Disconnected"
    assert (await service.get_connection()).status == "Disconnected"

    await service.configure_connection(
        adapter_type="imap",
        email_address="me@example.com",
        imap_host="imap.gmail.com",
    )
    await repo.save_scan_event(replace(needs_review_event))

    evt007_id = new_uuid7()
    wipe_res = await service.handle_event(
        event_id=evt007_id,
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id=new_uuid7(),
        payload={"event_id": evt007_id},
    )
    assert wipe_res == {"status": "wiped", "event_id": evt007_id}
    assert (await service.get_connection()).status == "Disconnected"
    assert repo.events == {}

    dup_res = await service.handle_event(
        event_id=evt007_id,
        event_type=EVENT_DATA_CLEAR_REQUESTED,
        correlation_id=new_uuid7(),
        payload={"event_id": evt007_id},
    )
    assert dup_res == {"status": "duplicate", "event_id": evt007_id}
