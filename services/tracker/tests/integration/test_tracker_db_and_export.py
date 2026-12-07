"""Integration tests for SVC-004 DB-004 (SQLite WAL + FTS5), export, NFR-001, and SEC-003/005."""

from __future__ import annotations

import csv
import io
import sqlite3
from collections.abc import Sequence
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from time import monotonic

import httpx
import openpyxl  # type: ignore[import-untyped]
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.ids import new_uuid7
from jobgers_shared.logging import configure_logging, get_logger
from jobgers_shared.outbox import InMemoryEventBus

from services.tracker.adapters.db.repository import create_sqlite_engine
from services.tracker.application.config import TrackerSettings
from services.tracker.domain.entities import (
    EVENT_EMAIL_STATUS_DETECTED,
    EVENT_SILENT_FOLLOWUP_DUE,
    PackMetadataSnapshot,
)

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
SESSION_SECRET = "test-session-secret-ph09"
FROZEN_NOW = datetime(2026, 4, 20, 10, 0, 0, tzinfo=UTC)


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

    async def get_pack_metadata(
        self,
        pack_id: str,
        correlation_id: str | None = None,
    ) -> PackMetadataSnapshot | None:
        del correlation_id
        return self.packs.get(pack_id)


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


def _build_integration_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "tracker.db",
    clock: FrozenClock | None = None,
    event_bus: InMemoryEventBus | None = None,
    auto_create_tables: bool = False,
) -> tuple[FastAPI, Path, FrozenClock, InMemoryEventBus]:
    db_path = tmp_path / db_name
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if not auto_create_tables:
        command.upgrade(_alembic_config(db_path), "head")

    monkeypatch.setenv("TRACKER_DB_PATH", str(db_path))
    monkeypatch.setenv("TRACKER_SILENT_DAYS", "14")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("LOG_LEVEL", "INFO")

    resolved_clock = clock or FrozenClock(FROZEN_NOW)
    resolved_bus = event_bus or InMemoryEventBus()
    from services.tracker.api.main import create_app

    settings = TrackerSettings()
    app = create_app(
        settings,
        clock=resolved_clock,
        discovery_client=_StubDiscoveryClient(),
        pack_client=_StubPackClient(),
        event_bus=resolved_bus,
        auto_create_tables=auto_create_tables,
    )
    return app, db_path, resolved_clock, resolved_bus


async def test_DB004_alembic_migration_and_sqlite_wal_mode(tmp_path: Path) -> None:
    """DB-004: Alembic upgrade/downgrade/upgrade + SQLite WAL + FTS5 triggers."""
    db_path = tmp_path / "alembic_tracker.db"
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
        objects: Sequence[tuple[str]] = raw_conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'trigger')"
        ).fetchall()
        names = {row[0] for row in objects}
        assert {
            "tracked_applications",
            "tracked_applications_fts",
            "tracked_applications_fts_ai",
            "tracked_applications_fts_ad",
            "tracked_applications_fts_au",
            "outbox_events",
            "processed_events",
            "application_idempotency",
        }.issubset(names)


async def test_FR007_AC3_export_xlsx_and_csv_valid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-007.AC3, DEC-022: Export valid .xlsx (openpyxl) & .csv with date filters & 400 check."""
    app, _db_path, _clock, _bus = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="export.db",
    )
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        app1 = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={
                    "company": "Swiggy",
                    "role_title": "Data Engineer",
                    "applied_at": "2026-04-01T09:00:00Z",
                    "job_url": "https://careers.swiggy.com/de",
                    "notes": "SQL + Spark round",
                },
            )
        ).json()
        app2 = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={
                    "company": "Swiggy",
                    "role_title": "Analytics Engineer",
                    "applied_at": "2026-04-05T09:00:00Z",
                    "job_url": "https://careers.swiggy.com/ae",
                },
            )
        ).json()
        app3 = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={
                    "company": "Razorpay",
                    "role_title": "Staff Backend Engineer",
                    "applied_at": "2026-04-10T09:00:00Z",
                },
            )
        ).json()

        # Promote app1 to Interview
        patch_resp = await client.patch(
            f"/v1/applications/{app1['id']}",
            headers=headers,
            json={"status": "Interview"},
        )
        assert patch_resp.status_code == 200

        # 1. Full XLSX export parsed with openpyxl
        xlsx_resp = await client.get(
            "/v1/applications/export",
            headers=headers,
            params={"format": "xlsx"},
        )
        assert xlsx_resp.status_code == 200
        assert (
            xlsx_resp.headers["content-type"]
            == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert ".xlsx" in xlsx_resp.headers.get("content-disposition", "")

        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content))
        ws = wb.active
        assert ws is not None
        xlsx_rows = list(ws.iter_rows(values_only=True))
        assert xlsx_rows[0] == (
            "id",
            "company",
            "role_title",
            "status",
            "applied_at",
            "last_status_change_at",
            "job_url",
            "application_pack_id",
            "job_listing_id",
            "notes",
        )
        assert len(xlsx_rows) == 4  # header + 3 applications
        by_id_xlsx = {str(r[0]): r for r in xlsx_rows[1:]}
        assert set(by_id_xlsx.keys()) == {app1["id"], app2["id"], app3["id"]}
        assert by_id_xlsx[app1["id"]][3] == "Interview"
        assert by_id_xlsx[app1["id"]][9] == "SQL + Spark round"
        assert by_id_xlsx[app2["id"]][3] == "Applied"

        # 2. Full CSV export parsed with stdlib csv.reader
        csv_resp = await client.get(
            "/v1/applications/export",
            headers=headers,
            params={"format": "csv"},
        )
        assert csv_resp.status_code == 200
        assert csv_resp.headers["content-type"].startswith("text/csv")
        csv_rows = list(csv.reader(io.StringIO(csv_resp.content.decode("utf-8"))))
        assert len(csv_rows) == 4
        assert csv_rows[0][0:4] == ["id", "company", "role_title", "status"]

        # 3. Date-range filtered export (from_date / to_date) returns only Apr 5 Swiggy AE row
        filtered_xlsx = await client.get(
            "/v1/applications/export",
            headers=headers,
            params={
                "format": "xlsx",
                "from_date": "2026-04-03T00:00:00Z",
                "to_date": "2026-04-08T00:00:00Z",
            },
        )
        assert filtered_xlsx.status_code == 200
        wb_filtered = openpyxl.load_workbook(io.BytesIO(filtered_xlsx.content))
        ws_filtered = wb_filtered.active
        assert ws_filtered is not None
        filtered_rows = list(ws_filtered.iter_rows(values_only=True))
        assert len(filtered_rows) == 2
        assert filtered_rows[1][0] == app2["id"]

        # 4. Unsupported format returns 400 UNSUPPORTED_FORMAT
        bad_fmt = await client.get(
            "/v1/applications/export",
            headers=headers,
            params={"format": "pdf"},
        )
        assert bad_fmt.status_code == 400
        assert bad_fmt.json()["error_code"] == "UNSUPPORTED_FORMAT"


async def test_NFR001_500_row_fts5_search_under_3s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """NFR-001, NFR-006: 500 tracked apps in DB-004 FTS5 search & pagination < 3s."""
    app, db_path, _clock, _bus = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="nfr001_500.db",
    )
    headers = _auth_headers(correlation_id=new_uuid7())

    # Bulk seed 500 rows directly into DB-004 (FTS5 triggers keep virtual table synced)
    seed_rows: list[tuple[str, str, str, str, str, str | None, str, str]] = []
    base_dt = datetime(2026, 1, 1, 9, 0, 0, tzinfo=UTC)
    target_ids: list[str] = []
    for idx in range(500):
        row_id = new_uuid7()
        applied_iso = (base_dt + timedelta(minutes=idx)).strftime("%Y-%m-%dT%H:%M:%S.000000Z")
        if idx in (123, 345):
            company = "Swiggy"
            role = "Principal Data Engineer" if idx == 123 else "Analytics Engineer"
            notes: str | None = "Kafka streaming pipeline benchmark"
            target_ids.append(row_id)
        else:
            company = f"TechCorp-{idx}"
            role = f"Software Engineer {idx}"
            notes = f"Standard application notes {idx}"
        seed_rows.append((row_id, company, role, applied_iso, "Applied", notes, "[]", applied_iso))

    with closing(sqlite3.connect(db_path)) as conn:
        conn.executemany(
            """
            INSERT INTO tracked_applications (
                id, company, role_title, applied_at, status, notes,
                timeline_json, last_status_change_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            seed_rows,
        )
        conn.commit()

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        started = monotonic()

        # FTS5 query on company
        q_company = await client.get(
            "/v1/applications",
            headers=headers,
            params={"q": "Swiggy"},
        )
        assert q_company.status_code == 200
        company_items = q_company.json()["items"]
        assert {item["id"] for item in company_items} == set(target_ids)

        # FTS5 query on notes
        q_notes = await client.get(
            "/v1/applications",
            headers=headers,
            params={"q": "Kafka"},
        )
        assert q_notes.status_code == 200
        assert {item["id"] for item in q_notes.json()["items"]} == set(target_ids)

        # Pure punctuation FTS5 query handled gracefully without 500
        q_punct = await client.get(
            "/v1/applications",
            headers=headers,
            params={"q": "***"},
        )
        assert q_punct.status_code == 200
        assert q_punct.json()["items"] == []

        # Full cursor pagination across all 500 rows (default limit=50 -> 10 pages)
        collected_ids: list[str] = []
        cursor: str | None = None
        pages = 0
        while True:
            params: dict[str, str | int] = {"limit": 50}
            if cursor is not None:
                params["cursor"] = cursor
            page_resp = await client.get("/v1/applications", headers=headers, params=params)
            assert page_resp.status_code == 200
            body = page_resp.json()
            collected_ids.extend(item["id"] for item in body["items"])
            pages += 1
            cursor = body["next_cursor"]
            if cursor is None:
                break

        elapsed = monotonic() - started
        assert pages == 10
        assert len(collected_ids) == 500
        assert len(set(collected_ids)) == 500
        assert elapsed < 3.0


async def test_FR011_AC2_insights_end_to_end_and_evt005_outbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-011.AC2, EVT-003, EVT-005: HTTP /v1/insights persists outbox & emits EVT-005."""
    clock = FrozenClock(FROZEN_NOW)
    bus = InMemoryEventBus()
    app, db_path, _clock, _bus = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="insights.db",
        clock=clock,
        event_bus=bus,
    )
    corr_id = new_uuid7()
    headers = _auth_headers(correlation_id=corr_id)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        # Create two Applied rows, then advance clock 15 days for the first by creating it earlier
        clock.set(FROZEN_NOW - timedelta(days=15))
        silent_app = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={
                    "company": "PhonePe",
                    "role_title": "Backend Engineer",
                    "applied_at": (FROZEN_NOW - timedelta(days=15)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
            )
        ).json()

        clock.set(FROZEN_NOW - timedelta(days=2))
        _recent_app = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={
                    "company": "Flipkart",
                    "role_title": "Platform Engineer",
                    "applied_at": (FROZEN_NOW - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
            )
        ).json()

        clock.set(FROZEN_NOW)
        insights_resp = await client.get("/v1/insights", headers=headers)
        assert insights_resp.status_code == 200
        insights = insights_resp.json()
        assert insights["total_applications"] == 2
        assert insights["min_threshold_met"] is False
        assert insights["by_status"] == {"Applied": 2}
        assert insights["response_rate_pct"] == 0.0
        assert len(insights["silent_applications"]) == 1
        assert insights["silent_applications"][0]["id"] == silent_app["id"]
        assert insights["silent_applications"][0]["days_since_update"] == 15

        # Verify EVT-005 published via EventBus AND persisted in outbox_events
        assert len(bus.published) == 1
        assert bus.published[0].event_type == EVENT_SILENT_FOLLOWUP_DUE
        assert bus.published[0].payload["tracked_application_id"] == silent_app["id"]
        assert bus.published[0].payload["days_silent"] == 15
        assert len(bus.dispatched) == 1

        with closing(sqlite3.connect(db_path)) as conn:
            outbox_rows = conn.execute("SELECT event_id, event_type FROM outbox_events").fetchall()
            assert len(outbox_rows) == 1
            assert outbox_rows[0][1] == EVENT_SILENT_FOLLOWUP_DUE

        # Deliver EVT-003 for PhonePe -> status moves to UnderReview, no longer silent
        evt003_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "event_type": EVENT_EMAIL_STATUS_DETECTED,
                "correlation_id": corr_id,
                "occurred_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "payload": {
                    "tracked_application_id": silent_app["id"],
                    "new_status": "UnderReview",
                    "email_date": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "subject": "PhonePe application update",
                    "snippet": "Your profile is under review by our hiring team.",
                    "manual": False,
                },
            },
        )
        assert evt003_resp.status_code == 200
        assert evt003_resp.json()["status"] == "processed"

        insights_after = (await client.get("/v1/insights", headers=headers)).json()
        assert insights_after["silent_applications"] == []
        assert insights_after["by_status"] == {"UnderReview": 1, "Applied": 1}
        assert insights_after["response_rate_pct"] == 50.0


async def test_SEC005_evt007_wipe_and_individual_delete(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-005, EVT-007: Individual DELETE and EVT-007 full wipe + VACUUM leave 0 rows."""
    clock = FrozenClock(FROZEN_NOW)
    app, db_path, _clock, _bus = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="wipe.db",
        clock=clock,
    )
    headers = _auth_headers(correlation_id=new_uuid7(), idempotency_key="wipe-idem-1")

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        clock.set(FROZEN_NOW - timedelta(days=15))
        app_a = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={"company": "Groww", "role_title": "Backend Engineer"},
            )
        ).json()
        app_b = (
            await client.post(
                "/v1/applications",
                headers=_auth_headers(correlation_id=new_uuid7()),
                json={"company": "Kite", "role_title": "Platform Engineer"},
            )
        ).json()
        clock.set(FROZEN_NOW)

        # Trigger outbox row creation via /v1/insights
        assert (await client.get("/v1/insights", headers=_auth_headers())).status_code == 200

        # Individual delete of app_a
        del_resp = await client.delete(
            f"/v1/applications/{app_a['id']}",
            headers=_auth_headers(),
        )
        assert del_resp.status_code == 200
        assert del_resp.json() == {"deleted": True}

        del_again = await client.delete(
            f"/v1/applications/{app_a['id']}",
            headers=_auth_headers(),
        )
        assert del_again.status_code == 404
        assert del_again.json()["error_code"] == "APPLICATION_NOT_FOUND"

        # Remaining app_b is still present before EVT-007 wipe
        remaining = (await client.get("/v1/applications", headers=_auth_headers())).json()
        assert [item["id"] for item in remaining["items"]] == [app_b["id"]]

        # Send flat EVT-007 payload on /internal/events
        evt007_id = new_uuid7()
        wipe_resp = await client.post(
            "/internal/events",
            headers=_auth_headers(),
            json={
                "event_id": evt007_id,
                "correlation_id": new_uuid7(),
                "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        assert wipe_resp.status_code == 200
        assert wipe_resp.json() == {"status": "wiped", "event_id": evt007_id}

        # Duplicate EVT-007 is idempotent
        wipe_dup = await client.post(
            "/internal/events",
            headers=_auth_headers(),
            json={
                "event_id": evt007_id,
                "correlation_id": new_uuid7(),
                "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        )
        assert wipe_dup.status_code == 200
        assert wipe_dup.json() == {"status": "duplicate", "event_id": evt007_id}

    with closing(sqlite3.connect(db_path)) as conn:
        for table in (
            "tracked_applications",
            "tracked_applications_fts",
            "outbox_events",
            "application_idempotency",
        ):
            count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            assert count == 0, f"Expected 0 rows in {table}, found {count}"
        processed_count = conn.execute("SELECT COUNT(*) FROM processed_events").fetchone()[0]
        assert processed_count == 1


async def test_SEC003_no_pii_in_logs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SEC-002/SEC-003: Notes, email bodies/subjects/snippets, and secrets never appear in logs."""
    log_stream = io.StringIO()
    configure_logging("tracker-service-test", stream=log_stream)
    logger = get_logger("services.tracker.test")

    secret_notes = "CONFIDENTIAL_NOTE_SALARY_95LPA_REFERRAL_PRIYA"
    secret_subject = "CONFIDENTIAL_EMAIL_SUBJECT_OFFER_LETTER"
    secret_snippet = "CONFIDENTIAL_EMAIL_SNIPPET_COMPENSATION"
    secret_api_key = "sk-secret-tracker-key-do-not-log"

    logger.info(
        "tracker_security_probe",
        api_key=secret_api_key,
        token="bearer-secret-tracker-token",
        email_body="Confidential email body text",
        resume_text="Confidential resume text",
    )

    app, _db_path, _clock, _bus = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="sec_logs.db",
    )
    # Reconfigure stream after create_app() calls configure_logging()
    configure_logging("tracker-service-test", stream=log_stream)
    headers = _auth_headers(correlation_id=new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        created = (
            await client.post(
                "/v1/applications",
                headers=headers,
                json={
                    "company": "Swiggy",
                    "role_title": "Data Engineer",
                    "notes": secret_notes,
                },
            )
        ).json()

        await client.patch(
            f"/v1/applications/{created['id']}",
            headers=headers,
            json={"status": "Interview", "notes": secret_notes},
        )
        await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "tracked_application_id": created["id"],
                "new_status": "Offer",
                "email_date": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "subject": secret_subject,
                "snippet": secret_snippet,
                "manual": False,
            },
        )
        await client.get(
            "/v1/applications/export",
            headers=headers,
            params={"format": "csv"},
        )

    logged_output = log_stream.getvalue()
    assert secret_notes not in logged_output
    assert secret_subject not in logged_output
    assert secret_snippet not in logged_output
    assert secret_api_key not in logged_output
    assert "bearer-secret-tracker-token" not in logged_output
    assert "Confidential email body text" not in logged_output
    assert "Confidential resume text" not in logged_output
    assert "[REDACTED]" in logged_output


async def test_FR007_save_failed_500_and_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Tech PRD §17.3, §8.2: Persistence error returns 500 SAVE_FAILED and retries cleanly."""
    app, db_path, _clock, _bus = _build_integration_app(
        tmp_path,
        monkeypatch,
        db_name="save_failed.db",
    )
    corr_id = new_uuid7()
    headers = _auth_headers(correlation_id=corr_id)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8004",
        ) as client,
    ):
        # 1. Seed initial persisted application
        created_resp = await client.post(
            "/v1/applications",
            headers=headers,
            json={
                "company": "Swiggy",
                "role_title": "Data Engineer",
                "notes": "Initial persisted note",
            },
        )
        assert created_resp.status_code == 201
        created = created_resp.json()

        # 2. Simulate transient DB write failures on UPDATE and INSERT via SQLite triggers
        with closing(sqlite3.connect(db_path)) as conn:
            conn.execute(
                """
                CREATE TRIGGER fail_once_update
                BEFORE UPDATE ON tracked_applications
                BEGIN
                    SELECT RAISE(ABORT, 'simulated transient update failure');
                END;
                """
            )
            conn.execute(
                """
                CREATE TRIGGER fail_once_insert
                BEFORE INSERT ON tracked_applications
                BEGIN
                    SELECT RAISE(ABORT, 'simulated transient insert failure');
                END;
                """
            )
            conn.commit()

        # 3. PATCH fails -> 500 RFC 7807 ProblemDetails (SAVE_FAILED) & prior state stays intact
        patch_fail = await client.patch(
            f"/v1/applications/{created['id']}",
            headers=headers,
            json={"status": "Interview", "notes": "Unsaved draft note"},
        )
        assert patch_fail.status_code == 500
        assert "application/problem+json" in patch_fail.headers.get("content-type", "")
        patch_problem = patch_fail.json()
        assert patch_problem["status"] == 500
        assert patch_problem["error_code"] == "SAVE_FAILED"
        assert patch_problem["correlation_id"] == corr_id

        listed_after_fail = (await client.get("/v1/applications", headers=headers)).json()["items"]
        assert len(listed_after_fail) == 1
        assert listed_after_fail[0]["status"] == "Applied"
        assert listed_after_fail[0]["notes"] == "Initial persisted note"
        assert len(listed_after_fail[0]["timeline"]) == 1

        # 4. POST with Idempotency-Key fails -> 500 SAVE_FAILED & does not poison idempotency cache
        idem_headers = _auth_headers(correlation_id=corr_id, idempotency_key="retry-create-1")
        post_fail = await client.post(
            "/v1/applications",
            headers=idem_headers,
            json={"company": "Razorpay", "role_title": "Backend Engineer"},
        )
        assert post_fail.status_code == 500
        assert "application/problem+json" in post_fail.headers.get("content-type", "")
        assert post_fail.json()["error_code"] == "SAVE_FAILED"

        # 5. Recover DB and retry both PATCH and POST cleanly
        with closing(sqlite3.connect(db_path)) as conn:
            conn.execute("DROP TRIGGER fail_once_update;")
            conn.execute("DROP TRIGGER fail_once_insert;")
            conn.commit()

        patch_retry = await client.patch(
            f"/v1/applications/{created['id']}",
            headers=headers,
            json={"status": "Interview", "notes": "Unsaved draft note"},
        )
        assert patch_retry.status_code == 200
        assert patch_retry.json()["status"] == "Interview"
        assert patch_retry.json()["notes"] == "Unsaved draft note"

        post_retry = await client.post(
            "/v1/applications",
            headers=idem_headers,
            json={"company": "Razorpay", "role_title": "Backend Engineer"},
        )
        assert post_retry.status_code == 201
        assert post_retry.json()["company"] == "Razorpay"

        final_items = (await client.get("/v1/applications", headers=headers)).json()["items"]
        assert len(final_items) == 2
