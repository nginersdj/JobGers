#!/usr/bin/env python3
"""Deterministic, idempotent dev/E2E database seeder for Jobgers MVP (DB-001..DB-006)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

MVP_SERVICES: tuple[str, ...] = (
    "profile",
    "discovery",
    "pack",
    "tracker",
    "email-sync",
    "notification",
)

SEED_NAMESPACE = uuid.UUID("7f3d5a82-9e14-4c6b-b0a1-1234567890ab")
BASE_TIME = datetime(2026, 3, 1, 9, 0, 0, tzinfo=UTC)


def _det_id(key: str) -> str:
    return str(uuid.uuid5(SEED_NAMESPACE, key))


def _iso(dt: datetime) -> str:
    return dt.isoformat()


@dataclass(frozen=True)
class SeedResult:
    """Summary of seeded counts across DB-001..DB-006."""

    migrated_services: tuple[str, ...]
    profiles_seeded: int
    bullets_seeded: int
    sources_seeded: int
    listings_seeded: int
    applications_seeded: int


def _reset_service_db(db_path: Path) -> None:
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{db_path}{suffix}")
        if candidate.exists():
            candidate.unlink()


def migrate_all_services(data_dir: Path, *, reset: bool = False) -> tuple[str, ...]:
    """Run Alembic upgrade head for DB-001..DB-006."""
    for service in MVP_SERVICES:
        db_path = (data_dir / service / "service.db").resolve()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        if reset:
            _reset_service_db(db_path)

        alembic_ini = REPO_ROOT / "services" / service / "migrations" / "alembic.ini"
        migrations_dir = REPO_ROOT / "services" / service / "migrations"
        cfg = AlembicConfig(str(alembic_ini))
        cfg.set_main_option("script_location", str(migrations_dir))
        cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
        alembic_command.upgrade(cfg, "head")

    (data_dir / "blobs" / "profile").mkdir(parents=True, exist_ok=True)
    (data_dir / "blobs" / "pack").mkdir(parents=True, exist_ok=True)
    return MVP_SERVICES


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def _seed_profile_db(data_dir: Path) -> tuple[int, int]:
    db_path = data_dir / "profile" / "service.db"
    profile_id = _det_id("master-profile:aarav-sharma")

    bullets: list[tuple[str, str, str | None, str, list[str]]] = [
        # experience (8)
        (
            "experience",
            "Flipkart — Senior Software Engineer",
            "2023-04 - Present",
            (
                "Architected an async Python + FastAPI order-routing microservice handling "
                "12,000 req/min at p99 < 45 ms during Big Billion Days."
            ),
            ["Python", "FastAPI", "Asyncio", "Distributed Systems"],
        ),
        (
            "experience",
            "Flipkart — Senior Software Engineer",
            "2023-04 - Present",
            (
                "Reduced checkout DB lock contention by 62% via SQLite/Postgres read-replica "
                "sharding and idempotent transactional outbox workers."
            ),
            ["SQL", "Outbox Pattern", "Performance"],
        ),
        (
            "experience",
            "Flipkart — Senior Software Engineer",
            "2023-04 - Present",
            (
                "Led migration of 14 legacy batch jobs to event-driven pipelines, cutting "
                "daily reconciliation latency from 4 hours to 11 minutes."
            ),
            ["Event-Driven", "Python", "Observability"],
        ),
        (
            "experience",
            "Paytm — Software Engineer II",
            "2021-01 - 2023-03",
            (
                "Built UPI mandate retry engine with deterministic state machines, improving "
                "merchant settlement success rate by 4.3%."
            ),
            ["Python", "State Machines", "FinTech", "UPI"],
        ),
        (
            "experience",
            "Paytm — Software Engineer II",
            "2021-01 - 2023-03",
            (
                "Implemented automated PII redaction and structured audit logging across 8 "
                "payment microservices to pass RBI compliance audits."
            ),
            ["Security", "Structlog", "Compliance"],
        ),
        (
            "experience",
            "Paytm — Software Engineer II",
            "2021-01 - 2023-03",
            (
                "Mentored 4 junior engineers on hexagonal architecture, strict typing with "
                "Pyright, and contract-driven API testing."
            ),
            ["Hexagonal Architecture", "Pyright", "Mentorship"],
        ),
        (
            "experience",
            "Freshworks — Software Engineer",
            "2019-07 - 2020-12",
            (
                "Developed full-stack React + TypeScript ticket triage workflows serving "
                "18,000+ SMB support agents with WCAG 2.1 AA compliance."
            ),
            ["React", "TypeScript", "WCAG"],
        ),
        (
            "experience",
            "Freshworks — Software Engineer",
            "2019-07 - 2020-12",
            (
                "Optimized webhook delivery queues using exponential backoff and dead-letter "
                "inspection, lowering failed webhook volume by 78%."
            ),
            ["Webhooks", "Reliability", "Backend"],
        ),
        # project (3)
        (
            "project",
            "FinLedger — Open-Source Double-Entry Ledger",
            "2024",
            (
                "Designed an embeddable SQLite WAL double-entry ledger engine in Python 3.13 "
                "with 96% unit/integration test coverage."
            ),
            ["Python", "SQLite", "Pytest"],
        ),
        (
            "project",
            "BharatPin — India Pincode & City Normalizer",
            "2023",
            (
                "Published an MIT-licensed Python package normalizing 19,000+ Indian pincodes "
                "and Tier-1/Tier-2 city aliases with zero external runtime dependencies."
            ),
            ["Python", "Open Source", "Data Normalization"],
        ),
        (
            "project",
            "KubeTrace Lite — Local Diagnostics Collector",
            "2022",
            (
                "Created a lightweight CLI that bundles redacted JSONL logs and health "
                "snapshots into reproducible diagnostic archives."
            ),
            ["CLI", "Observability", "Python"],
        ),
        # education (2)
        (
            "education",
            "NIT Surathkal — B.Tech in Computer Science & Engineering",
            "2015 - 2019",
            "Graduated with 8.9/10 CGPA; coursework in Distributed Systems, Compilers, and DBMS.",
            ["Computer Science", "DBMS", "Distributed Systems"],
        ),
        (
            "education",
            "NIT Surathkal — Systems Engineering Lab",
            "2018 - 2019",
            "Undergraduate thesis on deterministic replay for fault-tolerant consensus logs.",
            ["Consensus", "Research"],
        ),
        # skill (3)
        (
            "skill",
            "Backend & Languages",
            None,
            (
                "Python 3.13, FastAPI, SQLAlchemy 2.x, TypeScript 5.8, "
                "React 19, SQL (SQLite/Postgres)."
            ),
            ["Python", "FastAPI", "TypeScript", "SQL"],
        ),
        (
            "skill",
            "Architecture & Reliability",
            None,
            "Hexagonal Architecture, Transactional Outbox, OpenAPI 3.1, Docker Compose, Pytest.",
            ["Hexagonal", "OpenAPI", "Docker"],
        ),
        (
            "skill",
            "AI & Document Tooling",
            None,
            "Structured LLM JSON extraction, Tectonic LaTeX, Playwright E2E, WCAG 2.1 AA.",
            ["LLM", "LaTeX", "Playwright"],
        ),
        # cert (2)
        (
            "cert",
            "AWS Certified Solutions Architect - Associate",
            "2024",
            "Validated cloud-native security, networking, and fault-tolerant storage design.",
            ["AWS", "Architecture"],
        ),
        (
            "cert",
            "CNCF Certified Kubernetes Application Developer (CKAD)",
            "2023",
            "Demonstrated container orchestration, health probes, and observability configuration.",
            ["Kubernetes", "Containers"],
        ),
    ]

    with _connect(db_path) as conn:
        existing_profile = conn.execute(
            "SELECT COUNT(*) FROM master_profiles WHERE id = ?", (profile_id,)
        ).fetchone()[0]
        conn.execute(
            """
            INSERT OR IGNORE INTO master_profiles (
                id, full_name, email, phone, target_titles_json, preferred_locations_json,
                experience_level, min_salary_inr, exclusions_json, source_blob_path, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile_id,
                "Aarav Sharma",
                "aarav.sharma.dev@example.in",
                "+91-9876543210",
                json.dumps(
                    [
                        "Senior Backend Engineer",
                        "Staff Software Engineer",
                        "Platform Engineer",
                    ]
                ),
                json.dumps(
                    {
                        "cities": ["Bengaluru", "Hyderabad", "Pune"],
                        "include_remote_india": True,
                    }
                ),
                "Senior",
                2800000,
                json.dumps(["Crypto", "Gambling"]),
                None,
                _iso(BASE_TIME),
            ),
        )

        inserted_bullets = 0
        for idx, (section_type, org_or_title, date_range, content_text, tags) in enumerate(
            bullets, start=1
        ):
            bullet_id = _det_id(f"resume-bullet:{idx:02d}:{org_or_title}")
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO resume_bullets (
                    id, profile_id, section_type, org_or_title, date_range,
                    content_text, skills_tags_json, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    bullet_id,
                    profile_id,
                    section_type,
                    org_or_title,
                    date_range,
                    content_text,
                    json.dumps(tags),
                    idx,
                ),
            )
            inserted_bullets += cur.rowcount
        conn.commit()
    return (1 if existing_profile == 0 else 0, inserted_bullets)


def _seed_discovery_db(data_dir: Path) -> tuple[int, int]:
    db_path = data_dir / "discovery" / "service.db"

    sources: list[tuple[str, str, str, str]] = [
        (
            "greenhouse",
            "Razorpay",
            "https://boards.greenhouse.io/razorpay",
            "Active",
        ),
        (
            "lever",
            "Swiggy",
            "https://jobs.lever.co/swiggy",
            "Active",
        ),
        (
            "ashby",
            "Zepto",
            "https://jobs.ashbyhq.com/zepto",
            "Active",
        ),
    ]

    listings_spec: list[tuple[str, str, str, int, int, int]] = [
        # (company, title, location_india, salary_min, salary_max, source_idx)
        ("Razorpay", "Senior Backend Engineer - Payments", "Bengaluru", 3200000, 4400000, 0),
        ("Razorpay", "Staff Platform Engineer", "Bengaluru", 4500000, 6200000, 0),
        ("Razorpay", "Senior Python Engineer - Risk", "Remote (India)", 3000000, 4200000, 0),
        ("Razorpay", "Backend Engineer - Ledger Core", "Bengaluru", 2600000, 3600000, 0),
        ("Razorpay", "Site Reliability Engineer", "Hyderabad", 2800000, 3900000, 0),
        ("Razorpay", "Senior Data Platform Engineer", "Bengaluru", 3400000, 4600000, 0),
        ("Razorpay", "API Gateway Engineer", "Pune", 2700000, 3700000, 0),
        ("Razorpay", "Principal Distributed Systems Engineer", "Bengaluru", 5200000, 7000000, 0),
        ("Swiggy", "Senior Software Engineer - Logistics", "Bengaluru", 3100000, 4300000, 1),
        ("Swiggy", "Backend Engineer - Search & Discovery", "Bengaluru", 2500000, 3500000, 1),
        ("Swiggy", "Staff Backend Engineer - Instamart", "Hyderabad", 4400000, 5800000, 1),
        ("Swiggy", "Platform Infrastructure Engineer", "Remote (India)", 2900000, 4000000, 1),
        ("Swiggy", "Senior Full Stack Engineer", "Bengaluru", 2800000, 3900000, 1),
        ("Swiggy", "Realtime Telemetry Engineer", "Pune", 2700000, 3600000, 1),
        ("Swiggy", "Senior Python Backend Engineer", "Chennai", 2600000, 3500000, 1),
        ("Swiggy", "Engineering Manager - Fulfillment", "Bengaluru", 4800000, 6400000, 1),
        ("Zepto", "Senior Backend Engineer", "Bengaluru", 3300000, 4500000, 2),
        ("Zepto", "Staff Platform Engineer", "Mumbai", 4600000, 6000000, 2),
        ("Zepto", "Distributed Systems Engineer - Inventory", "Bengaluru", 3000000, 4100000, 2),
        ("Zepto", "Senior Python Engineer - Supply Chain", "Gurugram", 2900000, 3900000, 2),
        ("Zepto", "Cloud Reliability Engineer", "Remote (India)", 2800000, 3800000, 2),
        ("Zepto", "Backend Engineer - Pricing Engine", "Mumbai", 2600000, 3500000, 2),
        ("Zepto", "Senior Data Infrastructure Engineer", "Hyderabad", 3200000, 4400000, 2),
        ("Zepto", "Developer Productivity Engineer", "Delhi NCR", 2700000, 3600000, 2),
        ("Zepto", "Senior Security Platform Engineer", "Remote (India)", 3400000, 4700000, 2),
    ]

    source_ids = [_det_id(f"job-source:{url}") for _, _, url, _ in sources]

    with _connect(db_path) as conn:
        inserted_sources = 0
        for idx, (source_type, company_name, source_url, status) in enumerate(sources):
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO job_sources (
                    id, source_type, company_name, source_url, status,
                    consecutive_failures, last_error, last_checked_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_ids[idx],
                    source_type,
                    company_name,
                    source_url,
                    status,
                    0,
                    None,
                    _iso(BASE_TIME - timedelta(hours=2)),
                ),
            )
            inserted_sources += cur.rowcount

        inserted_listings = 0
        for idx, (company, title, location, sal_min, sal_max, src_idx) in enumerate(
            listings_spec, start=1
        ):
            listing_id = _det_id(f"job-listing:{idx:02d}:{company}:{title}")
            job_url = f"https://careers.example.in/{company.lower()}/roles/{idx:03d}"
            dedup_url_hash = hashlib.sha256(job_url.encode("utf-8")).hexdigest()
            dedup_composite_key = f"{company.lower()}::{title.lower()}::{location.lower()}"
            first_seen = _iso(BASE_TIME - timedelta(days=idx % 5, hours=idx))
            description = (
                f"{company} is hiring a {title} in {location}. "
                "Build low-latency Python/FastAPI microservices, SQLite/Postgres data stores, "
                "and resilient event-driven workflows."
            )
            status = "Approved" if idx in (1, 17, 18) else "New"

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO job_listings (
                    id, source_id, dedup_url_hash, dedup_composite_key,
                    title, company, location_india, salary_inr_min, salary_inr_max,
                    job_url, description_text, status, first_seen_at, archived_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    listing_id,
                    source_ids[src_idx],
                    dedup_url_hash,
                    dedup_composite_key,
                    title,
                    company,
                    location,
                    sal_min,
                    sal_max,
                    job_url,
                    description,
                    status,
                    first_seen,
                    None,
                ),
            )
            inserted_listings += cur.rowcount

        conn.commit()
    return (inserted_sources, inserted_listings)


def _seed_tracker_db(data_dir: Path) -> int:
    db_path = data_dir / "tracker" / "service.db"

    # Includes 2 distinct roles at Zepto for EC-003 / BR-004 / BR-006
    applications: list[tuple[str, str, str, str, str, str, int]] = [
        (
            "Zepto",
            "Senior Backend Engineer",
            "https://careers.example.in/zepto/roles/017",
            "Applied",
            "Applied via Ashby board; tailored distributed systems bullets.",
            "job-listing:17:Zepto:Senior Backend Engineer",
            10,
        ),
        (
            "Zepto",
            "Staff Platform Engineer",
            "https://careers.example.in/zepto/roles/018",
            "UnderReview",
            "Second distinct role at Zepto (EC-003); recruiter screen pending.",
            "job-listing:18:Zepto:Staff Platform Engineer",
            6,
        ),
        (
            "Razorpay",
            "Senior Backend Engineer - Payments",
            "https://careers.example.in/razorpay/roles/001",
            "Interview",
            "Round 1 system design scheduled.",
            "job-listing:01:Razorpay:Senior Backend Engineer - Payments",
            4,
        ),
        (
            "Swiggy",
            "Senior Software Engineer - Logistics",
            "https://careers.example.in/swiggy/roles/009",
            "Applied",
            "Submitted tailored pack v1.",
            "job-listing:09:Swiggy:Senior Software Engineer - Logistics",
            2,
        ),
    ]

    with _connect(db_path) as conn:
        inserted = 0
        for company, role_title, job_url, status, notes, listing_key, days_ago in applications:
            app_id = _det_id(f"tracked-app:{company}:{role_title}")
            listing_id = _det_id(listing_key)
            applied_dt = BASE_TIME - timedelta(days=days_ago)
            changed_dt = applied_dt + timedelta(days=1) if status != "Applied" else applied_dt
            timeline: list[dict[str, Any]] = [
                {
                    "status": "Applied",
                    "at": _iso(applied_dt),
                    "source": "manual",
                }
            ]
            if status != "Applied":
                timeline.append(
                    {
                        "status": status,
                        "at": _iso(changed_dt),
                        "source": "email_sync",
                    }
                )

            cur = conn.execute(
                """
                INSERT OR IGNORE INTO tracked_applications (
                    id, job_listing_id, application_pack_id, company, role_title,
                    job_url, applied_at, status, notes, timeline_json, last_status_change_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    app_id,
                    listing_id,
                    None,
                    company,
                    role_title,
                    job_url,
                    _iso(applied_dt),
                    status,
                    notes,
                    json.dumps(timeline),
                    _iso(changed_dt),
                ),
            )
            inserted += cur.rowcount
        conn.commit()
    return inserted


def seed_dev(data_dir: Path, *, reset: bool = False) -> SeedResult:
    """Migrate DB-001..DB-006 and idempotently seed dev/E2E fixtures."""
    migrated = migrate_all_services(data_dir, reset=reset)
    profiles_seeded, bullets_seeded = _seed_profile_db(data_dir)
    sources_seeded, listings_seeded = _seed_discovery_db(data_dir)
    applications_seeded = _seed_tracker_db(data_dir)
    return SeedResult(
        migrated_services=migrated,
        profiles_seeded=profiles_seeded,
        bullets_seeded=bullets_seeded,
        sources_seeded=sources_seeded,
        listings_seeded=listings_seeded,
        applications_seeded=applications_seeded,
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Initialize DB-001..DB-006 and idempotently seed Jobgers dev data."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Target data directory (default: ./data).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Remove existing SQLite DBs in --data-dir before migrating and seeding.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    result = seed_dev(args.data_dir, reset=args.reset)
    print(
        json.dumps(
            {
                "migrated_services": list(result.migrated_services),
                "profiles_seeded": result.profiles_seeded,
                "bullets_seeded": result.bullets_seeded,
                "sources_seeded": result.sources_seeded,
                "listings_seeded": result.listings_seeded,
                "applications_seeded": result.applications_seeded,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
