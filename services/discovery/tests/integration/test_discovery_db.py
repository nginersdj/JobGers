"""Integration tests for SVC-002 DB-002 (SQLite WAL + FTS5, Alembic), UC-004..006, EVT-007."""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from fastapi import FastAPI
from jobgers_shared.core_ports import FrozenClock
from jobgers_shared.ids import new_uuid7
from jobgers_shared.outbox import InMemoryEventBus

from contracts.fakes.profile_fake import ProfileFake
from services.discovery.api.main import create_app
from services.discovery.application.config import DiscoverySettings
from services.discovery.application.use_cases import DiscoveryService
from services.discovery.domain.entities import (
    EVENT_DATA_CLEAR_REQUESTED,
    EVENT_FETCH_COMPLETED,
    EVENT_INTEGRATION_ISSUE,
    EVENT_JOB_APPROVED,
    JobSource,
    RawDiscoveredJob,
    SearchPreferences,
    SourceType,
)
from services.discovery.ports.job_source import (
    ALL_SOURCE_TYPES,
    JobSourceRegistry,
    RecordedFixtureJobSource,
    SourceFetchPermanentError,
)
from services.discovery.ports.profile_client import ProfileClient

SERVICE_ROOT = Path(__file__).resolve().parents[2]
ALEMBIC_INI = SERVICE_ROOT / "migrations" / "alembic.ini"
SESSION_SECRET = "test-session-secret-ph05"
FROZEN_NOW = datetime(2026, 3, 15, 10, 0, 0, tzinfo=UTC)


class _ProfileFakeClient(ProfileClient):
    """Test adapter wrapping SVC-001 ProfileFake as SVC-002 ProfileClient."""

    def __init__(self, profile_fake: ProfileFake | None = None) -> None:
        self._fake = profile_fake or ProfileFake(seeded=True)

    async def get_preferences(self, correlation_id: str | None = None) -> SearchPreferences:
        del correlation_id
        prof = self._fake.get_profile().profile
        return SearchPreferences(
            target_titles=tuple(prof.target_titles),
            cities=tuple(prof.preferred_locations.cities),
            remote_india=prof.preferred_locations.remote_india,
            experience_level=prof.experience_level,
            min_salary_inr=prof.min_salary_inr,
            exclusions=tuple(prof.exclusions),
        )


class _RoutingJobSource:
    """PORT-002 test adapter supporting per-source behaviors (spy, blocking, failing, fixtures)."""

    source_types: frozenset[SourceType] = ALL_SOURCE_TYPES

    def __init__(
        self,
        *,
        fixtures_by_source_id: dict[str, list[RawDiscoveredJob]] | None = None,
        fallback: RecordedFixtureJobSource | None = None,
        failing_source_ids: set[str] | None = None,
        permanent_fail_ids: set[str] | None = None,
        gate_event: asyncio.Event | None = None,
        started_event: asyncio.Event | None = None,
        per_source_gates: dict[str, asyncio.Event] | None = None,
    ) -> None:
        self.fixtures = fixtures_by_source_id or {}
        self._fallback = fallback or RecordedFixtureJobSource()
        self.failing_ids = failing_source_ids or set()
        self.permanent_fail_ids = permanent_fail_ids or set()
        self._gate_event = gate_event
        self._started_event = started_event
        self.per_source_gates = per_source_gates if per_source_gates is not None else {}
        self.search_calls: list[str] = []

    async def search(
        self,
        source: JobSource,
        preferences: SearchPreferences,
    ) -> list[RawDiscoveredJob]:
        self.search_calls.append(source.id)
        if self._started_event is not None:
            self._started_event.set()
        if self._gate_event is not None:
            await self._gate_event.wait()
        source_gate = self.per_source_gates.get(source.id)
        if source_gate is not None:
            await source_gate.wait()
        if source.id in self.permanent_fail_ids:
            raise SourceFetchPermanentError(f"HTTP 404 Not Found for {source.source_url}")
        if source.id in self.failing_ids:
            raise ConnectionError(f"Network drop while fetching {source.company_name}")
        if source.id in self.fixtures:
            return list(self.fixtures[source.id])
        return await self._fallback.search(source, preferences)


def _alembic_config(db_path: Path) -> AlembicConfig:
    cfg = AlembicConfig(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(ALEMBIC_INI.parent))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    return cfg


def _auth_headers(
    correlation_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, str]:
    headers = {"X-Jobgers-Session": SESSION_SECRET}
    if correlation_id is not None:
        headers["X-Correlation-ID"] = correlation_id
    if idempotency_key is not None:
        headers["Idempotency-Key"] = idempotency_key
    return headers


def _create_integration_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    db_name: str = "discovery.db",
    clock: FrozenClock | None = None,
    source_registry: JobSourceRegistry | None = None,
    event_bus: InMemoryEventBus | None = None,
    profile_client: ProfileClient | None = None,
    daily_target_max: int = 30,
    source_max_retries: int = 0,
    auto_create_tables: bool = True,
) -> tuple[FastAPI, Path, InMemoryEventBus]:
    db_path = tmp_path / db_name
    monkeypatch.setenv("DISCOVERY_DB_PATH", str(db_path))
    monkeypatch.setenv("DISCOVERY_DAILY_TARGET_MAX", str(daily_target_max))
    monkeypatch.setenv("DISCOVERY_DEDUP_DAYS", "60")
    monkeypatch.setenv("DISCOVERY_ARCHIVE_DAYS", "14")
    monkeypatch.setenv("DISCOVERY_SOURCE_MAX_RETRIES", str(source_max_retries))
    monkeypatch.setenv("JOBGERS_SESSION_SECRET", SESSION_SECRET)
    monkeypatch.setenv("JOBGERS_LOG_LEVEL", "INFO")

    settings = DiscoverySettings()
    bus = event_bus or InMemoryEventBus()
    registry = source_registry or JobSourceRegistry()
    if not registry.supported_types():
        registry.register(RecordedFixtureJobSource())

    app = create_app(
        settings,
        clock=clock or FrozenClock(FROZEN_NOW),
        profile_client=profile_client or _ProfileFakeClient(),
        source_registry=registry,
        event_bus=bus,
        auto_create_tables=auto_create_tables,
    )
    return app, db_path, bus


def _get_service(app: FastAPI) -> DiscoveryService:
    svc = app.state.discovery_service
    assert isinstance(svc, DiscoveryService)
    return svc


def _table_row_counts(db_path: Path) -> dict[str, int]:
    tables = (
        "job_sources",
        "job_listings",
        "job_listings_fts",
        "outbox_events",
        "processed_events",
        "source_idempotency",
    )
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        return {
            table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in tables
        }


async def test_BR003_manual_only_and_single_run_mutex(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """BR-003, FR-003.AC1-AC3, EC-001: Zero auto-fetch, 422 no sources, 409 mutex, partial save."""
    gate = asyncio.Event()
    started = asyncio.Event()
    adapter = _RoutingJobSource(gate_event=gate, started_event=started)
    registry = JobSourceRegistry()
    registry.register(adapter)

    app, _db_path, _bus = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="br003.db",
        source_registry=registry,
    )
    headers = _auth_headers(new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        # 1. Zero background auto-fetch on startup
        assert adapter.search_calls == []

        # 2. Fetch with no active sources -> 422 NO_ACTIVE_SOURCES
        no_src = await client.post("/v1/discovery/fetch", headers=headers, json={})
        assert no_src.status_code == 422
        assert no_src.json()["error_code"] == "NO_ACTIVE_SOURCES"

        # 3. Create 2 active sources (source 1 healthy, source 2 will fail mid-fetch)
        s1_resp = await client.post(
            "/v1/sources",
            headers=headers,
            json={
                "source_type": "greenhouse",
                "company_name": "Razorpay",
                "source_url": "https://boards.greenhouse.io/razorpay",
            },
        )
        assert s1_resp.status_code == 201
        s1_id = s1_resp.json()["id"]

        s2_resp = await client.post(
            "/v1/sources",
            headers=headers,
            json={
                "source_type": "career_page",
                "company_name": "BrokenCo",
                "source_url": "https://careers.brokenco.in/jobs",
            },
        )
        assert s2_resp.status_code == 201
        s2_id = s2_resp.json()["id"]

        # Configure source 1 to return 2 jobs and source 2 to drop mid-fetch (EC-001)
        adapter.fixtures[s1_id] = [
            RawDiscoveredJob(
                title="Staff Engineer",
                company="Razorpay",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/razorpay/jobs/1",
                source_id=s1_id,
                source_type="greenhouse",
                description_text="Payments platform",
            ),
            RawDiscoveredJob(
                title="Senior Backend Engineer",
                company="Razorpay",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/razorpay/jobs/2",
                source_id=s1_id,
                source_type="greenhouse",
                description_text="Ledger systems",
            ),
        ]
        adapter.failing_ids.add(s2_id)

        # 4. Trigger manual fetch -> 202 Accepted, then concurrent -> 409 FETCH_ALREADY_RUNNING
        fetch_resp = await client.post("/v1/discovery/fetch", headers=headers, json={})
        assert fetch_resp.status_code == 202
        run_id = fetch_resp.json()["run_id"]

        await started.wait()
        conflict_resp = await client.post("/v1/discovery/fetch", headers=headers, json={})
        assert conflict_resp.status_code == 409
        assert conflict_resp.json()["error_code"] == "FETCH_ALREADY_RUNNING"

        # Unblock fetch and await completion
        gate.set()
        await _get_service(app).await_active_run()

        run_resp = await client.get(f"/v1/discovery/runs/{run_id}", headers=headers)
        assert run_resp.status_code == 200
        run_data = run_resp.json()
        assert run_data["status"] == "completed"
        assert run_data["new_unique_count"] == 2
        assert len(run_data["partial_errors"]) == 1
        assert "BrokenCo" in run_data["partial_errors"][0]

        # 5. EC-001: listings already collected from source 1 are preserved in DB-002
        jobs_resp = await client.get("/v1/jobs", headers=headers)
        assert jobs_resp.status_code == 200
        assert len(jobs_resp.json()["items"]) == 2


async def test_FR002_max_50_sources_and_5_fail_circuit_breaker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-002.AC1-AC2, SM-001: Max 50 sources, 409 dup, Idempotency-Key, 5-fail + EVT-006."""
    # Part A: 50 source cap, duplicate URL, Idempotency-Key replay
    app_cap, _db_cap, _bus_cap = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="fr002_cap.db",
    )
    async with (
        app_cap.router.lifespan_context(app_cap),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_cap),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        idem_headers = _auth_headers(new_uuid7(), idempotency_key="idem-source-1")
        first = await client.post(
            "/v1/sources",
            headers=idem_headers,
            json={
                "source_type": "greenhouse",
                "company_name": "Company-0",
                "source_url": "https://boards.greenhouse.io/company0",
            },
        )
        assert first.status_code == 201
        replay = await client.post(
            "/v1/sources",
            headers=idem_headers,
            json={
                "source_type": "greenhouse",
                "company_name": "Company-0",
                "source_url": "https://boards.greenhouse.io/company0",
            },
        )
        assert replay.status_code == 201
        assert replay.json()["id"] == first.json()["id"]

        # Duplicate URL (with trailing slash & uppercase host) -> 409 DUPLICATE_SOURCE_URL
        dup = await client.post(
            "/v1/sources",
            headers=_auth_headers(),
            json={
                "source_type": "greenhouse",
                "company_name": "Company-0 Dup",
                "source_url": "https://BOARDS.GREENHOUSE.IO/company0/",
            },
        )
        assert dup.status_code == 409
        assert dup.json()["error_code"] == "DUPLICATE_SOURCE_URL"

        # Fill remaining 49 sources (total = 50)
        for idx in range(1, 50):
            resp = await client.post(
                "/v1/sources",
                headers=_auth_headers(),
                json={
                    "source_type": "career_page",
                    "company_name": f"Company-{idx}",
                    "source_url": f"https://careers.company{idx}.in/jobs",
                },
            )
            assert resp.status_code == 201

        # 51st source rejected with 422 MAX_SOURCES_EXCEEDED
        over_limit = await client.post(
            "/v1/sources",
            headers=_auth_headers(),
            json={
                "source_type": "career_page",
                "company_name": "Company-50",
                "source_url": "https://careers.company50.in/jobs",
            },
        )
        assert over_limit.status_code == 422
        assert over_limit.json()["error_code"] == "MAX_SOURCES_EXCEEDED"

    # Part B: 5-failure circuit breaker sets NeedsAttention + emits EVT-006 without blocking others
    adapter = _RoutingJobSource()
    registry = JobSourceRegistry()
    registry.register(adapter)
    app_cb, _db_cb, bus_cb = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="fr002_cb.db",
        source_registry=registry,
        source_max_retries=0,
    )
    headers = _auth_headers(new_uuid7())

    async with (
        app_cb.router.lifespan_context(app_cb),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_cb),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        healthy_resp = await client.post(
            "/v1/sources",
            headers=headers,
            json={
                "source_type": "greenhouse",
                "company_name": "HealthyCorp",
                "source_url": "https://boards.greenhouse.io/healthycorp",
            },
        )
        failing_resp = await client.post(
            "/v1/sources",
            headers=headers,
            json={
                "source_type": "career_page",
                "company_name": "FlakyCorp",
                "source_url": "https://careers.flakycorp.in/jobs",
            },
        )
        healthy_id = healthy_resp.json()["id"]
        failing_id = failing_resp.json()["id"]
        adapter.failing_ids.add(failing_id)

        for run_num in range(1, 6):
            adapter.fixtures[healthy_id] = [
                RawDiscoveredJob(
                    title=f"Backend Engineer #{run_num}",
                    company="HealthyCorp",
                    location_india="Bengaluru",
                    job_url=f"https://boards.greenhouse.io/healthycorp/jobs/{run_num}",
                    source_id=healthy_id,
                    source_type="greenhouse",
                )
            ]
            trigger = await client.post("/v1/discovery/fetch", headers=headers, json={})
            assert trigger.status_code == 202
            await _get_service(app_cb).await_active_run()

        sources_list = (await client.get("/v1/sources", headers=headers)).json()["items"]
        by_id = {item["id"]: item for item in sources_list}
        assert by_id[healthy_id]["status"] == "Active"
        assert by_id[healthy_id]["consecutive_failures"] == 0
        assert by_id[failing_id]["status"] == "NeedsAttention"
        assert by_id[failing_id]["consecutive_failures"] == 5

        issue_events = [
            evt for evt in bus_cb.published if evt.event_type == EVENT_INTEGRATION_ISSUE
        ]
        assert len(issue_events) == 1
        assert issue_events[0].payload["target_name"] == "FlakyCorp"

        # Healthy source continued discovering jobs across all 5 runs
        jobs_list = (await client.get("/v1/jobs", headers=headers)).json()["items"]
        assert len(jobs_list) == 5


async def test_FR003_below_target_20_and_EC002_ats_tie_break(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-003.AC2 & EC-002: <20 sets below_target_20=true; LinkedIn vs Greenhouse keeps ATS."""
    adapter = _RoutingJobSource()
    registry = JobSourceRegistry()
    registry.register(adapter)

    app, _db_path, bus = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="fr003.db",
        source_registry=registry,
    )
    headers = _auth_headers(new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        li_src = (
            await client.post(
                "/v1/sources",
                headers=headers,
                json={
                    "source_type": "apify_linkedin",
                    "company_name": "LinkedIn India",
                    "source_url": "https://www.linkedin.com/jobs/search/?location=India",
                },
            )
        ).json()
        gh_src = (
            await client.post(
                "/v1/sources",
                headers=headers,
                json={
                    "source_type": "greenhouse",
                    "company_name": "Razorpay",
                    "source_url": "https://boards.greenhouse.io/razorpay",
                },
            )
        ).json()

        adapter.fixtures[li_src["id"]] = [
            RawDiscoveredJob(
                title="Senior Engineer",
                company="Razorpay Pvt. Ltd.",
                location_india="Bangalore",
                job_url="https://www.linkedin.com/jobs/view/999/?utm_source=feed",
                source_id=li_src["id"],
                source_type="apify_linkedin",
                description_text="LinkedIn summary",
            ),
            RawDiscoveredJob(
                title="Platform Engineer",
                company="Zepto",
                location_india="Mumbai",
                job_url="https://www.linkedin.com/jobs/view/888",
                source_id=li_src["id"],
                source_type="apify_linkedin",
                description_text="Zepto role",
            ),
        ]
        adapter.fixtures[gh_src["id"]] = [
            RawDiscoveredJob(
                title="Senior Engineer",
                company="Razorpay India",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/razorpay/jobs/4242",
                source_id=gh_src["id"],
                source_type="greenhouse",
                description_text="Official Greenhouse JD for Razorpay Senior Engineer.",
            ),
        ]

        fetch_resp = await client.post("/v1/discovery/fetch", headers=headers, json={})
        assert fetch_resp.status_code == 202
        await _get_service(app).await_active_run()

        # EC-002: 2 unique listings total (Razorpay deduplicated, preferring Greenhouse)
        jobs = (await client.get("/v1/jobs", headers=headers)).json()["items"]
        assert len(jobs) == 2
        razorpay_jobs = [j for j in jobs if "Razorpay" in j["company"]]
        assert len(razorpay_jobs) == 1
        assert razorpay_jobs[0]["source_id"] == gh_src["id"]
        assert razorpay_jobs[0]["job_url"] == "https://boards.greenhouse.io/razorpay/jobs/4242"

        # FR-003.AC2: <20 unique listings emits EVT-001 with below_target_20=True
        evt001 = [evt for evt in bus.published if evt.event_type == EVENT_FETCH_COMPLETED]
        assert len(evt001) == 1
        assert evt001[0].payload["new_unique_count"] == 2
        assert evt001[0].payload["below_target_20"] is True


async def test_EC002_non_ats_finishes_first_upgraded_by_ats(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EC-002: Non-ATS finishing before Greenhouse is upgraded to the official ATS listing."""
    gh_gate = asyncio.Event()
    adapter = _RoutingJobSource()
    registry = JobSourceRegistry()
    registry.register(adapter)

    app, _db_path, _bus = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="ec002_upgrade.db",
        source_registry=registry,
    )
    headers = _auth_headers(new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        li_src = (
            await client.post(
                "/v1/sources",
                headers=headers,
                json={
                    "source_type": "apify_linkedin",
                    "company_name": "LinkedIn India",
                    "source_url": "https://www.linkedin.com/jobs/search/?location=India",
                },
            )
        ).json()
        gh_src = (
            await client.post(
                "/v1/sources",
                headers=headers,
                json={
                    "source_type": "greenhouse",
                    "company_name": "Razorpay",
                    "source_url": "https://boards.greenhouse.io/razorpay",
                },
            )
        ).json()

        adapter.per_source_gates[gh_src["id"]] = gh_gate
        adapter.fixtures[li_src["id"]] = [
            RawDiscoveredJob(
                title="Senior Engineer",
                company="Razorpay Pvt. Ltd.",
                location_india="Bangalore",
                job_url="https://www.linkedin.com/jobs/view/999/?utm_source=feed",
                source_id=li_src["id"],
                source_type="apify_linkedin",
                description_text="LinkedIn summary",
            ),
        ]
        adapter.fixtures[gh_src["id"]] = [
            RawDiscoveredJob(
                title="Senior Engineer",
                company="Razorpay India",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/razorpay/jobs/4242",
                source_id=gh_src["id"],
                source_type="greenhouse",
                description_text="Official Greenhouse JD for Razorpay Senior Engineer.",
            ),
        ]

        fetch_resp = await client.post("/v1/discovery/fetch", headers=headers, json={})
        assert fetch_resp.status_code == 202

        # Wait until LinkedIn has already persisted its non-ATS listing in DB-002
        for _ in range(200):
            early_jobs = (await client.get("/v1/jobs", headers=headers)).json()["items"]
            if early_jobs:
                assert early_jobs[0]["source_id"] == li_src["id"]
                break
            await asyncio.sleep(0.01)
        else:
            gh_gate.set()
            pytest.fail("Timed out waiting for LinkedIn listing to persist before Greenhouse")

        gh_gate.set()
        await _get_service(app).await_active_run()

        final_jobs = (await client.get("/v1/jobs", headers=headers)).json()["items"]
        assert len(final_jobs) == 1
        assert final_jobs[0]["source_id"] == gh_src["id"]
        assert final_jobs[0]["job_url"] == "https://boards.greenhouse.io/razorpay/jobs/4242"
        assert (
            final_jobs[0]["description_text"]
            == "Official Greenhouse JD for Razorpay Senior Engineer."
        )


async def test_FR004_fts5_search_pagination_and_14_day_archive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FR-004.AC1-AC3, BR-005: FTS5 q search (incl. C++), cursor=30, approve EVT-002, archive."""
    dec_1 = datetime(2025, 12, 1, 9, 0, 0, tzinfo=UTC)
    clock = FrozenClock(dec_1)
    adapter = _RoutingJobSource()
    registry = JobSourceRegistry()
    registry.register(adapter)

    app, _db_path, bus = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="fr004.db",
        clock=clock,
        source_registry=registry,
        daily_target_max=50,
    )
    headers = _auth_headers(new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        src = (
            await client.post(
                "/v1/sources",
                headers=headers,
                json={
                    "source_type": "greenhouse",
                    "company_name": "Razorpay",
                    "source_url": "https://boards.greenhouse.io/razorpay",
                },
            )
        ).json()

        seeded_jobs: list[RawDiscoveredJob] = [
            RawDiscoveredJob(
                title="Senior C++ Systems Engineer",
                company="Razorpay",
                location_india="Bengaluru",
                job_url="https://boards.greenhouse.io/razorpay/jobs/cpp-0",
                source_id=src["id"],
                source_type="greenhouse",
                description_text="Low-latency C++ payment switch",
            )
        ]
        for idx in range(1, 35):
            seeded_jobs.append(
                RawDiscoveredJob(
                    title=f"Software Engineer {idx}",
                    company=f"FinTech-{idx}",
                    location_india="Bengaluru" if idx % 2 == 0 else "Mumbai",
                    job_url=f"https://boards.greenhouse.io/razorpay/jobs/se-{idx}",
                    source_id=src["id"],
                    source_type="greenhouse",
                )
            )
        adapter.fixtures[src["id"]] = seeded_jobs

        fetch = await client.post("/v1/discovery/fetch", headers=headers, json={})
        assert fetch.status_code == 202
        await _get_service(app).await_active_run()

        # 1. Default cursor pagination limit=30 returns 30 + next_cursor, page 2 returns 5
        page1 = (await client.get("/v1/jobs", headers=headers)).json()
        assert len(page1["items"]) == 30
        assert page1["next_cursor"] is not None

        page2 = (
            await client.get(
                "/v1/jobs",
                headers=headers,
                params={"cursor": page1["next_cursor"]},
            )
        ).json()
        assert len(page2["items"]) == 5
        assert page2["next_cursor"] is None

        # 2. FTS5 search handles company name, C++ punctuation, and pure-punctuation gracefully
        fts_rzp = (await client.get("/v1/jobs", headers=headers, params={"q": "Razorpay"})).json()
        assert len(fts_rzp["items"]) == 1
        assert fts_rzp["items"][0]["company"] == "Razorpay"

        fts_cpp = (await client.get("/v1/jobs", headers=headers, params={"q": "C++"})).json()
        assert any("C++" in item["title"] for item in fts_cpp["items"])

        fts_punct = (await client.get("/v1/jobs", headers=headers, params={"q": "***"})).json()
        assert fts_punct["items"] == []

        # 3. Approve Razorpay listing -> emits EVT-002
        rzp_id = fts_rzp["items"][0]["id"]
        approved = await client.patch(
            f"/v1/jobs/{rzp_id}/status",
            headers=headers,
            json={"status": "Approved"},
        )
        assert approved.status_code == 200
        assert approved.json()["status"] == "Approved"
        evt002 = [evt for evt in bus.published if evt.event_type == EVENT_JOB_APPROVED]
        assert len(evt002) == 1
        assert evt002[0].payload["job_listing_id"] == rzp_id
        assert evt002[0].payload["company"] == "Razorpay"

        # 4. BR-005: Advance 14 days to Dec 15 -> unreviewed New jobs auto-archive; Approved stays
        clock.advance(days=14)
        assert clock.now_utc().date().isoformat() == "2025-12-15"
        archived_count = await _get_service(app).archive_stale_jobs()
        assert archived_count == 34

        active_feed = (
            await client.get("/v1/jobs", headers=headers, params={"status": "New"})
        ).json()
        assert active_feed["items"] == []

        archived_feed = (
            await client.get(
                "/v1/jobs", headers=headers, params={"status": "Archived", "limit": 50}
            )
        ).json()
        assert len(archived_feed["items"]) == 34
        assert archived_feed["items"][0]["archived_at"] is not None

        # 5. Restore an archived job -> returns to New with archived_at cleared
        to_restore_id = archived_feed["items"][0]["id"]
        restored = await client.patch(
            f"/v1/jobs/{to_restore_id}/status",
            headers=headers,
            json={"status": "New"},
        )
        assert restored.status_code == 200
        assert restored.json()["status"] == "New"
        assert restored.json()["archived_at"] is None


async def test_EVT007_wipe_and_alembic_upgrade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """EVT-007 & DB-002: Alembic upgrade/downgrade/upgrade + envelope & flat EVT-007 wipe."""
    db_path = tmp_path / "alembic_discovery.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")

    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        objects: Sequence[tuple[str]] = conn.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table', 'trigger')"
        ).fetchall()
        names = {row[0] for row in objects}
        assert {
            "job_sources",
            "job_listings",
            "job_listings_fts",
            "outbox_events",
            "processed_events",
            "source_idempotency",
        }.issubset(names)

    app, _, _bus = _create_integration_app(
        tmp_path,
        monkeypatch,
        db_name="alembic_discovery.db",
        auto_create_tables=False,
    )
    headers = _auth_headers(new_uuid7())

    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8002",
        ) as client,
    ):
        # Verify SQLite WAL mode is enabled on DB-002
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            journal_mode = str(conn.execute("PRAGMA journal_mode;").fetchone()[0]).lower()
            assert journal_mode == "wal"

        async def _seed_workspace(idem_key: str) -> None:
            src_resp = await client.post(
                "/v1/sources",
                headers=_auth_headers(new_uuid7(), idempotency_key=idem_key),
                json={
                    "source_type": "greenhouse",
                    "company_name": "Razorpay",
                    "source_url": "https://boards.greenhouse.io/razorpay",
                },
            )
            assert src_resp.status_code == 201
            fetch_resp = await client.post("/v1/discovery/fetch", headers=headers, json={})
            assert fetch_resp.status_code == 202
            await _get_service(app).await_active_run()

            jobs = (await client.get("/v1/jobs", headers=headers)).json()["items"]
            assert len(jobs) >= 1
            approve = await client.patch(
                f"/v1/jobs/{jobs[0]['id']}/status",
                headers=headers,
                json={"status": "Approved"},
            )
            assert approve.status_code == 200

        # 1. Seed data and wipe via OutboxEvent envelope
        await _seed_workspace("idem-wipe-1")
        before_counts = _table_row_counts(db_path)
        assert before_counts["job_sources"] == 1
        assert before_counts["job_listings"] >= 1
        assert before_counts["job_listings_fts"] >= 1
        assert before_counts["outbox_events"] >= 1
        assert before_counts["source_idempotency"] == 1

        wipe_env_resp = await client.post(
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
        assert wipe_env_resp.status_code == 200
        assert wipe_env_resp.json()["status"] == "wiped"
        assert all(count == 0 for count in _table_row_counts(db_path).values())

        # 2. Re-seed and wipe via flat SVC-001 EVT-007 payload (no event_type field)
        await _seed_workspace("idem-wipe-2")
        flat_wipe_resp = await client.post(
            "/internal/events",
            headers=headers,
            json={
                "event_id": new_uuid7(),
                "correlation_id": new_uuid7(),
                "requested_at": "2026-03-15T10:10:00Z",
            },
        )
        assert flat_wipe_resp.status_code == 200
        assert flat_wipe_resp.json()["status"] == "wiped"
        assert all(count == 0 for count in _table_row_counts(db_path).values())
