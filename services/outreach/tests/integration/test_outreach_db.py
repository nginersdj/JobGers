"""Integration tests for SVC-007 DB-007 (SQLite WAL, Alembic), API-014, EVT-007, and SEC-002."""

from __future__ import annotations

import contextlib
import io
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import REDACTED, configure_logging, get_logger
from sqlalchemy import text

from contracts.fakes.profile_fake import create_seeded_resume_bullets
from contracts.fakes.tracker_fake import TrackerFake
from services.outreach.adapters.contacts.fake_contact_finder import FakeContactFinder
from services.outreach.adapters.db.repository import create_sqlite_engine
from services.outreach.adapters.llm_provider import FakeOutreachLLM
from services.outreach.api.main import create_app
from services.outreach.application.config import OutreachSettings
from services.outreach.domain.entities import (
    HiringManagerContact,
    MasterBulletSnapshot,
    OutreachDraft,
    TrackedApplicationSnapshot,
)

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
SESSION_SECRET = "test-session-secret-ph16"
FROZEN_NOW = datetime(2026, 5, 12, 10, 0, 0, tzinfo=UTC)


def _alembic_config(db_path: Path) -> AlembicConfig:
    cfg = AlembicConfig(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_INI.parent))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _auth_headers(
    *,
    correlation_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, str]:
    headers = {"X-Jobgers-Session": SESSION_SECRET}
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


class _StubProfileClient:
    def __init__(self) -> None:
        self.calls = 0

    async def get_master_bullets(
        self,
        correlation_id: str | None = None,
    ) -> list[MasterBulletSnapshot]:
        del correlation_id
        self.calls += 1
        return [
            MasterBulletSnapshot(
                id=b.id,
                org_or_title=b.org_or_title,
                content_text=b.content_text,
                skills_tags=tuple(b.skills_tags),
            )
            for b in create_seeded_resume_bullets()
        ]


class _StubTrackerClient:
    def __init__(self, tracker_fake: TrackerFake) -> None:
        self._fake = tracker_fake
        self.get_calls = 0
        self.log_calls = 0

    async def get_application(
        self,
        tracked_application_id: str,
        correlation_id: str | None = None,
    ) -> TrackedApplicationSnapshot | None:
        del correlation_id
        self.get_calls += 1
        try:
            app = self._fake.get_application(tracked_application_id)
        except Exception:
            return None
        return TrackedApplicationSnapshot(
            id=app.id,
            company=app.company,
            role_title=app.role_title,
            notes=app.notes,
        )

    async def log_manual_outreach_sent(
        self,
        tracked_application_id: str,
        sent_at: datetime,
        contacts: Sequence[HiringManagerContact],
        existing_notes: str | None = None,
        correlation_id: str | None = None,
    ) -> None:
        del correlation_id
        self.log_calls += 1
        names = ", ".join(c.name for c in contacts) or "Hiring Team"
        stamp = sent_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        entry = f"[Outreach Sent {stamp}] Contacted: {names}"
        combined = f"{existing_notes}\n{entry}" if existing_notes else entry
        self._fake.update_application(tracked_application_id, notes=combined)


class _SpyRepository:
    """Repository spy verifying disabled feature flag touches zero DB operations."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def ping(self) -> bool:
        self.calls.append("ping")
        return True

    async def create_draft(
        self,
        draft: OutreachDraft,
        *,
        idempotency_key: str | None = None,
    ) -> OutreachDraft:
        del idempotency_key
        self.calls.append("create_draft")
        return draft

    async def get_draft(self, draft_id: str) -> OutreachDraft | None:
        del draft_id
        self.calls.append("get_draft")
        return None

    async def get_idempotent_draft(self, idempotency_key: str) -> OutreachDraft | None:
        del idempotency_key
        self.calls.append("get_idempotent_draft")
        return None

    async def update_draft(self, draft: OutreachDraft) -> OutreachDraft:
        self.calls.append("update_draft")
        return draft

    async def delete_draft(self, draft_id: str) -> bool:
        del draft_id
        self.calls.append("delete_draft")
        return False

    async def has_processed_event(self, event_id: str) -> bool:
        del event_id
        self.calls.append("has_processed_event")
        return False

    async def mark_event_processed(
        self,
        event_id: str,
        event_type: str,
        processed_at: datetime,
    ) -> None:
        del event_id, event_type, processed_at
        self.calls.append("mark_event_processed")

    async def clear_all(self) -> None:
        self.calls.append("clear_all")


def _build_integration_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "outreach.db",
    feature_enabled: bool = True,
    contact_finder: Any = None,
    tracker_fake: TrackerFake | None = None,
    repository: Any = None,
    auto_create_tables: bool = False,
) -> tuple[FastAPI, Path, FrozenClock, TrackerFake, _StubProfileClient, _StubTrackerClient]:
    db_path = tmp_path / db_name
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if repository is None and not auto_create_tables:
        command.upgrade(_alembic_config(db_path), "head")

    monkeypatch.setenv("OUTREACH_DB_PATH", str(db_path))
    monkeypatch.setenv("FEATURE_OUTREACH_ENABLED", "true" if feature_enabled else "false")
    monkeypatch.setenv("OUTREACH_CONTACT_PROVIDER", "fake")
    monkeypatch.setenv("AI_PROVIDER", "fake")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    clock = FrozenClock(FROZEN_NOW)
    resolved_tracker_fake = tracker_fake or TrackerFake()
    profile_client = _StubProfileClient()
    tracker_client = _StubTrackerClient(resolved_tracker_fake)

    app = create_app(
        OutreachSettings(),
        clock=clock,
        repository=repository,
        contact_finder=contact_finder or FakeContactFinder(),
        llm_provider=FakeOutreachLLM(),
        profile_client=profile_client,
        tracker_client=tracker_client,
        auto_create_tables=auto_create_tables,
    )
    return app, db_path, clock, resolved_tracker_fake, profile_client, tracker_client


# ---------------------------------------------------------------------------
# DB-007: Alembic Upgrade / Downgrade + SQLite WAL Pragmas
# ---------------------------------------------------------------------------


async def test_DB007_alembic_migration_and_sqlite_wal_mode(tmp_path: Path) -> None:
    """DB-007: Alembic migrates empty DB cleanly, creates indexes, and uses SQLite WAL."""
    db_path = tmp_path / "alembic_outreach.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        indexes = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
    assert {
        "outreach_drafts",
        "processed_events",
        "outreach_idempotency",
        "alembic_version",
    }.issubset(tables)
    assert "ix_outreach_drafts_tracked_application_id" in indexes

    engine = create_sqlite_engine(db_path)
    try:
        async with engine.connect() as async_conn:
            journal = (await async_conn.execute(text("PRAGMA journal_mode"))).scalar_one()
            fk = (await async_conn.execute(text("PRAGMA foreign_keys"))).scalar_one()
            assert str(journal).lower() == "wal"
            assert int(fk) == 1
    finally:
        await engine.dispose()

    command.downgrade(cfg, "base")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        remaining = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert "outreach_drafts" not in remaining
    assert "processed_events" not in remaining
    assert "outreach_idempotency" not in remaining

    command.upgrade(cfg, "head")


# ---------------------------------------------------------------------------
# Feature Flag Gate: FEATURE_OUTREACH_ENABLED=false -> 503 FEATURE_DISABLED
# ---------------------------------------------------------------------------


async def test_FEATURE_OUTREACH_disabled_returns_503(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """API-014: FEATURE_OUTREACH_ENABLED=false returns 503 FEATURE_DISABLED without touching DB."""
    spy_repo = _SpyRepository()
    app, _db_path, _clock, tracker_fake, profile_client, tracker_client = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="disabled.db",
        feature_enabled=False,
        repository=spy_repo,
    )
    tracked = tracker_fake.create_application(
        company="PhonePe",
        role_title="Senior Backend Engineer",
    )
    cid = new_uuid7()
    headers = _auth_headers(correlation_id=cid)
    draft_id = new_uuid7()

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8007",
        ) as client,
    ):
        assert (await client.get("/healthz")).status_code == 200
        assert (await client.get("/readyz")).status_code == 200
        assert spy_repo.calls == ["ping"]

        responses = [
            await client.post(
                "/v1/outreach/discover",
                headers=headers,
                json={"tracked_application_id": tracked.id},
            ),
            await client.get(f"/v1/outreach/{draft_id}", headers=headers),
            await client.patch(
                f"/v1/outreach/{draft_id}",
                headers=headers,
                json={"draft_message": "Updated message text for outreach."},
            ),
            await client.delete(f"/v1/outreach/{draft_id}", headers=headers),
        ]
        for resp in responses:
            assert resp.status_code == 503
            assert "application/problem+json" in resp.headers.get("content-type", "")
            body = resp.json()
            assert body["status"] == 503
            assert body["error_code"] == "FEATURE_DISABLED"
            assert body["correlation_id"] == cid

        assert spy_repo.calls == ["ping"]
        assert profile_client.calls == 0
        assert tracker_client.get_calls == 0

        # EVT-007 workspace clear still operates when feature flag is false
        wipe = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "correlation_id": cid,
                "requested_at": "2026-05-12T10:00:00Z",
            },
        )
        assert wipe.status_code == 200
        assert wipe.json()["status"] == "wiped"
        assert "clear_all" in spy_repo.calls


# ---------------------------------------------------------------------------
# DB-007 CRUD, Idempotency-Key Replay, Tracker Preservation & EVT-007 Wipe
# ---------------------------------------------------------------------------


async def test_DB007_crud_idempotency_delete_and_evt007_wipe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DB-007, UC-017/018, EVT-007: CRUD, idempotency replay, delete, and idempotent wipe."""
    tracker_fake = TrackerFake()
    phonepe_app = tracker_fake.create_application(
        company="PhonePe",
        role_title="Senior Backend Engineer",
        notes="Applied directly",
    )
    app, db_path, clock, _tf, _pc, _tc = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="crud.db",
        feature_enabled=True,
        tracker_fake=tracker_fake,
    )
    cid = new_uuid7()
    idem_headers = _auth_headers(correlation_id=cid, idempotency_key="discover-phonepe-1")
    headers = _auth_headers(correlation_id=cid)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8007",
        ) as client,
    ):
        # 1. Discover creates 201 draft with 2 PhonePe contacts
        create_resp = await client.post(
            "/v1/outreach/discover",
            headers=idem_headers,
            json={"tracked_application_id": phonepe_app.id},
        )
        assert create_resp.status_code == 201
        created = create_resp.json()
        assert created["tracked_application_id"] == phonepe_app.id
        assert len(created["contacts"]) == 2
        assert created["sent_manually_at"] is None

        # 2. Idempotency-Key replay returns exact same draft without inserting a second row
        replay_resp = await client.post(
            "/v1/outreach/discover",
            headers=idem_headers,
            json={"tracked_application_id": phonepe_app.id},
        )
        assert replay_resp.status_code == 201
        assert replay_resp.json()["id"] == created["id"]

        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            assert conn.execute("SELECT COUNT(*) FROM outreach_drafts").fetchone()[0] == 1
            assert conn.execute("SELECT COUNT(*) FROM outreach_idempotency").fetchone()[0] == 1

        # 3. GET /v1/outreach/{id} returns persisted draft
        get_resp = await client.get(f"/v1/outreach/{created['id']}", headers=headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == created["id"]

        # 4. PATCH /v1/outreach/{id} updates message & marks sent_manually_at + logs to SVC-004
        clock.advance(hours=3)
        edited_text = "Hi Rohan, following up on my Senior Backend Engineer application at PhonePe."
        patch_resp = await client.patch(
            f"/v1/outreach/{created['id']}",
            headers=headers,
            json={"draft_message": edited_text, "mark_sent_manually": True},
        )
        assert patch_resp.status_code == 200
        patched = patch_resp.json()
        assert patched["draft_message"] == edited_text
        assert patched["sent_manually_at"] == "2026-05-12T13:00:00Z"

        updated_tracker_app = tracker_fake.get_application(phonepe_app.id)
        assert updated_tracker_app.notes is not None
        assert "Outreach Sent 2026-05-12T13:00:00Z" in updated_tracker_app.notes
        assert "Rohan Kulkarni" in updated_tracker_app.notes

        # 5. DELETE /v1/outreach/{id} removes draft and leaves TrackedApplication intact
        del_resp = await client.delete(f"/v1/outreach/{created['id']}", headers=headers)
        assert del_resp.status_code == 200
        assert del_resp.json() == {"deleted": True}

        get_deleted = await client.get(f"/v1/outreach/{created['id']}", headers=headers)
        assert get_deleted.status_code == 404
        assert get_deleted.json()["error_code"] == "OUTREACH_NOT_FOUND"
        assert tracker_fake.get_application(phonepe_app.id).id == phonepe_app.id

        # 6. Create another draft then execute EVT-007 full wipe + idempotency
        second_resp = await client.post(
            "/v1/outreach/discover",
            headers=_auth_headers(correlation_id=cid, idempotency_key="discover-phonepe-2"),
            json={"tracked_application_id": phonepe_app.id},
        )
        assert second_resp.status_code == 201

        evt_id = new_uuid7()
        wipe_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": evt_id,
                "correlation_id": cid,
                "requested_at": "2026-05-12T13:00:00Z",
            },
        )
        assert wipe_resp.status_code == 200
        assert wipe_resp.json() == {"status": "wiped", "event_id": evt_id}

        dup_wipe = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": evt_id,
                "correlation_id": cid,
                "requested_at": "2026-05-12T13:00:00Z",
            },
        )
        assert dup_wipe.status_code == 200
        assert dup_wipe.json() == {"status": "duplicate", "event_id": evt_id}

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        assert conn.execute("SELECT COUNT(*) FROM outreach_drafts").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM outreach_idempotency").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM processed_events").fetchone()[0] == 1


# ---------------------------------------------------------------------------
# FR-010.AC2 HTTP Fallback & SAVE_FAILED Retry & SEC-002 Log Redaction
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["empty", "timeout"])
async def test_FR010_AC2_http_zero_contacts_or_timeout_returns_201_template(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
) -> None:
    """FR-010.AC2: Empty contacts or provider timeout still returns 201 with editable template."""
    tracker_fake = TrackerFake()
    zerodha = tracker_fake.create_application(company="Zerodha", role_title="Systems Engineer")
    finder = (
        FakeContactFinder(contacts=[])
        if mode == "empty"
        else FakeContactFinder(raise_error=TimeoutError("contact API timeout"))
    )
    app, _db_path, _clock, _tf, _pc, _tc = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name=f"ac2_{mode}.db",
        feature_enabled=True,
        contact_finder=finder,
        tracker_fake=tracker_fake,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8007",
        ) as client,
    ):
        resp = await client.post(
            "/v1/outreach/discover",
            headers=_auth_headers(correlation_id=new_uuid7()),
            json={"tracked_application_id": zerodha.id},
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["contacts"] == []
        assert "Zerodha" in body["draft_message"]
        assert "Systems Engineer" in body["draft_message"]
        assert 10 <= len(body["draft_message"]) <= 2000


async def test_DB007_save_failed_500_and_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DB-007: Persistence failure returns 500 SAVE_FAILED without poisoning Idempotency-Key."""
    tracker_fake = TrackerFake()
    swiggy = tracker_fake.create_application(company="Swiggy", role_title="Data Engineer")
    app, db_path, _clock, _tf, _pc, _tc = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="save_failed.db",
        feature_enabled=True,
        tracker_fake=tracker_fake,
    )
    cid = new_uuid7()
    idem_headers = _auth_headers(correlation_id=cid, idempotency_key="retry-outreach-1")

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute(
            """
            CREATE TRIGGER fail_insert_outreach
            BEFORE INSERT ON outreach_drafts
            BEGIN
                SELECT RAISE(ABORT, 'simulated db write failure');
            END;
            """
        )
        conn.commit()

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8007",
        ) as client,
    ):
        failed = await client.post(
            "/v1/outreach/discover",
            headers=idem_headers,
            json={"tracked_application_id": swiggy.id},
        )
        assert failed.status_code == 500
        assert "application/problem+json" in failed.headers.get("content-type", "")
        assert failed.json()["error_code"] == "SAVE_FAILED"
        assert failed.json()["correlation_id"] == cid

        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            conn.execute("DROP TRIGGER fail_insert_outreach;")
            conn.commit()

        retried = await client.post(
            "/v1/outreach/discover",
            headers=idem_headers,
            json={"tracked_application_id": swiggy.id},
        )
        assert retried.status_code == 201
        assert retried.json()["tracked_application_id"] == swiggy.id


async def test_SEC002_no_pii_or_secrets_in_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-002, SEC-006: Contact PII, outreach draft text, and API secrets never appear in logs."""
    log_stream = io.StringIO()
    secret_draft_marker = "CONFIDENTIAL_DRAFT_TEXT_PHONEPE_SECRET"
    secret_api_key = "sk-outreach-secret-key-do-not-log"
    secret_contact_name = "CONFIDENTIAL_CONTACT_ANANYA"

    tracker_fake = TrackerFake()
    phonepe = tracker_fake.create_application(company="PhonePe", role_title="Backend Engineer")
    app, _db_path, _clock, _tf, _pc, _tc = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="sec_logs.db",
        feature_enabled=True,
        tracker_fake=tracker_fake,
    )
    configure_logging("outreach-service-test", stream=log_stream)
    get_logger("services.outreach.test").info(
        "outreach_security_probe",
        api_key=secret_api_key,
        token="bearer-outreach-token",
        email_body="Confidential email body",
        resume_text="Confidential resume text",
    )

    headers = _auth_headers(correlation_id=new_uuid7())
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8007",
        ) as client,
    ):
        created = (
            await client.post(
                "/v1/outreach/discover",
                headers=headers,
                json={"tracked_application_id": phonepe.id},
            )
        ).json()
        await client.patch(
            f"/v1/outreach/{created['id']}",
            headers=headers,
            json={
                "draft_message": f"{secret_draft_marker} for {secret_contact_name}",
                "mark_sent_manually": True,
            },
        )
        await client.delete(f"/v1/outreach/{created['id']}", headers=headers)
        await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "requested_at": "2026-05-12T10:00:00Z",
            },
        )

    logs = log_stream.getvalue()
    assert secret_api_key not in logs
    assert "bearer-outreach-token" not in logs
    assert "Confidential email body" not in logs
    assert "Confidential resume text" not in logs
    assert secret_draft_marker not in logs
    assert secret_contact_name not in logs
    assert "Rohan Kulkarni" not in logs
    assert "Ananya Deshmukh" not in logs
    assert REDACTED in logs
