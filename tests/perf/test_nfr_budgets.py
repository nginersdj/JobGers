"""Non-functional performance & scale benchmarks (NFR-001, NFR-003, NFR-006)."""

from __future__ import annotations

import resource
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import httpx
from jobgers_shared.core_ports import FrozenClock

from services.discovery.domain.dedup import deduplicate_batch
from services.discovery.domain.entities import RawDiscoveredJob
from services.profile.application.config import ProfileSettings
from services.profile.main import create_app as create_profile_app
from services.tracker.adapters.db.models import Base
from services.tracker.adapters.db.repository import (
    SqlAlchemyTrackerRepository,
    create_sqlite_engine,
)
from services.tracker.application.config import TrackerSettings
from services.tracker.domain.entities import TrackedApplication
from services.tracker.main import create_app as create_tracker_app


def test_NFR001_BR002_dedup_rate_at_least_95_percent() -> None:
    """Prove cross-source deduplication removes >= 95% of duplicate listings."""
    unique_jobs: list[RawDiscoveredJob] = []
    duplicated_batch: list[RawDiscoveredJob] = []

    for idx in range(1, 21):
        base_title = f"Senior Backend Engineer {idx}"
        company = f"FinTechIndia-{idx}"
        location = "Bengaluru"
        unique_jobs.append(
            RawDiscoveredJob(
                title=base_title,
                company=company,
                location_india=location,
                job_url=f"https://boards.greenhouse.io/fintech{idx}/jobs/{1000 + idx}",
                source_id=f"src-gh-{idx}",
                source_type="greenhouse",
                salary_inr_min=2_500_000,
                salary_inr_max=4_000_000,
                description_text="Python FastAPI distributed systems",
            )
        )
        # Same role on LinkedIn with tracking query params (EC-002)
        duplicated_batch.append(
            RawDiscoveredJob(
                title=f"  {base_title}  ",
                company=f"{company} Pvt Ltd",
                location_india="Bangalore",
                job_url=f"https://www.linkedin.com/jobs/view/{9000 + idx}?utm_source=feed",
                source_id=f"src-li-{idx}",
                source_type="apify_linkedin",
                salary_inr_min=2_500_000,
                salary_inr_max=4_000_000,
                description_text="Python FastAPI distributed systems",
            )
        )
        # Same exact Greenhouse URL with tracking suffix
        duplicated_batch.append(
            RawDiscoveredJob(
                title=base_title,
                company=company,
                location_india=location,
                job_url=f"https://boards.greenhouse.io/fintech{idx}/jobs/{1000 + idx}?gh_src=ref",
                source_id=f"src-gh-{idx}",
                source_type="greenhouse",
                salary_inr_min=2_500_000,
                salary_inr_max=4_000_000,
                description_text="Python FastAPI distributed systems",
            )
        )

    combined = unique_jobs + duplicated_batch
    deduped = deduplicate_batch(combined)

    expected_unique = 20
    actual_dups_removed = len(combined) - len(deduped)
    expected_dups = len(combined) - expected_unique
    dedup_rate = actual_dups_removed / expected_dups
    assert len(deduped) == expected_unique
    assert dedup_rate >= 0.95


async def test_NFR001_NFR006_500_app_tracker_query_within_3s_and_500mb_ram(
    tmp_path: Path,
) -> None:
    """Seed 500 tracked apps in DB-004 and prove p95 query <= 3s and RSS < 500 MB."""
    db_path = tmp_path / "tracker" / "service.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_sqlite_engine(str(db_path))
    repo = SqlAlchemyTrackerRepository(engine)

    cfg = TrackerSettings(
        tracker_db_path=str(db_path),
        jobgers_session_secret="perf-session",
    )
    app = create_tracker_app(settings=cfg, repository=repo, auto_create_tables=True)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    now = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    async with app.router.lifespan_context(app):
        for idx in range(500):
            await repo.create_application(
                TrackedApplication(
                    id=str(uuid4()),
                    job_listing_id=None,
                    application_pack_id=None,
                    company=f"Company-{idx % 40}",
                    role_title=f"Staff Backend Engineer #{idx}",
                    job_url=f"https://example.com/jobs/{idx}",
                    applied_at=now,
                    status="Applied",
                    notes="Seeded for NFR-006 scale test",
                    timeline=(),
                    last_status_change_at=now,
                )
            )

        transport = httpx.ASGITransport(app=app)
        headers = {"X-Jobgers-Session": "perf-session"}
        latencies: list[float] = []

        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8004"
        ) as client:
            for q in ("Company-1", "Staff Backend", "Company-15", "Engineer", ""):
                started = perf_counter()
                resp = await client.get(
                    "/v1/applications",
                    params={"limit": 100, "q": q} if q else {"limit": 100},
                    headers=headers,
                )
                elapsed = perf_counter() - started
                assert resp.status_code == 200
                latencies.append(elapsed)

        latencies.sort()
        p95 = latencies[int(0.95 * (len(latencies) - 1))]
        assert p95 <= 3.0, f"Tracker 500-app p95 query took {p95:.3f}s (> 3.0s)"

        # Verify steady-state RSS < 500 MB (Linux ru_maxrss is in KiB)
        max_rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_mb = max_rss_kb / (1024 * 1024) if sys.platform == "darwin" else max_rss_kb / 1024
        assert rss_mb < 500.0, f"Process RSS {rss_mb:.1f} MB exceeds 500 MB budget"

    await engine.dispose()


async def test_NFR003_FR009_AC2_full_data_clear_under_5s(tmp_path: Path) -> None:
    """Verify API-003 full personal data clear completes in < 5 seconds."""
    db_path = tmp_path / "profile" / "service.db"
    blob_dir = tmp_path / "blobs" / "profile"
    blob_dir.mkdir(parents=True, exist_ok=True)
    (blob_dir / "master_resume.txt").write_text("Synthetic resume content", encoding="utf-8")

    cfg = ProfileSettings(
        profile_db_path=str(db_path),
        profile_blob_dir=str(blob_dir),
        jobgers_session_secret="perf-session",
    )
    app = create_profile_app(
        settings=cfg,
        clock=FrozenClock(datetime(2026, 12, 7, 10, 0, tzinfo=UTC)),
    )

    headers = {"X-Jobgers-Session": "perf-session"}
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8001"
        ) as client:
            save_resp = await client.post(
                "/v1/profile/resume/upload",
                headers=headers,
                json={"raw_text": "Experience: Engineer\n- Built Python services.\n"},
            )
            assert save_resp.status_code in (200, 201)

            started = perf_counter()
            clear_resp = await client.post(
                "/v1/data/clear-all",
                headers=headers,
                json={"confirm": True},
            )
            elapsed = perf_counter() - started

            assert clear_resp.status_code == 200
            assert elapsed < 5.0, f"Full data clear took {elapsed:.3f}s (>= 5.0s)"
            assert not list(blob_dir.glob("*"))
