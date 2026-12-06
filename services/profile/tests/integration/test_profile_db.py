"""Integration tests for SVC-001 DB-001 (SQLite WAL, Alembic) and FastAPI API-001..API-003."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock, TempStorage
from jobgers_shared.errors import DomainError
from jobgers_shared.outbox import InMemoryEventBus
from sqlalchemy import text

from services.profile.adapters.db.repository import create_sqlite_engine
from services.profile.api.main import create_app
from services.profile.application.config import ProfileSettings
from services.profile.domain.rules import MAX_UPLOAD_BYTES

SERVICE_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = SERVICE_ROOT / "tests" / "fixtures"
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
SESSION_SECRET = "test-session-secret-ph03"
FROZEN_NOW = datetime(2026, 3, 1, 10, 0, 0, tzinfo=UTC)


def _alembic_config(db_path: Path) -> AlembicConfig:
    cfg = AlembicConfig(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_INI.parent))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _auth_headers(correlation_id: str | None = None) -> dict[str, str]:
    headers = {"X-Jobgers-Session": SESSION_SECRET}
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    return headers


def _build_settings(
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_path: Path,
    blob_dir: Path,
    peer_urls: str = "",
) -> ProfileSettings:
    monkeypatch.setenv("PROFILE_DB_PATH", str(db_path))
    monkeypatch.setenv("PROFILE_BLOB_DIR", str(blob_dir))
    monkeypatch.setenv("PEER_CLEAR_URLS", peer_urls)
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")
    return ProfileSettings()


@pytest.fixture
def temp_storage() -> Iterator[TempStorage]:
    storage = TempStorage(max_bytes=MAX_UPLOAD_BYTES)
    try:
        yield storage
    finally:
        storage.cleanup()


async def test_DB001_alembic_upgrade_downgrade_and_wal_pragmas(tmp_path: Path) -> None:
    """DB-001: Alembic migrates empty DB cleanly and SQLite WAL + FK pragmas are active."""
    db_path = tmp_path / "alembic_profile.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert {
        "master_profiles",
        "resume_bullets",
        "outbox_events",
        "upload_idempotency",
        "alembic_version",
    }.issubset(tables)

    engine = create_sqlite_engine(db_path)
    try:
        async with engine.connect() as async_conn:
            journal_mode = (await async_conn.execute(text("PRAGMA journal_mode"))).scalar_one()
            foreign_keys = (await async_conn.execute(text("PRAGMA foreign_keys"))).scalar_one()
            assert str(journal_mode).lower() == "wal"
            assert int(foreign_keys) == 1

            # Verify FK ON DELETE CASCADE from master_profiles -> resume_bullets
            await async_conn.execute(
                text(
                    "INSERT INTO master_profiles "
                    "(id, full_name, email, phone, target_titles_json, "
                    "preferred_locations_json, experience_level, min_salary_inr, "
                    "exclusions_json, source_blob_path, updated_at) "
                    "VALUES ('p1', 'Aarav', 'a@example.in', NULL, :titles, "
                    ":loc, 'Senior', 3000000, '[]', NULL, '2026-03-01T10:00:00Z')"
                ),
                {
                    "titles": '["SWE"]',
                    "loc": '{"cities":["Bengaluru"],"remote_india":true}',
                },
            )
            await async_conn.execute(
                text(
                    "INSERT INTO resume_bullets "
                    "(id, profile_id, section_type, org_or_title, date_range, "
                    "content_text, skills_tags_json, sort_order) "
                    "VALUES ('b1', 'p1', 'experience', 'Flipkart', '2022-Present', "
                    "'Delivered UPI checkout flows.', '[\"python\"]', 0)"
                )
            )
            await async_conn.execute(text("DELETE FROM master_profiles WHERE id = 'p1'"))
            remaining = (
                await async_conn.execute(text("SELECT COUNT(*) FROM resume_bullets"))
            ).scalar_one()
            assert int(remaining) == 0
            await async_conn.rollback()
    finally:
        await engine.dispose()

    command.downgrade(cfg, "base")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        remaining_tables = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert "master_profiles" not in remaining_tables
    assert "resume_bullets" not in remaining_tables

    command.upgrade(cfg, "head")


async def test_API001_API002_roundtrip_and_idempotency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """API-001 + API-002: Persists profile & resume bullets to DB-001 and honors Idempotency-Key."""
    db_path = tmp_path / "profile_roundtrip.db"
    command.upgrade(_alembic_config(db_path), "head")
    settings = _build_settings(monkeypatch, db_path=db_path, blob_dir=tmp_path / "blobs")

    app: FastAPI = create_app(
        settings,
        storage=temp_storage,
        clock=FrozenClock(FROZEN_NOW),
        auto_create_tables=False,
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        # Empty DB -> 404 PROFILE_NOT_FOUND
        missing = await client.get("/v1/profile", headers=_auth_headers())
        assert missing.status_code == 404
        assert missing.json()["error_code"] == "PROFILE_NOT_FOUND"

        put_resp = await client.put(
            "/v1/profile",
            headers=_auth_headers(),
            json={
                "full_name": "Aarav Sharma",
                "email": "aarav.sharma@example.in",
                "phone": "+91-9876543210",
                "target_titles": ["Senior Software Engineer"],
                "preferred_locations": {"cities": ["Bangalore", "Gurgaon"], "remote_india": True},
                "experience_level": "Senior",
                "min_salary_inr": 3200000,
                "exclusions": ["BadCo"],
            },
        )
        assert put_resp.status_code == 200
        profile_data = put_resp.json()
        assert profile_data["profile"]["preferred_locations"]["cities"] == [
            "Bengaluru",
            "Gurugram",
        ]

        resume_bytes = (FIXTURES_DIR / "valid_18_bullets.txt").read_bytes()
        upload_1 = await client.post(
            "/v1/profile/resume/upload",
            headers={**_auth_headers(), "Idempotency-Key": "upload-18-key"},
            files={"file": ("valid_18_bullets.txt", resume_bytes, "text/plain")},
        )
        assert upload_1.status_code == 200
        body_1 = upload_1.json()
        assert body_1["bullet_count"] == 18

        # Replay with same Idempotency-Key returns identical bullet UUIDs
        upload_2 = await client.post(
            "/v1/profile/resume/upload",
            headers={**_auth_headers(), "Idempotency-Key": "upload-18-key"},
            json={"raw_text": "Experience\nOtherCo (2025)\n- Should not overwrite on replay."},
        )
        assert upload_2.status_code == 200
        assert [b["id"] for b in upload_2.json()["bullets"]] == [b["id"] for b in body_1["bullets"]]

        get_resp = await client.get("/v1/profile", headers=_auth_headers())
        assert get_resp.status_code == 200
        assert get_resp.json()["bullet_count"] == 18
        assert get_resp.json()["profile"]["source_blob_path"].endswith("valid_18_bullets.txt")


async def test_FR001_AC2_integration_corrupt_uploads_preserve_preferences_in_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """FR-001.AC2: Corrupt PDF/DOCX/fake PDF/>10MB uploads fail cleanly without mutating DB-001."""
    db_path = tmp_path / "preserve_prefs.db"
    settings = _build_settings(monkeypatch, db_path=db_path, blob_dir=tmp_path / "blobs")
    app = create_app(settings, storage=temp_storage, clock=FrozenClock(FROZEN_NOW))

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        await client.put(
            "/v1/profile",
            headers=_auth_headers(),
            json={
                "full_name": "Kavya Iyer",
                "email": "kavya.iyer@example.in",
                "phone": "+91-9811112222",
                "target_titles": ["Staff Backend Engineer"],
                "preferred_locations": {"cities": ["Bengaluru"], "remote_india": False},
                "experience_level": "Lead",
                "min_salary_inr": 4500000,
                "exclusions": ["NoSpam"],
            },
        )
        valid_docx = (FIXTURES_DIR / "valid_resume.docx").read_bytes()
        ok_upload = await client.post(
            "/v1/profile/resume/upload",
            headers=_auth_headers(),
            files={
                "file": (
                    "valid_resume.docx",
                    valid_docx,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
        assert ok_upload.status_code == 200
        baseline = (await client.get("/v1/profile", headers=_auth_headers())).json()

        bad_cases: list[tuple[str, bytes, int, str]] = [
            (
                "corrupt_resume.pdf",
                (FIXTURES_DIR / "corrupt_resume.pdf").read_bytes(),
                422,
                "INVALID_RESUME_FILE",
            ),
            (
                "fake_pdf_text.pdf",
                (FIXTURES_DIR / "fake_pdf_text.pdf").read_bytes(),
                422,
                "INVALID_RESUME_FILE",
            ),
            ("corrupt.docx", b"PK\x03\x04corrupt-docx-bytes", 422, "INVALID_RESUME_FILE"),
            ("oversized.txt", b"a" * (MAX_UPLOAD_BYTES + 1), 413, "FILE_TOO_LARGE"),
        ]
        for fname, content, expected_status, expected_code in bad_cases:
            resp = await client.post(
                "/v1/profile/resume/upload",
                headers=_auth_headers(),
                files={"file": (fname, content, "application/octet-stream")},
            )
            assert resp.status_code == expected_status
            assert resp.json()["error_code"] == expected_code

        after = (await client.get("/v1/profile", headers=_auth_headers())).json()
        assert after == baseline


async def test_FR009_AC2_clear_all_personal_data_under_5s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """FR-009.AC2 + NFR-003 + EVT-007: Wipes DB-001 (VACUUM), blobs, and fans out EVT-007 in <5s."""
    db_path = tmp_path / "clear_all.db"
    peer_urls = (
        "discovery-service=http://127.0.0.1:8002/internal/events,"
        "pack-service=http://127.0.0.1:8003/internal/events,"
        "tracker-service=http://127.0.0.1:8004/internal/events,"
        "email-sync-service=http://127.0.0.1:8005/internal/events,"
        "notification-service=http://127.0.0.1:8006/internal/events,"
        "outreach-service=http://127.0.0.1:8007/internal/events"
    )
    settings = _build_settings(
        monkeypatch,
        db_path=db_path,
        blob_dir=tmp_path / "blobs",
        peer_urls=peer_urls,
    )

    received_events: list[dict[str, Any]] = []

    def peer_handler(request: httpx.Request) -> httpx.Response:
        received_events.append(
            {
                "url": str(request.url),
                "headers": dict(request.headers),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(200, json={"status": "cleared"})

    peer_client = httpx.AsyncClient(transport=httpx.MockTransport(peer_handler))
    event_bus = InMemoryEventBus()
    app = create_app(
        settings,
        storage=temp_storage,
        clock=FrozenClock(FROZEN_NOW),
        event_bus=event_bus,
        peer_http_client=peer_client,
    )

    correlation_id = "01950000-0000-7000-8000-00000000c1ea"
    async with (
        peer_client,
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        await client.put(
            "/v1/profile",
            headers=_auth_headers(correlation_id),
            json={
                "full_name": "Rohan Verma",
                "email": "rohan.verma@example.in",
                "phone": "+91-9822223333",
                "target_titles": ["Senior Software Engineer"],
                "preferred_locations": {"cities": ["Bengaluru"], "remote_india": True},
                "experience_level": "Senior",
                "min_salary_inr": 3500000,
                "exclusions": [],
            },
        )
        upload_resp = await client.post(
            "/v1/profile/resume/upload",
            headers={**_auth_headers(correlation_id), "Idempotency-Key": "clear-test-key"},
            files={
                "file": (
                    "valid_resume.pdf",
                    (FIXTURES_DIR / "valid_resume.pdf").read_bytes(),
                    "application/pdf",
                )
            },
        )
        assert upload_resp.status_code == 200
        stored_blob_rel = (
            (await client.get("/v1/profile", headers=_auth_headers()))
            .json()["profile"]["source_blob_path"]
            .removeprefix("blobs/profile/")
        )
        assert len(temp_storage.read_blob(stored_blob_rel)) > 0

        wall_start = monotonic()
        clear_resp = await client.post(
            "/v1/data/clear-all",
            headers=_auth_headers(correlation_id),
            json={"confirm": True},
        )
        wall_elapsed = monotonic() - wall_start

        assert clear_resp.status_code == 200
        clear_body = clear_resp.json()
        assert clear_body["elapsed_ms"] < 5000
        assert wall_elapsed < 5.0
        assert clear_body["cleared_services"] == [
            "profile-service",
            "discovery-service",
            "pack-service",
            "tracker-service",
            "email-sync-service",
            "notification-service",
            "outreach-service",
        ]

        # Verify all 6 peer services received EVT-007 with session & correlation headers
        assert len(received_events) == 6
        for item in received_events:
            assert item["headers"]["x-jobgers-session"] == SESSION_SECRET
            assert item["headers"]["x-correlation-id"] == correlation_id
            uuid.UUID(item["headers"]["event-id"])
            assert item["body"]["correlation_id"] == correlation_id
            assert item["body"]["requested_at"] == "2026-03-01T10:00:00Z"

        # Verify TempStorage blobs wiped
        with pytest.raises(DomainError) as blob_exc:
            temp_storage.read_blob(stored_blob_rel)
        assert blob_exc.value.code == "BLOB_NOT_FOUND"

        # Verify DB-001 tables are completely empty after DELETE + VACUUM
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            for table in (
                "master_profiles",
                "resume_bullets",
                "outbox_events",
                "upload_idempotency",
            ):
                count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                assert count == 0

        # Verify GET /v1/profile returns 404 after wipe
        after_get = await client.get("/v1/profile", headers=_auth_headers())
        assert after_get.status_code == 404


async def test_API003_partial_clear_error_and_clean_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    temp_storage: TempStorage,
) -> None:
    """API-003: Unreachable peer returns 500 PARTIAL_CLEAR_ERROR and succeeds cleanly on retry."""
    db_path = tmp_path / "partial_clear.db"
    peer_urls = (
        "discovery-service=http://127.0.0.1:8002/internal/events,"
        "tracker-service=http://127.0.0.1:8004/internal/events"
    )
    settings = _build_settings(
        monkeypatch,
        db_path=db_path,
        blob_dir=tmp_path / "blobs",
        peer_urls=peer_urls,
    )

    tracker_healthy = False

    def flaky_peer_handler(request: httpx.Request) -> httpx.Response:
        if ":8004" in str(request.url) and not tracker_healthy:
            return httpx.Response(503, json={"error": "temporarily down"})
        return httpx.Response(200, json={"status": "cleared"})

    peer_client = httpx.AsyncClient(transport=httpx.MockTransport(flaky_peer_handler))
    app = create_app(
        settings,
        storage=temp_storage,
        clock=FrozenClock(FROZEN_NOW),
        peer_http_client=peer_client,
    )

    async with (
        peer_client,
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8001",
        ) as client,
    ):
        first = await client.post(
            "/v1/data/clear-all",
            headers=_auth_headers(),
            json={"confirm": True},
        )
        assert first.status_code == 500
        err = first.json()
        assert err["error_code"] == "PARTIAL_CLEAR_ERROR"
        assert "tracker-service" in err["detail"]
        assert "tracker-service" in err["details"]["failed_services"]

        tracker_healthy = True
        retry = await client.post(
            "/v1/data/clear-all",
            headers=_auth_headers(),
            json={"confirm": True},
        )
        assert retry.status_code == 200
        assert retry.json()["cleared_services"] == [
            "profile-service",
            "discovery-service",
            "tracker-service",
        ]
