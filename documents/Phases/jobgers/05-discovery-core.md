---
doc_type: phase_prd
phase_id: PH-05
phase_number: 5
phase_slug: "05-discovery-core"
title: "SVC-002 Discovery Service Core, 60-Day Dedup & Feed Triage"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 3
depends_on: ["PH-03", "PH-04"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 18
estimated_loc: 1800
owns_paths:
  - "services/discovery/SPEC.md"
  - "services/discovery/pyproject.toml"
  - "services/discovery/domain/"
  - "services/discovery/application/"
  - "services/discovery/ports/"
  - "services/discovery/api/"
  - "services/discovery/migrations/"
  - "services/discovery/adapters/db/"
  - "services/discovery/tests/unit/"
  - "services/discovery/tests/integration/"
  - "services/discovery/tests/contract/"
  - "contracts/fakes/discovery_fake.py"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/discovery/adapters/sources/"
  - "services/profile/"
  - "services/notification/"
  - "services/pack/"
  - "services/tracker/"
  - "services/email-sync/"
  - "services/outreach/"
  - "apps/"
prd_ids_covered: ["FR-002", "FR-003", "FR-004", "BR-002", "BR-003", "BR-005", "MET-001", "NFR-001", "NFR-005", "EC-001", "EC-002", "EC-004"]
tech_ids_covered: ["SVC-002", "DB-002", "SM-001", "SM-002", "API-004", "API-005", "API-006", "EVT-001", "EVT-002", "EVT-006", "EVT-007", "PORT-002", "PORT-006", "PORT-007", "SEC-001", "SEC-006", "SEC-007"]
completed_at: "2026-12-06T22:34:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement `SVC-002` (`discovery-service`) core on `127.0.0.1:8002`: isolated SQLite WAL + FTS5 database (`DB-002`), state machines (`SM-001`, `SM-002`), 60-day cross-source deduplication (`BR-002`, `EC-002`), strictly manual-triggered fetch orchestration (`BR-003`), 14-day auto-archive (`BR-005`), `API-004`–`API-006`, outbox events (`EVT-001`, `EVT-002`, `EVT-006`), and `EVT-007` wipe—tested in full isolation against `RecordedFixtureJobSource` (`PORT-002`). Real external connectors (`INT-002`–`INT-004`) are added cleanly in `PH-06`.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `03-profile-service.md` (`PH-03`) AND `04-notification-service.md` (`PH-04`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-002`, §9.2 `JobSource` & `JobListing`, §9.3 `SM-001` & `SM-002`, §9.4 dedup, §11 `API-004`..`API-006`, §17.3 `SVC-002`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Do NOT implement real Apify/ATS/HTML scrapers inside `services/discovery/adapters/sources/` (owned by `PH-06`). Never import from `services/profile/` or `services/notification/` directly.
4. **Zero scheduled background job fetching (`BR-003`):** Discovery fetches run ONLY on explicit `POST /v1/discovery/fetch`. Only the local 14-day auto-archive check (`BR-005`) runs on startup/daily timer.
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver a complete, tested `SVC-002` (`discovery-service`) core satisfying `UC-004`–`UC-006`, `FR-002`–`FR-004`, `BR-002`, `BR-003`, `BR-005`, `SM-001`, `SM-002`, and `API-004`–`API-006` using `PORT-002` fake/fixture adapters so `PH-06` (`06-job-connectors.md`) and `PH-07` (`07-pack-core.md`) can proceed in parallel in Wave 4.

## 1.2 In-Scope Deliverables
- `services/discovery/SPEC.md` and hexagonal core (`domain/`, `application/`, `ports/`, `adapters/db/`, `api/`, `migrations/`).
- `DB-002` (`data/discovery/service.db`, SQLite WAL + FTS5 on `title, company, location_india`): `job_sources`, `job_listings`, `outbox_events`, `processed_events`.
- Deterministic 60-day deduplicator (`BR-002`): canonical URL SHA-256 + normalized composite key (`Bangalore→bengaluru`, `Gurgaon→gurugram`, `Bombay→mumbai`, stripping `Pvt Ltd`/`India`/`Inc`), preferring official ATS (`greenhouse`/`lever`/`ashby`) over LinkedIn on same-run tie (`EC-002`).
- `SM-001` (`JobSource.status`: 5-failure circuit breaker → `NeedsAttention` + `EVT-006`) and `SM-002` (`JobListing.status`: `New → Approved/Skipped/Archived`, `Undo/Restore → New`, `Approved → Applied/Expired`).
- `API-004` (max 50 watched companies), `API-005` (manual-only `202 Accepted` + ephemeral `FetchRun` progress + single-run mutex + mid-fetch partial save `EC-001`), `API-006` (cursor-paginated feed + FTS5 search + status patch).
- Updated `contracts/fakes/discovery_fake.py`.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Real external adapters (`ApifyLinkedInAdapter`, `ApifyNaukriAdapter`, `GreenhouseApiAdapter`, `LeverApiAdapter`, `AshbyApiAdapter`, `CareerPageHtmlAdapter`) — handled in `PH-06` (`06-job-connectors.md`).
- Daily Feed & Job Sources UI — handled in `PH-12` (`12-feed-ui.md`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-03` ([03-profile-service.md](./03-profile-service.md)) | `completed` | `API-001` & `contracts/fakes/profile_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/03-profile-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/03-profile-service.md` |
| `PH-04` ([04-notification-service.md](./04-notification-service.md)) | `completed` | `EVT-001`/`EVT-006` consumer contract & `notification_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/04-notification-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/04-notification-service.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-002`, §9.2 (`JobSource`, `JobListing`), §9.3 (`SM-001`, `SM-002`), §9.4, §11 (`API-004`..`API-006`, `EVT-001`/`002`/`006`/`007`), §17.3 `SVC-002` | Exact schemas, dedup rules, state machines, APIs, and completion contract |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-002`, `FR-003`, `FR-004`, `BR-002` (Razorpay 60-day example), `BR-003`, `BR-005` (14-day archive example), `EC-001`, `EC-002`, `EC-004` | Acceptance criteria and worked examples |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/discovery/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # JobSource, JobListing, FetchRun (ephemeral)
│   ├── dedup.py                     # BR-002 URL canonicalizer, city alias normalizer, ATS tie-break
│   └── state_machines.py            # SM-001 (5-fail breaker), SM-002 (triage & 14-day archive)
├── application/
│   ├── config.py                    # DISCOVERY_* pydantic-settings (PORT=8002, DEDUP=60, ARCHIVE=14)
│   └── use_cases.py                 # UC-004 sources CRUD, UC-005 manual fetch, UC-006 triage/archive
├── ports/
│   ├── repository.py                # DiscoveryRepository protocol
│   ├── profile_client.py            # Sync API-001 client protocol
│   └── job_source.py                # PORT-002 JobSource protocol + RecordedFixtureJobSource
├── adapters/
│   └── db/
│       ├── models.py                # SQLAlchemy 2.x tables + FTS5 virtual table (DB-002)
│       └── repository.py            # Async SQLite WAL + FTS5 + transactional outbox + EVT-007 wipe
├── api/
│   ├── routes.py                    # API-004..API-006, /internal/events, /healthz, /readyz, /metrics
│   └── main.py                      # Composition root (pluggable PORT-002 registry for PH-06)
├── migrations/
│   ├── env.py
│   └── versions/0001_initial_discovery.py
└── tests/
    ├── unit/test_discovery_domain.py
    ├── integration/test_discovery_db.py
    └── contract/test_discovery_contract.py

contracts/fakes/discovery_fake.py    # Updated InMemoryDiscoveryClient
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/discovery/` (except `adapters/sources/` and `tests/fixtures/sources/`), `contracts/fakes/discovery_fake.py`.
- **Forbidden paths (`forbidden_paths`):** `services/discovery/adapters/sources/`, all other `services/*`, `apps/`, `documents/PRD-*`.
- **Layering rule:** Enforced by `import-linter`; `domain/` has zero I/O or framework imports.
- **Size budget:** ≤ 18 files, ≤ 1,800 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`UC-004` (`API-004`):** CRUD + pause/resume for up to 50 watched company sources (`UNIQUE(source_url)`, `422 MAX_SOURCES_EXCEEDED`, `409 DUPLICATE_SOURCE_URL`). Invalid/unreachable URL marks source `NeedsAttention` without blocking other sources (`FR-002.AC2`).
- **`UC-005` (`API-005`):** Strictly manual `POST /v1/discovery/fetch` (`BR-003`, `409 FETCH_ALREADY_RUNNING` mutex). Fetches preferences via `API-001`, runs active `PORT-002` adapters concurrently, saves listings incrementally so mid-fetch drops preserve partial results (`EC-001`, `FR-003.AC3`), applies `BR-002` 60-day dedup (target 20–30 new unique listings; sets `below_target_20: true` if `<20`, `FR-003.AC2`), emits `EVT-001` (and `EVT-006` on source failure).
- **`UC-006` (`API-006`):** Cursor-paginated feed (`default=30`) + FTS5 search; `PATCH /v1/jobs/{id}/status` enforcing `SM-002` (`Approve` emits `EVT-002`, `Skip` supports `Undo/Restore → New`); startup/daily local job archives `New` listings older than 14 days via injected `PORT-007 Clock` (`BR-005`).

## 5.2 Data Models, Storage & Migrations
- `DB-002` (`data/discovery/service.db`, SQLite WAL + FTS5): `job_sources`, `job_listings` (indexes on `(dedup_url_hash, first_seen_at)`, `(dedup_composite_key, first_seen_at)`, `(status, first_seen_at)` + FTS5 virtual table), `outbox_events`, `processed_events`.

## 5.3 Contracts, APIs, Events & Ports
- Exposes `API-004`, `API-005`, `API-006`; publishes `EVT-001`, `EVT-002`, `EVT-006`; consumes `API-001`, `EVT-007`; defines `PORT-002` registry hook so `PH-06` registers real adapters cleanly.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-002` & `EC-002` | 60-day cross-source dedup | Razorpay Senior Engineer Bengaluru found on LinkedIn & Greenhouse on Dec 3 → keeps 1 (prefers Greenhouse); hidden on Dec 20 (day 17); re-allowed on Feb 5 (day 64) using `FrozenClock`. |
| `BR-003` | Manual-trigger discovery only | Zero background fetch schedulers; only `POST /v1/discovery/fetch` triggers `PORT-002.search()`. |
| `BR-005` | 14-day auto-archive | Listing `first_seen_at = Dec 1` auto-moves to `Archived` on Dec 15 (`FrozenClock`); `Restore` returns it to `New`. |
| `SM-001` | 5-failure circuit breaker | 5 consecutive failures transition `Active → NeedsAttention` and emit `EVT-006`. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-001`, `SEC-006`, `SEC-007` (strict HTTP/HTTPS URL validation).
- **Config:** `DISCOVERY_PORT=8002`, `DISCOVERY_DB_PATH`, `DISCOVERY_DAILY_TARGET_MAX=30`, `DISCOVERY_DEDUP_DAYS=60`, `DISCOVERY_ARCHIVE_DAYS=14`, `PROFILE_SERVICE_URL`.
- **Observability:** `structlog` + `X-Correlation-ID`, `/metrics` (`MET-001` daily unique jobs counter), `/healthz`, `/readyz`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Scaffold `services/discovery/` and write `SPEC.md` + `pyproject.toml`.
- [x] **T-02:** Implement `domain/` (`entities.py`, `dedup.py`, `state_machines.py`) with all `BR-002`/`BR-003`/`BR-005`/`SM-001`/`SM-002` rules.
- [x] **T-03:** Implement `ports/`, `application/use_cases.py`, `adapters/db/` (`DB-002` + FTS5 + Alembic), and `api/` routes + `main.py`.
- [x] **T-04:** Write unit, integration, and OpenAPI contract tests (`test_FR002_*`..`test_FR004_*`, `test_BR002_*`, `test_BR003_*`, `test_BR005_*`, `test_EC001_*`, `test_EC002_*`) and update `contracts/fakes/discovery_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_BR002_dedup_60_day_window_razorpay_example` | Unit | `BR-002`, `EC-002` | Dedup ≥95%, day 17 hidden, day 64 allowed, ATS preferred over LinkedIn |
| `test_BR003_manual_only_and_single_run_mutex` | Unit / Int | `BR-003`, `FR-003.AC1`–`AC3` | Concurrent fetch returns `409`; mid-fetch drop preserves partial listings |
| `test_BR005_14_day_auto_archive_and_restore` | Unit / Int | `BR-005`, `FR-004.AC1`–`AC3` | Day 15 auto-archived via `FrozenClock`; restore returns `New` |
| `test_FR002_max_50_sources_and_5_fail_circuit_breaker` | Unit / Int | `FR-002.AC1`–`AC2`, `SM-001` | 51st source rejected `422`; 5th fail sets `NeedsAttention` + `EVT-006` |
| `services/discovery/tests/contract/test_discovery_contract.py` | Contract | `API-004`..`API-006`, `EVT-001`/`002`/`006` | Matches `/contracts` 100% |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/discovery/ contracts/fakes/discovery_fake.py
uv run ruff check services/discovery/ contracts/fakes/discovery_fake.py
uv run pyright services/discovery/ contracts/fakes/discovery_fake.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration & contract tests with >=85% coverage
uv run pytest services/discovery/tests/ --cov=services/discovery/domain --cov=services/discovery/application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-002` Core)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-004`–`UC-006`, `FR-002`–`FR-004`, `BR-002`, `BR-003`, `BR-005`, `EC-001`, `EC-002`, `EC-004` mapped to passing tests
- [x] `API-004`–`API-006` and `EVT-001`/`002`/`006` match `/contracts` exactly; passes isolation with `profile_fake` & `RecordedFixtureJobSource`
- [x] Starts on `127.0.0.1:8002` with own `DB-002` (WAL + FTS5) and Alembic migrations; feed query `<3s`
- [x] `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%; `SPEC.md` & `discovery_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: pending -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-05` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-06T22:34:00+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` 12/12 PASS in Round 2 after resolving `[DEV-01]` & `[TEST-01]`)
- **Git Commit / Diff Ref:** `local-verified` (ready in working tree for user review and commit)
- **Commands Executed & Results:**
  - `uv run ruff format --check services/discovery/ contracts/fakes/discovery_fake.py` → `exit 0` (`31 files already formatted`)
  - `uv run ruff check services/discovery/ contracts/fakes/discovery_fake.py` → `exit 0` (`All checks passed!`)
  - `uv run pyright services/discovery/ contracts/fakes/discovery_fake.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run lint-imports` → `exit 0` (`Analyzed 131 files, 406 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run pytest services/discovery/tests/ --cov=services/discovery/domain --cov=services/discovery/application --cov-report=term-missing --cov-fail-under=85` → `exit 0` (`14 passed, 0 failed` in `1.79s`; coverage `92.93%` across `domain/` + `application/`: `config.py` `100%`, `use_cases.py` `90%`, `dedup.py` `96%`, `entities.py` `95%`, `state_machines.py` `98%`)
  - `make check` (`ruff format --check`, `ruff check`, `pyright`, `lint-imports`, `pytest`, `pip-audit`, `tools/check_licences.py`) → `exit 0` (`111 files already formatted`, `0` pyright errors, `3/3` import-linter contracts kept, `106 passed` in `2.78s`, `pip-audit` `No known vulnerabilities found`, SPDX allow-list verified)
  - `uv sync --frozen --no-dev --package jobgers-discovery --dry-run` → `exit 0` (Dockerfile frozen package sync verified)
  - Live `uvicorn services.discovery.main:app --host 127.0.0.1 --port 8002` smoke test → `exit 0` (`/healthz` `200`, `/readyz` `200`, `/metrics` `200` w/ `jobgers_discovery_unique_jobs_total`, `/v1/sources` `200`, `/openapi.json` `200`)
- **Files Created / Modified:**
  - Root & package-init (user-approved exceptions): `pyproject.toml` (added `services.discovery` to all 3 `[tool.importlinter]` contracts), `.env.example` (added `DISCOVERY_PORT=8002`, `DISCOVERY_DAILY_TARGET_MAX=30`, `DISCOVERY_DEDUP_DAYS=60`, `DISCOVERY_ARCHIVE_DAYS=14`), `uv.lock` (registered `jobgers-discovery==0.1.0`), `services/discovery/__init__.py`, `services/discovery/main.py`, `services/discovery/adapters/__init__.py`, `services/discovery/tests/__init__.py`
  - `services/discovery/`: `SPEC.md`, `pyproject.toml`, `domain/{__init__.py,entities.py,dedup.py,state_machines.py}`, `ports/{__init__.py,repository.py,profile_client.py,job_source.py}`, `application/{__init__.py,config.py,use_cases.py}`, `adapters/db/{__init__.py,models.py,repository.py}`, `api/{__init__.py,routes.py,main.py}`, `migrations/{alembic.ini,env.py,script.py.mako,versions/0001_initial_discovery.py}`
  - `services/discovery/tests/`: `unit/{__init__.py,test_discovery_domain.py}`, `integration/{__init__.py,test_discovery_db.py}`, `contract/{__init__.py,test_discovery_contract.py}`
  - `contracts/fakes/discovery_fake.py` (aligned `BR-002` URL/composite normalization, `EC-002` ATS tie-break, `JobListing.age_days`, `PaginatedSources`, `source` filter alias, and `InMemoryDiscoveryClient = DiscoveryFake` alias)

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:**
  - Unlocks parallel **Wave 4 (`PH-06` `06-job-connectors.md` and `PH-07` `07-pack-core.md`)**.
  - `services/discovery/ports/job_source.py` exposes `JobSourcePort`, `JobSourceRegistry`, `SourceFetchPermanentError`, and `RecordedFixtureJobSource`, and `services/discovery/api/main.py` accepts `source_registry` so `PH-06` can register real `INT-002`–`INT-004` connectors cleanly (`PORT-002`).
  - Note for `PH-06`: `contracts/ports/protocols.py` defines `JobSource(validate, search(prefs), read_description)` while `services/discovery/ports/job_source.py` defines `JobSourcePort(source_types, search(source, preferences))`; `PH-06` adapters can either implement both or wrap `JobSource` via a thin adapter in `services/discovery/adapters/sources/__init__.py`.
