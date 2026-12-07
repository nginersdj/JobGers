"""Integration tests for SVC-003 DB-003 (SQLite WAL, Alembic), API-007/008, and EVT-002/007."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock, LocalFsStorage
from jobgers_shared.ids import new_uuid7

from contracts.fakes.profile_fake import (
    create_seeded_master_profile,
    create_seeded_resume_bullets,
)
from services.pack.adapters.db.repository import create_sqlite_engine
from services.pack.adapters.llm.fake_llm import DeterministicFakeLLM
from services.pack.api.main import create_app
from services.pack.application.config import PackSettings
from services.pack.domain.entities import (
    JobListingSnapshot,
    MasterBullet,
    MasterProfileSnapshot,
)
from services.pack.ports.document_renderer import DocumentRenderer, FakePdfRenderer

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
SESSION_SECRET = "test-session-secret-ph07"
FROZEN_NOW = datetime(2026, 4, 2, 9, 30, 0, tzinfo=UTC)


class _StubProfileClient:
    def __init__(self) -> None:
        prof = create_seeded_master_profile()
        bullets = tuple(
            MasterBullet(
                id=b.id,
                profile_id=b.profile_id,
                section_type=b.section_type,
                org_or_title=b.org_or_title,
                date_range=b.date_range,
                content_text=b.content_text,
                skills_tags=tuple(b.skills_tags),
                sort_order=b.sort_order,
            )
            for b in create_seeded_resume_bullets()
        )
        self._snapshot = MasterProfileSnapshot(
            id=prof.id,
            full_name=prof.full_name,
            email=prof.email,
            phone=prof.phone,
            target_titles=tuple(prof.target_titles),
            experience_level=prof.experience_level,
            bullets=bullets,
        )

    async def get_master_profile(self, correlation_id: str | None = None) -> MasterProfileSnapshot:
        del correlation_id
        return self._snapshot


class _StubDiscoveryClient:
    def __init__(self, jobs: dict[str, JobListingSnapshot]) -> None:
        self._jobs = jobs

    async def get_job_listing(
        self, job_listing_id: str, correlation_id: str | None = None
    ) -> JobListingSnapshot | None:
        del correlation_id
        return self._jobs.get(job_listing_id)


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
    jobs: dict[str, JobListingSnapshot],
    db_name: str = "pack.db",
    renderer: DocumentRenderer | None = None,
    auto_create_tables: bool = False,
) -> tuple[FastAPI, Path, Path]:
    db_path = tmp_path / db_name
    db_path.parent.mkdir(parents=True, exist_ok=True)
    blob_dir = tmp_path / "blobs"
    if not auto_create_tables:
        command.upgrade(_alembic_config(db_path), "head")

    monkeypatch.setenv("PACK_DB_PATH", str(db_path))
    monkeypatch.setenv("PACK_BLOB_DIR", str(blob_dir))
    monkeypatch.setenv("AI_PROVIDER", "fake")
    monkeypatch.setenv("AI_MODEL", "fake-deterministic-v1")
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")

    settings = PackSettings()
    app = create_app(
        settings,
        clock=FrozenClock(FROZEN_NOW),
        profile_client=_StubProfileClient(),
        discovery_client=_StubDiscoveryClient(jobs),
        llm_provider=DeterministicFakeLLM(model="fake-deterministic-v1"),
        document_renderer=renderer or FakePdfRenderer(),
        storage=LocalFsStorage(blob_dir),
        auto_create_tables=auto_create_tables,
    )
    return app, db_path, blob_dir


# ---------------------------------------------------------------------------
# DB-003 Alembic Migration & SQLite WAL Verification
# ---------------------------------------------------------------------------


async def test_DB003_alembic_migration_and_sqlite_wal_mode(tmp_path: Path) -> None:
    db_path = tmp_path / "alembic_pack.db"
    command.upgrade(_alembic_config(db_path), "head")

    engine = create_sqlite_engine(db_path)
    async with engine.connect() as conn:
        journal = (await conn.exec_driver_sql("PRAGMA journal_mode;")).scalar_one()
        fk = (await conn.exec_driver_sql("PRAGMA foreign_keys;")).scalar_one()
        assert str(journal).lower() == "wal"
        assert fk == 1
    await engine.dispose()

    with closing(sqlite3.connect(db_path)) as raw_conn:
        tables = {
            row[0]
            for row in raw_conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"application_packs", "ai_usage_records", "processed_events"}.issubset(tables)

        # Verify UNIQUE(job_listing_id, version_num) constraint
        job_id = new_uuid7()
        now_iso = FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ")
        raw_conn.execute(
            """
            INSERT INTO application_packs (
                id, job_listing_id, version_num, status, selected_bullet_ids_json,
                resume_tex_source, cover_letter_text, recommended_skills_json,
                guidance_prompt, pdf_blob_path, llm_provider_used, token_cost_usd, created_at
            ) VALUES (?, ?, 1, 'Ready', '[]', 'tex', 'cl', '[]', NULL, NULL, 'fake', 0.0, ?)
            """,
            (new_uuid7(), job_id, now_iso),
        )
        with pytest.raises(sqlite3.IntegrityError):
            raw_conn.execute(
                """
                INSERT INTO application_packs (
                    id, job_listing_id, version_num, status, selected_bullet_ids_json,
                    resume_tex_source, cover_letter_text, recommended_skills_json,
                    guidance_prompt, pdf_blob_path, llm_provider_used, token_cost_usd, created_at
                ) VALUES (?, ?, 1, 'Ready', '[]', 'tex', 'cl', '[]', NULL, NULL, 'fake', 0.0, ?)
                """,
                (new_uuid7(), job_id, now_iso),
            )
        raw_conn.commit()


# ---------------------------------------------------------------------------
# FR-005.AC2 & EC-005: Unreadable JD Prompts Manual Paste
# ---------------------------------------------------------------------------


async def test_FR005_AC2_unreadable_jd_prompts_manual_paste(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = new_uuid7()
    jobs = {
        job_id: JobListingSnapshot(
            id=job_id,
            company="Razorpay",
            title="Senior Backend Engineer",
            location_india="Bengaluru",
            job_url=f"https://boards.greenhouse.io/razorpay/jobs/{job_id}",
            description_text="   ",
        )
    }
    app, _db_path, _blob_dir = _build_integration_app(tmp_path, monkeypatch, jobs=jobs)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        empty_resp = await client.post(
            "/v1/packs/generate",
            headers=_auth_headers(),
            json={"job_listing_id": job_id},
        )
        assert empty_resp.status_code == 422
        empty_body = empty_resp.json()
        assert empty_body["error_code"] == "JD_UNREADABLE"

        manual_resp = await client.post(
            "/v1/packs/generate",
            headers=_auth_headers(),
            json={
                "job_listing_id": job_id,
                "manual_jd_text": "Build scalable Python & Kafka payment pipelines in Bengaluru.",
            },
        )
        assert manual_resp.status_code == 201
        pack_body = manual_resp.json()
        assert pack_body["job_listing_id"] == job_id
        assert pack_body["version_num"] == 1
        assert pack_body["status"] == "Ready"
        assert len(pack_body["selected_bullet_ids"]) >= 1

        # Regenerating after manual_jd_text succeeds using cached JD, and EVT-007 wipes it
        regen_resp = await client.post(
            f"/v1/packs/{pack_body['id']}/regenerate",
            headers=_auth_headers(),
            json={"guidance": "Emphasize Kafka reliability and Python"},
        )
        assert regen_resp.status_code == 201
        regen_body = regen_resp.json()
        assert regen_body["version_num"] == 2
        assert regen_body["status"] == "Edited"

        evt7_id = new_uuid7()
        clear_resp = await client.post(
            "/internal/events",
            headers=_auth_headers(),
            json={
                "event_id": evt7_id,
                "event_type": "workspace.data_clear_requested.v1",
                "correlation_id": new_uuid7(),
                "payload": {
                    "event_id": evt7_id,
                    "correlation_id": new_uuid7(),
                    "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
                },
            },
        )
        assert clear_resp.status_code == 200
        assert not (_blob_dir / "jd" / f"{job_id}.txt").exists()


# ---------------------------------------------------------------------------
# FR-006.AC1 & SM-003: Regenerate (<=300 chars), Edit & Revert Versions
# ---------------------------------------------------------------------------


async def test_FR006_AC1_regenerate_and_revert_preserves_prior_version(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = new_uuid7()
    jobs = {
        job_id: JobListingSnapshot(
            id=job_id,
            company="Flipkart",
            title="Staff Software Engineer",
            location_india="Bengaluru",
            job_url=f"https://boards.greenhouse.io/flipkart/jobs/{job_id}",
            description_text="Lead distributed systems, Python, and Kafka architecture.",
        )
    }
    app, _db_path, _blob_dir = _build_integration_app(tmp_path, monkeypatch, jobs=jobs)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        gen_resp = await client.post(
            "/v1/packs/generate",
            headers=_auth_headers(),
            json={"job_listing_id": job_id},
        )
        assert gen_resp.status_code == 201
        v1 = gen_resp.json()
        pack_id = v1["id"]
        assert v1["version_num"] == 1
        assert v1["status"] == "Ready"

        # Guidance > 300 chars rejected with 422
        too_long_resp = await client.post(
            f"/v1/packs/{pack_id}/regenerate",
            headers=_auth_headers(),
            json={"guidance": "x" * 301},
        )
        assert too_long_resp.status_code == 422

        # Valid guidance <= 300 chars creates v2
        regen_resp = await client.post(
            f"/v1/packs/{pack_id}/regenerate",
            headers=_auth_headers(),
            json={"guidance": "Emphasize distributed systems and Kafka leadership"},
        )
        assert regen_resp.status_code == 201
        v2 = regen_resp.json()
        assert v2["version_num"] == 2
        assert v2["status"] == "Edited"
        assert v2["guidance_prompt"] == "Emphasize distributed systems and Kafka leadership"

        # Direct PATCH edit creates v3
        patch_resp = await client.patch(
            f"/v1/packs/{pack_id}",
            headers=_auth_headers(),
            json={
                "resume_tex_source": "\\documentclass{article}\\begin{document}V3\\end{document}",
                "cover_letter_text": "Manually edited v3 cover letter.",
                "recommended_skills": ["python", "kafka"],
            },
        )
        assert patch_resp.status_code == 200
        v3 = patch_resp.json()
        assert v3["version_num"] == 3
        assert v3["status"] == "Edited"
        assert v3["cover_letter_text"] == "Manually edited v3 cover letter."

        # Revert v3 -> v2
        revert_to_v2 = await client.post(
            f"/v1/packs/{pack_id}/revert",
            headers=_auth_headers(),
        )
        assert revert_to_v2.status_code == 200
        assert revert_to_v2.json()["version_num"] == 2
        assert revert_to_v2.json()["guidance_prompt"] == (
            "Emphasize distributed systems and Kafka leadership"
        )

        # Revert v2 -> v1
        revert_to_v1 = await client.post(
            f"/v1/packs/{pack_id}/revert",
            headers=_auth_headers(),
        )
        assert revert_to_v1.status_code == 200
        assert revert_to_v1.json()["version_num"] == 1
        assert revert_to_v1.json()["cover_letter_text"] == v1["cover_letter_text"]

        # Revert on v1 -> 409 NO_PRIOR_VERSION
        no_prior = await client.post(
            f"/v1/packs/{pack_id}/revert",
            headers=_auth_headers(),
        )
        assert no_prior.status_code == 409
        assert no_prior.json()["error_code"] == "NO_PRIOR_VERSION"


# ---------------------------------------------------------------------------
# FR-006.AC2 & AC3: Export PDF & .tex Fallback on Render Error
# ---------------------------------------------------------------------------


async def test_FR006_AC2_AC3_export_pdf_and_tex_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = new_uuid7()
    jobs = {
        job_id: JobListingSnapshot(
            id=job_id,
            company="CRED",
            title="Senior Platform Engineer",
            location_india="Bengaluru",
            job_url=f"https://jobs.lever.co/cred/{job_id}",
            description_text="Own Python observability and reliability platforms.",
        )
    }

    # 1. Success path with FakePdfRenderer
    ok_app, _db_path, blob_dir = _build_integration_app(
        tmp_path / "pdf_ok",
        monkeypatch,
        jobs=jobs,
        renderer=FakePdfRenderer(fail_pdf=False),
    )
    async with (
        ok_app.router.lifespan_context(ok_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=ok_app),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        pack = (
            await client.post(
                "/v1/packs/generate",
                headers=_auth_headers(),
                json={"job_listing_id": job_id},
            )
        ).json()
        pack_id = pack["id"]

        pdf_resp = await client.post(
            f"/v1/packs/{pack_id}/export/pdf",
            headers=_auth_headers(),
        )
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"].startswith("application/pdf")
        assert pdf_resp.content.startswith(b"%PDF-")

        fetched = (await client.get(f"/v1/packs/{pack_id}", headers=_auth_headers())).json()
        assert fetched["status"] == "Exported"
        assert fetched["pdf_blob_path"] is not None
        assert (blob_dir / fetched["pdf_blob_path"]).is_file()

    # 2. Failure path returns 500 PDF_RENDER_FAILED with .tex fallback details
    fail_app, _fail_db, _fail_blobs = _build_integration_app(
        tmp_path / "pdf_fail",
        monkeypatch,
        jobs=jobs,
        renderer=FakePdfRenderer(fail_pdf=True),
    )
    async with (
        fail_app.router.lifespan_context(fail_app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=fail_app),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        pack = (
            await client.post(
                "/v1/packs/generate",
                headers=_auth_headers(),
                json={"job_listing_id": job_id},
            )
        ).json()
        pack_id = pack["id"]

        err_resp = await client.post(
            f"/v1/packs/{pack_id}/export/pdf",
            headers=_auth_headers(),
        )
        assert err_resp.status_code == 500
        err_body = err_resp.json()
        assert err_body["error_code"] == "PDF_RENDER_FAILED"
        assert err_body["details"] is not None
        assert "tex_source" in err_body["details"]
        assert "tex_fallback_url" in err_body["details"]


# ---------------------------------------------------------------------------
# EVT-002 & EVT-007: Idempotent Event Handling & Full DB-003/Blob Wipe
# ---------------------------------------------------------------------------


async def test_EVT002_and_EVT007_idempotent_event_handling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = new_uuid7()
    jobs = {
        job_id: JobListingSnapshot(
            id=job_id,
            company="Zerodha",
            title="Systems Engineer",
            location_india="Bengaluru",
            job_url=f"https://zerodha.com/careers/jobs/{job_id}",
            description_text="Build low-latency Python order routing systems.",
        )
    }
    app, db_path, blob_dir = _build_integration_app(tmp_path, monkeypatch, jobs=jobs)

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8003",
        ) as client,
    ):
        # 1. EVT-002 discovery.job_approved.v1 (idempotent across duplicate event_id)
        evt2_id = new_uuid7()
        evt2_payload = {
            "event_id": evt2_id,
            "event_type": "discovery.job_approved.v1",
            "correlation_id": new_uuid7(),
            "payload": {
                "event_id": evt2_id,
                "correlation_id": new_uuid7(),
                "job_listing_id": job_id,
                "company": "Zerodha",
                "title": "Systems Engineer",
            },
        }
        r1 = await client.post("/internal/events", headers=_auth_headers(), json=evt2_payload)
        r2 = await client.post("/internal/events", headers=_auth_headers(), json=evt2_payload)
        assert r1.status_code in {200, 202}
        assert r2.status_code in {200, 202}
        assert r1.json()["status"] == "processed"
        assert r2.json()["status"] == "duplicate"

        with closing(sqlite3.connect(db_path)) as conn:
            cnt = conn.execute(
                "SELECT COUNT(*) FROM processed_events WHERE event_id = ?",
                (evt2_id,),
            ).fetchone()[0]
            assert cnt == 1

        # 2. Generate & export a pack so DB-003 rows and PDF blob exist
        gen = await client.post(
            "/v1/packs/generate",
            headers=_auth_headers(),
            json={"job_listing_id": job_id},
        )
        assert gen.status_code == 201
        pack_id = gen.json()["id"]
        exp = await client.post(f"/v1/packs/{pack_id}/export/pdf", headers=_auth_headers())
        assert exp.status_code == 200
        assert any(blob_dir.rglob("*.pdf"))

        # 3. EVT-007 workspace.data_clear_requested.v1 wipes DB-003 rows and PDF blobs
        evt7_id = new_uuid7()
        evt7_payload = {
            "event_id": evt7_id,
            "event_type": "workspace.data_clear_requested.v1",
            "correlation_id": new_uuid7(),
            "payload": {
                "event_id": evt7_id,
                "correlation_id": new_uuid7(),
                "requested_at": FROZEN_NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        }
        clear_1 = await client.post("/internal/events", headers=_auth_headers(), json=evt7_payload)
        clear_2 = await client.post("/internal/events", headers=_auth_headers(), json=evt7_payload)
        assert clear_1.status_code in {200, 202}
        assert clear_2.status_code in {200, 202}

        with closing(sqlite3.connect(db_path)) as conn:
            pack_count = conn.execute("SELECT COUNT(*) FROM application_packs").fetchone()[0]
            usage_count = conn.execute("SELECT COUNT(*) FROM ai_usage_records").fetchone()[0]
            assert pack_count == 0
            assert usage_count == 0

        assert list(blob_dir.rglob("*.pdf")) == []

        get_after_clear = await client.get(f"/v1/packs/{pack_id}", headers=_auth_headers())
        assert get_after_clear.status_code == 404
        assert get_after_clear.json()["error_code"] == "PACK_NOT_FOUND"
