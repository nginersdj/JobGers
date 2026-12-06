"""Integration tests for SVC-006 DB-006 (SQLite WAL, Alembic), UC-015/UC-016, and EVT-007."""

from __future__ import annotations

import contextlib
import io
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

import httpx
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import REDACTED, configure_logging, get_logger
from sqlalchemy import text

from services.notification.adapters.db.repository import create_sqlite_engine
from services.notification.api.main import create_app
from services.notification.application.config import NotificationSettings
from services.notification.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_FETCH_COMPLETED,
    EVENT_SILENT_FOLLOWUP_DUE,
)

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
SESSION_SECRET = "test-session-secret-ph04"
FROZEN_NOW = datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC)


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


def _create_integration_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "notification.db",
    clock: FrozenClock | None = None,
    auto_create_tables: bool = True,
) -> tuple[FastAPI, Path]:
    db_path = tmp_path / db_name
    monkeypatch.setenv("NOTIFICATION_DB_PATH", str(db_path))
    monkeypatch.setenv("NOTIFICATION_RETENTION_DAYS", "90")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")
    settings = NotificationSettings()
    app = create_app(
        settings,
        clock=clock or FrozenClock(FROZEN_NOW),
        auto_create_tables=auto_create_tables,
    )
    return app, db_path


def _table_row_counts(db_path: Path) -> dict[str, int]:
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("notifications", "dedup_windows", "processed_events")
        }


async def test_DB006_alembic_upgrade_downgrade_and_wal_pragmas(tmp_path: Path) -> None:
    """DB-006: Alembic migrates empty DB cleanly, adds indexes, and enables WAL pragmas."""
    db_path = tmp_path / "alembic_notification.db"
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
        "notifications",
        "dedup_windows",
        "processed_events",
        "alembic_version",
    }.issubset(tables)
    assert "ix_notifications_active_order" in indexes
    assert "ix_dedup_windows_com_type" in indexes

    engine = create_sqlite_engine(db_path)
    try:
        async with engine.connect() as async_conn:
            journal_mode = (await async_conn.execute(text("PRAGMA journal_mode"))).scalar_one()
            foreign_keys = (await async_conn.execute(text("PRAGMA foreign_keys"))).scalar_one()
            assert str(journal_mode).lower() == "wal"
            assert int(foreign_keys) == 1
    finally:
        await engine.dispose()

    command.downgrade(cfg, "base")
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        remaining = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
    assert "notifications" not in remaining
    assert "dedup_windows" not in remaining
    assert "processed_events" not in remaining

    command.upgrade(cfg, "head")


async def test_EVT007_notification_wipe(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EVT-007 / SEC-005: Wipes all DB-006 tables + VACUUM <1s for envelope and flat payloads."""
    db_path = tmp_path / "wipe_notification.db"
    command.upgrade(_alembic_config(db_path), "head")

    app, _ = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="wipe_notification.db",
        auto_create_tables=False,
    )
    headers = _auth_headers()

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8006",
        ) as client,
    ):

        async def _seed_rows() -> None:
            r1 = await client.post(
                "/internal/events",
                headers=headers,
                json={
                    "event_id": new_uuid7(),
                    "event_type": EVENT_FETCH_COMPLETED,
                    "correlation_id": new_uuid7(),
                    "occurred_at": "2026-03-15T10:00:00Z",
                    "payload": {
                        "run_id": new_uuid7(),
                        "new_unique_count": 22,
                        "below_target_20": False,
                        "failed_sources": [],
                    },
                },
            )
            assert r1.status_code == 200
            r2 = await client.post(
                "/internal/events",
                headers=headers,
                json={
                    "event_id": new_uuid7(),
                    "event_type": EVENT_SILENT_FOLLOWUP_DUE,
                    "correlation_id": new_uuid7(),
                    "occurred_at": "2026-03-15T10:00:01Z",
                    "payload": {
                        "tracked_application_id": new_uuid7(),
                        "company": "Swiggy",
                        "role_title": "Backend Engineer",
                        "days_silent": 15,
                    },
                },
            )
            assert r2.status_code == 200

        # 1. Wipe via OutboxEvent envelope
        await _seed_rows()
        before_counts = _table_row_counts(db_path)
        assert before_counts == {"notifications": 2, "dedup_windows": 2, "processed_events": 2}

        t0 = monotonic()
        wipe_envelope_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "event_type": EVENT_DATA_CLEAR_REQUESTED,
                "correlation_id": new_uuid7(),
                "occurred_at": "2026-03-15T10:05:00Z",
                "payload": {"requested_at": "2026-03-15T10:05:00Z"},
            },
        )
        elapsed_envelope = monotonic() - t0
        assert wipe_envelope_resp.status_code == 200
        assert wipe_envelope_resp.json()["status"] == "wiped"
        assert elapsed_envelope < 1.0
        assert _table_row_counts(db_path) == {
            "notifications": 0,
            "dedup_windows": 0,
            "processed_events": 0,
        }

        # 2. Wipe via flat EVT-007 payload (SVC-001 HttpDataClearFanout format)
        await _seed_rows()
        assert _table_row_counts(db_path) == {
            "notifications": 2,
            "dedup_windows": 2,
            "processed_events": 2,
        }

        t1 = monotonic()
        wipe_flat_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "requested_at": "2026-03-15T10:06:00Z",
            },
        )
        elapsed_flat = monotonic() - t1
        assert wipe_flat_resp.status_code == 200
        assert wipe_flat_resp.json()["status"] == "wiped"
        assert elapsed_flat < 1.0
        assert _table_row_counts(db_path) == {
            "notifications": 0,
            "dedup_windows": 0,
            "processed_events": 0,
        }


async def test_UC015_UC016_db_persistence_pagination_prune_and_latency(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """UC-015/UC-016: Cursor pagination (30), unread_only, read-all, dismiss, 90d prune, <200ms."""
    clock = FrozenClock(FROZEN_NOW)
    app, _ = _create_integration_app(tmp_path, monkeypatch, clock=clock)
    headers = _auth_headers()

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8006",
        ) as client,
    ):
        # Seed 35 notifications with distinct timestamps so ordering is deterministic
        created_ids: list[str] = []
        for idx in range(35):
            clock.advance(seconds=1)
            resp = await client.post(
                "/internal/events",
                headers=headers,
                json={
                    "event_id": new_uuid7(),
                    "event_type": EVENT_FETCH_COMPLETED,
                    "correlation_id": new_uuid7(),
                    "occurred_at": clock.now_utc().isoformat(),
                    "payload": {
                        "run_id": f"run-{idx}",
                        "new_unique_count": idx + 1,
                        "below_target_20": idx < 19,
                        "failed_sources": [],
                    },
                },
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["status"] == "created"
            created_ids.append(data["notification_id"])

        # Page 1: default limit=30, latency <200 ms
        t_list = monotonic()
        page1_resp = await client.get("/v1/notifications", headers=headers)
        list_elapsed_ms = (monotonic() - t_list) * 1000.0
        assert page1_resp.status_code == 200
        assert list_elapsed_ms < 200.0
        page1 = page1_resp.json()
        assert page1["unread_count"] == 35
        assert len(page1["items"]) == 30
        assert page1["next_cursor"] is not None

        # Page 2: follow next_cursor -> remaining 5 items, no overlap
        page2_resp = await client.get(
            "/v1/notifications",
            headers=headers,
            params={"cursor": page1["next_cursor"]},
        )
        assert page2_resp.status_code == 200
        page2 = page2_resp.json()
        assert len(page2["items"]) == 5
        assert page2["next_cursor"] is None
        p1_ids = {item["id"] for item in page1["items"]}
        p2_ids = {item["id"] for item in page2["items"]}
        assert p1_ids.isdisjoint(p2_ids)
        assert p1_ids | p2_ids == set(created_ids)

        # Invalid cursor returns 400 INVALID_CURSOR
        bad_cursor = await client.get(
            "/v1/notifications",
            headers=headers,
            params={"cursor": "not-valid-base64!!!"},
        )
        assert bad_cursor.status_code == 400
        assert bad_cursor.json()["error_code"] == "INVALID_CURSOR"

        # Dismiss newest item (<200 ms)
        newest_id = page1["items"][0]["id"]
        t_dismiss = monotonic()
        dismiss_resp = await client.patch(
            f"/v1/notifications/{newest_id}/dismiss",
            headers=headers,
        )
        dismiss_elapsed_ms = (monotonic() - t_dismiss) * 1000.0
        assert dismiss_resp.status_code == 200
        assert dismiss_elapsed_ms < 200.0
        assert dismiss_resp.json()["is_dismissed"] is True
        assert dismiss_resp.json()["is_read"] is True

        # Dismiss unknown ID returns 404 NOTIFICATION_NOT_FOUND
        missing_dismiss = await client.patch(
            f"/v1/notifications/{new_uuid7()}/dismiss",
            headers=headers,
        )
        assert missing_dismiss.status_code == 404
        assert missing_dismiss.headers["content-type"].startswith("application/problem+json")
        assert missing_dismiss.json()["error_code"] == "NOTIFICATION_NOT_FOUND"

        # Mark all read -> unread_count becomes 0; unread_only returns empty list
        read_all_resp = await client.post("/v1/notifications/read-all", headers=headers)
        assert read_all_resp.status_code == 200
        assert read_all_resp.json()["marked_read"] == 34

        unread_resp = await client.get(
            "/v1/notifications",
            headers=headers,
            params={"unread_only": "true"},
        )
        assert unread_resp.status_code == 200
        assert unread_resp.json()["unread_count"] == 0
        assert unread_resp.json()["items"] == []

        # 90-day retention pruning: advance 91 days, seed 1 fresh notification, prune
        clock.advance(days=91)
        fresh_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "event_type": EVENT_FETCH_COMPLETED,
                "correlation_id": new_uuid7(),
                "occurred_at": clock.now_utc().isoformat(),
                "payload": {
                    "run_id": "run-fresh",
                    "new_unique_count": 25,
                    "below_target_20": False,
                    "failed_sources": [],
                },
            },
        )
        assert fresh_resp.status_code == 200
        fresh_id = fresh_resp.json()["notification_id"]

        pruned_count = await app.state.notification_service.prune_expired()
        assert pruned_count == 35

        after_prune = await client.get("/v1/notifications", headers=headers)
        assert after_prune.status_code == 200
        assert [item["id"] for item in after_prune.json()["items"]] == [fresh_id]


async def test_SEC002_no_pii_or_secrets_in_structured_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-002: Structured logs never leak PII or secrets and redact sensitive fields."""
    log_buffer = io.StringIO()
    app, _ = _create_integration_app(tmp_path, monkeypatch, db_name="pii_audit.db")
    headers = _auth_headers()

    pii_sender = "private.recruiter@secretcompany.in"
    pii_subject = "Confidential compensation package 55 LPA"

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8006",
        ) as client,
    ):
        configure_logging("notification-service", level="INFO", stream=log_buffer)

        ingest_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "event_type": "email.ambiguous_flagged.v1",
                "correlation_id": new_uuid7(),
                "occurred_at": "2026-03-15T10:00:00Z",
                "payload": {
                    "email_event_id": new_uuid7(),
                    "sender": pii_sender,
                    "subject": pii_subject,
                    "candidate_company": "SecretCompany",
                    "candidate_app_ids": [new_uuid7()],
                },
            },
        )
        assert ingest_resp.status_code == 200
        notif_id = ingest_resp.json()["notification_id"]

        assert (await client.get("/v1/notifications", headers=headers)).status_code == 200
        assert (await client.post("/v1/notifications/read-all", headers=headers)).status_code == 200
        assert (
            await client.patch(f"/v1/notifications/{notif_id}/dismiss", headers=headers)
        ).status_code == 200

    # Direct scrub_sensitive_fields check
    get_logger("services.notification.audit_check").info(
        "sensitive_field_probe",
        api_key="sk-secret-notif-999",
        password="notif-password-secret",
        token="tok-notif-secret",
        email_body="private email body content",
        resume_text="private resume bullet text",
    )

    logs = log_buffer.getvalue()
    assert logs.strip()
    assert pii_sender not in logs
    assert pii_subject not in logs
    assert SESSION_SECRET not in logs
    assert "sk-secret-notif-999" not in logs
    assert "notif-password-secret" not in logs
    assert "tok-notif-secret" not in logs
    assert "private email body content" not in logs
    assert "private resume bullet text" not in logs
    assert REDACTED in logs
