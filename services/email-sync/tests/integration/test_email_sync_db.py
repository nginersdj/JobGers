"""Integration tests for SVC-005 DB-005 (SQLite WAL), dedup, EVT-007 wipe, SEC-002, <30s perf."""

from __future__ import annotations

import io
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic

import httpx
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import DictSecretStore, FrozenClock
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import configure_logging, get_logger
from jobgers_shared.outbox import InMemoryEventBus
from services.email_sync.adapters.db.repository import (
    SqlAlchemyEmailSyncRepository,
    create_sqlite_engine,
)
from services.email_sync.adapters.email.fake_inbox import FakeReadOnlyInbox
from services.email_sync.application.config import EmailSyncSettings
from services.email_sync.domain.entities import (
    EVENT_EMAIL_AMBIGUOUS_FLAGGED,
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_INTEGRATION_ISSUE,
    EmailScanEvent,
    TrackedApplicationCandidate,
)
from services.email_sync.ports.email_reader import EmailReader

from contracts.fakes.tracker_fake import TrackerFake
from contracts.ports.protocols import EmailSnippet

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
EML_FIXTURES_DIR = SERVICE_ROOT / "tests" / "fixtures" / "eml"
SESSION_SECRET = "test-session-secret-ph10"
FROZEN_NOW = datetime(2026, 4, 21, 12, 0, 0, tzinfo=UTC)


class _FakeTrackerClient:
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


def _alembic_config(db_path: Path) -> AlembicConfig:
    cfg = AlembicConfig(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_INI.parent))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _auth_headers(*, correlation_id: str | None = None) -> dict[str, str]:
    headers = {"X-Jobgers-Session": SESSION_SECRET}
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    return headers


def _build_integration_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "email_sync.db",
    clock: FrozenClock | None = None,
    tracker: TrackerFake | None = None,
    email_reader: EmailReader | None = None,
    event_bus: InMemoryEventBus | None = None,
) -> tuple[FastAPI, Path, FrozenClock, InMemoryEventBus, TrackerFake]:
    db_path = tmp_path / db_name
    db_path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(_alembic_config(db_path), "head")

    monkeypatch.setenv("EMAIL_SYNC_DB_PATH", str(db_path))
    monkeypatch.setenv("EMAIL_ADAPTER", "fake")
    monkeypatch.setenv("EMAIL_LOOKBACK_DAYS", "30")
    monkeypatch.setenv("EMAIL_CONFIDENCE_THRESHOLD", "0.85")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    resolved_clock = clock or FrozenClock(FROZEN_NOW)
    resolved_bus = event_bus or InMemoryEventBus()
    resolved_tracker = tracker or TrackerFake()
    resolved_reader = email_reader or FakeReadOnlyInbox.from_eml_directory(EML_FIXTURES_DIR)

    from services.email_sync.api.main import create_app

    app = create_app(
        EmailSyncSettings(),
        clock=resolved_clock,
        secret_store=DictSecretStore({}),
        tracker_client=_FakeTrackerClient(resolved_tracker),
        email_reader=resolved_reader,
        event_bus=resolved_bus,
        auto_create_tables=False,
    )
    return app, db_path, resolved_clock, resolved_bus, resolved_tracker


async def test_DB005_alembic_migration_and_sqlite_wal_mode(tmp_path: Path) -> None:
    """DB-005: Alembic upgrade/downgrade/upgrade from empty DB + SQLite WAL pragmas & indexes."""
    db_path = tmp_path / "alembic_email_sync.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    engine = create_sqlite_engine(db_path)
    try:
        async with engine.connect() as conn:
            journal = (await conn.exec_driver_sql("PRAGMA journal_mode;")).scalar_one()
            fk = (await conn.exec_driver_sql("PRAGMA foreign_keys;")).scalar_one()
            assert str(journal).lower() == "wal"
            assert fk == 1
    finally:
        await engine.dispose()

    with closing(sqlite3.connect(db_path)) as raw_conn:
        tables: Sequence[tuple[str]] = raw_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        table_names = {row[0] for row in tables}
        assert {
            "email_connections",
            "email_scan_events",
            "outbox_events",
            "processed_events",
        }.issubset(table_names)

        indexes: Sequence[tuple[str]] = raw_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        ).fetchall()
        index_names = {row[0] for row in indexes}
        assert "ix_email_scan_events_match_status_received_at" in index_names


async def test_FR008_unique_provider_message_id_dedup_and_full_db_flow(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-008, BR-006, EC-003: UNIQUE(provider_message_id) dedup and full SQLite WAL scan."""
    tracker = TrackerFake()
    acme_app = tracker.create_application(
        company="Acme India",
        role_title="Senior Engineer",
        now=FROZEN_NOW - timedelta(days=5),
    )
    zepto_be = tracker.create_application(
        company="Zepto",
        role_title="Backend Engineer",
        now=FROZEN_NOW - timedelta(days=4),
    )
    zepto_de = tracker.create_application(
        company="Zepto",
        role_title="Data Engineer",
        now=FROZEN_NOW - timedelta(days=3),
    )

    app, db_path, _clock, bus, _tracker = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="dedup_flow.db",
        tracker=tracker,
    )
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        # Connect read-only inbox
        put_resp = await client.put(
            "/v1/email/connection",
            headers=headers,
            json={
                "adapter_type": "imap",
                "email_address": "candidate@example.com",
                "imap_host": "imap.gmail.com",
            },
        )
        assert put_resp.status_code == 200
        assert put_resp.json()["status"] == "Connected"

        # Scan 4 .eml fixtures: Acme interview (AutoMatched), Zepto (NeedsReview),
        # Razorpay offer (no tracked Razorpay app -> Ignored), Promo newsletter (Ignored)
        check_1 = await client.post("/v1/email/check", headers=headers)
        assert check_1.status_code == 200
        assert check_1.json() == {"auto_updated": 1, "ambiguous_flagged": 1, "ignored": 2}

        # Rescanning same inbox deduplicates by UNIQUE(provider_message_id)
        check_2 = await client.post("/v1/email/check", headers=headers)
        assert check_2.status_code == 200
        assert check_2.json() == {"auto_updated": 0, "ambiguous_flagged": 0, "ignored": 0}

        # Verify ambiguous queue has the Zepto email
        ambig_resp = await client.get("/v1/email/ambiguous", headers=headers)
        assert ambig_resp.status_code == 200
        ambig_items = ambig_resp.json()["items"]
        assert len(ambig_items) == 1
        zepto_event = ambig_items[0]
        assert zepto_event["match_status"] == "NeedsReview"
        assert set(zepto_event["candidate_app_ids"]) == {zepto_be.id, zepto_de.id}

        # Resolve Zepto ambiguous email via API-012 -> ManuallyAssigned + EVT-003 (manual=True)
        resolve_resp = await client.post(
            f"/v1/email/ambiguous/{zepto_event['id']}/resolve",
            headers=headers,
            json={"action": "assign", "tracked_application_id": zepto_be.id},
        )
        assert resolve_resp.status_code == 200
        assert resolve_resp.json()["match_status"] == "ManuallyAssigned"
        assert resolve_resp.json()["matched_application_id"] == zepto_be.id

        # Verify outbox events persisted in SQLite DB-005
        evt003_events = [e for e in bus.published if e.event_type == EVENT_EMAIL_STATUS_DETECTED]
        evt004_events = [e for e in bus.published if e.event_type == EVENT_EMAIL_AMBIGUOUS_FLAGGED]
        assert len(evt003_events) == 2  # 1 Acme auto + 1 Zepto manual
        assert evt003_events[0].payload["tracked_application_id"] == acme_app.id
        assert evt003_events[0].payload["manual"] is False
        assert evt003_events[1].payload["tracked_application_id"] == zepto_be.id
        assert evt003_events[1].payload["manual"] is True
        assert len(evt004_events) == 1

    # Verify repository-level UNIQUE(provider_message_id) idempotency on duplicate insert
    engine = create_sqlite_engine(db_path)
    try:
        repo = SqlAlchemyEmailSyncRepository(engine)
        dup_insert = await repo.save_scan_event(
            EmailScanEvent(
                id=new_uuid7(),
                provider_message_id="<acme-interview-001@mail.acmeindia.in>",
                sender="duplicate@example.com",
                subject="Duplicate attempt",
                received_at=FROZEN_NOW,
                snippet="Duplicate",
                detected_status="Interview",
                confidence_score=0.95,
                match_status="AutoMatched",
                matched_application_id=acme_app.id,
            )
        )
        assert dup_insert.sender != "duplicate@example.com"
    finally:
        await engine.dispose()

    with closing(sqlite3.connect(db_path)) as raw_conn:
        row_count = raw_conn.execute("SELECT COUNT(*) FROM email_scan_events").fetchone()[0]
        assert row_count == 4


async def test_FR008_AC3_db_expired_auth_persists_status_and_evt006(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-008.AC3: Auth failure during HTTP /v1/email/check marks DB Expired + persists EVT-006."""
    inbox = FakeReadOnlyInbox.from_eml_directory(EML_FIXTURES_DIR)
    tracker = TrackerFake()
    swiggy = tracker.create_application(company="Swiggy", role_title="Data Engineer")
    snapshot = tracker.get_application(swiggy.id).model_copy(deep=True)

    app, db_path, _clock, bus, _tracker = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="expired_auth.db",
        tracker=tracker,
        email_reader=inbox,
    )
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        assert (
            await client.put(
                "/v1/email/connection",
                headers=headers,
                json={
                    "adapter_type": "imap",
                    "email_address": "me@example.com",
                    "imap_host": "imap.gmail.com",
                },
            )
        ).status_code == 200

        inbox.simulate_auth_expired = True
        check_resp = await client.post("/v1/email/check", headers=headers)
        assert check_resp.status_code == 401
        assert check_resp.json()["error_code"] == "EMAIL_AUTH_EXPIRED"

        conn_resp = await client.get("/v1/email/connection", headers=headers)
        assert conn_resp.status_code == 200
        assert conn_resp.json()["status"] == "Expired"

        assert tracker.get_application(swiggy.id) == snapshot
        assert [e for e in bus.published if e.event_type == EVENT_INTEGRATION_ISSUE]

    with closing(sqlite3.connect(db_path)) as raw_conn:
        outbox_types = [
            row[0] for row in raw_conn.execute("SELECT event_type FROM outbox_events").fetchall()
        ]
        assert EVENT_INTEGRATION_ISSUE in outbox_types


async def test_SEC005_evt007_wipe_clears_all_db005_tables_idempotently(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-005, EVT-007: POST /internal/events wipes email_connections, scan events, and outbox."""
    tracker = TrackerFake()
    tracker.create_application(company="Acme India", role_title="Senior Engineer")

    app, db_path, _clock, _bus, _tracker = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="evt007_wipe.db",
        tracker=tracker,
    )
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        await client.put(
            "/v1/email/connection",
            headers=headers,
            json={
                "adapter_type": "imap",
                "email_address": "me@example.com",
                "imap_host": "imap.gmail.com",
            },
        )
        await client.post("/v1/email/check", headers=headers)

        evt007_id = new_uuid7()
        wipe_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": evt007_id,
                "correlation_id": new_uuid7(),
                "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        assert wipe_resp.status_code == 200
        assert wipe_resp.json() == {"status": "wiped", "event_id": evt007_id}

        dup_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": evt007_id,
                "correlation_id": new_uuid7(),
                "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json() == {"status": "duplicate", "event_id": evt007_id}

        conn_after = await client.get("/v1/email/connection", headers=headers)
        assert conn_after.status_code == 200
        assert conn_after.json()["status"] == "Disconnected"

    with closing(sqlite3.connect(db_path)) as raw_conn:
        for table in ("email_connections", "email_scan_events", "outbox_events"):
            count = raw_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            assert count == 0, f"Expected 0 rows in {table} after EVT-007 wipe, got {count}"
        processed_count = raw_conn.execute("SELECT COUNT(*) FROM processed_events").fetchone()[0]
        assert processed_count == 1


async def test_SEC002_no_email_bodies_subjects_or_secrets_in_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-002: Email bodies, snippets, subjects, and app passwords/tokens never appear in logs."""
    log_stream = io.StringIO()
    configure_logging("email-sync-sec-test", stream=log_stream)
    logger = get_logger("services.email_sync.test")

    secret_password = "CONFIDENTIAL_IMAP_APP_PASSWORD_999"
    secret_token = "CONFIDENTIAL_OAUTH_TOKEN_999"
    secret_body = "CONFIDENTIAL_EMAIL_BODY_COMPENSATION_75LPA"
    secret_subject = "CONFIDENTIAL_SUBJECT_ACME_OFFER"
    secret_snippet = "CONFIDENTIAL_SNIPPET_BASE_SALARY"

    logger.info(
        "email_sync_security_probe",
        password=secret_password,
        token=secret_token,
        email_body=secret_body,
    )

    tracker = TrackerFake()
    tracker.create_application(company="Acme India", role_title="Senior Engineer")
    inbox = FakeReadOnlyInbox(
        [
            EmailSnippet(
                provider_message_id="<sec-probe-001@acmeindia.in>",
                sender="talent@acmeindia.in",
                subject=secret_subject,
                received_at=FROZEN_NOW,
                snippet=secret_snippet,
            )
        ]
    )

    app, _db_path, _clock, _bus, _tracker = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="sec_logs.db",
        tracker=tracker,
        email_reader=inbox,
    )
    # Re-bind log stream after create_app() calls configure_logging()
    configure_logging("email-sync-sec-test", stream=log_stream)
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        await client.put(
            "/v1/email/connection",
            headers=headers,
            json={
                "adapter_type": "imap",
                "email_address": "candidate@example.com",
                "imap_host": "imap.gmail.com",
            },
        )
        await client.post("/v1/email/check", headers=headers)
        ambig = (await client.get("/v1/email/ambiguous", headers=headers)).json()["items"]
        assert len(ambig) == 1
        await client.post(
            f"/v1/email/ambiguous/{ambig[0]['id']}/resolve",
            headers=headers,
            json={"action": "dismiss"},
        )

    logged = log_stream.getvalue()
    assert secret_password not in logged
    assert secret_token not in logged
    assert secret_body not in logged
    assert secret_subject not in logged
    assert secret_snippet not in logged
    assert "[REDACTED]" in logged


async def test_NFR001_200_message_scan_under_30s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tech PRD §17.3: 30-day inbox scan of 200 recent messages completes in <30s on DB-005."""
    tracker = TrackerFake()
    tracker.create_application(
        company="Acme India",
        role_title="Senior Engineer",
        now=FROZEN_NOW - timedelta(days=10),
    )

    snippets: list[EmailSnippet] = []
    for idx in range(200):
        ts = FROZEN_NOW - timedelta(hours=idx % 200)
        if idx == 42:
            snippets.append(
                EmailSnippet(
                    provider_message_id=f"<perf-msg-{idx}@acmeindia.in>",
                    sender="talent@acmeindia.in",
                    subject="Interview Invitation: Acme India — Senior Engineer",
                    received_at=ts,
                    snippet="We invite you to schedule your technical interview round.",
                )
            )
        else:
            snippets.append(
                EmailSnippet(
                    provider_message_id=f"<perf-msg-{idx}@newsletter.example.com>",
                    sender=f"digest{idx}@newsletter.example.com",
                    subject=f"Weekly Tech Newsletter #{idx}",
                    received_at=ts,
                    snippet="Top cloud articles and conference discounts this week.",
                )
            )

    inbox = FakeReadOnlyInbox(snippets)
    app, _db_path, _clock, _bus, _tracker = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="perf_200.db",
        tracker=tracker,
        email_reader=inbox,
    )
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8005",
        ) as client,
    ):
        assert (
            await client.put(
                "/v1/email/connection",
                headers=headers,
                json={
                    "adapter_type": "imap",
                    "email_address": "candidate@example.com",
                    "imap_host": "imap.gmail.com",
                },
            )
        ).status_code == 200

        started = monotonic()
        scan_resp = await client.post("/v1/email/check", headers=headers)
        elapsed = monotonic() - started

        assert scan_resp.status_code == 200
        assert scan_resp.json() == {"auto_updated": 1, "ambiguous_flagged": 0, "ignored": 199}
        assert elapsed < 30.0
