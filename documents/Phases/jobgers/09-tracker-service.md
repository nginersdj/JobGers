---
doc_type: phase_prd
phase_id: PH-09
phase_number: 9
phase_slug: "09-tracker-service"
title: "SVC-004 Application Tracker, Spreadsheet Export & Insights API"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 5
depends_on: ["PH-07"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 18
estimated_loc: 1700
owns_paths:
  - "services/tracker/"
  - "contracts/fakes/tracker_fake.py"
  - "contracts/openapi/svc-004-tracker.yaml"
  - "pyproject.toml"
  - "uv.lock"
  - ".env.example"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/pack/"
  - "services/discovery/"
  - "services/email-sync/"
  - "services/notification/"
  - "services/profile/"
  - "services/outreach/"
  - "apps/"
prd_ids_covered: ["FR-007", "FR-011", "BR-004", "MET-004", "NFR-001", "NFR-002", "NFR-006", "EC-003"]
tech_ids_covered: ["SVC-004", "DB-004", "SM-004", "API-009", "API-010", "EVT-003", "EVT-005", "EVT-007", "PORT-006", "PORT-007", "DEC-022", "DEC-023", "SEC-001", "SEC-005"]
completed_at: "2026-12-07T17:38:27+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement `SVC-004` (`tracker-service`) on `127.0.0.1:8004` with its isolated SQLite WAL + FTS5 database (`DB-004`), `SM-004` status progression & out-of-order email guard, `BR-004` multi-role same-company independence, `API-009` CRUD/timeline, `API-010` `.xlsx`/`.csv` spreadsheet export (`openpyxl 3.1.5`) & Later-slice insights/14-day silent reminders (`FR-011`, `EVT-005`), and `EVT-003`/`EVT-007` consumers. Runs in parallel with `PH-08` (`08-pack-pdf.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `07-pack-core.md` (`PH-07`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-07` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-004`, §9.2 `TrackedApplication`, §9.3 `SM-004`, §11 `API-009`–`API-010`, §17.3 `SVC-004`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths` (`services/tracker/`, `contracts/fakes/tracker_fake.py`, and user-approved contract/root config files `contracts/openapi/svc-004-tracker.yaml`, `pyproject.toml`, `uv.lock`, `.env.example`). Never touch `services/pack/` (parallel Wave 5 peer) or any other service.
4. **Explicit Applied confirmation only (`BR-004`):** Never auto-insert rows from `discovery` or `pack`; rows are created ONLY via explicit `POST /v1/applications`, allowing multiple distinct rows for the same company.
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver a fully tested, isolated, contract-verified `SVC-004` (`tracker-service`) satisfying `UC-009`–`UC-011`, `FR-007.AC1`–`AC3`, `FR-011.AC1`–`AC2`, `BR-004`, `SM-004`, `<3s` search on 500 tracked apps, and its entire §17.3 Completion Contract.

## 1.2 In-Scope Deliverables
- `services/tracker/SPEC.md` and hexagonal package (`domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`).
- `DB-004` (`data/tracker/service.db`, SQLite WAL + FTS5 on `company, role_title, notes`): `tracked_applications`, `outbox_events`, `processed_events`.
- `SM-004` state machine: forward auto-updates from `EVT-003` (ignoring out-of-order older email timestamps while still appending a timeline note), plus unrestricted user manual overrides (`manual_override=true`).
- `API-009` (`GET/POST/PATCH/DELETE /v1/applications` with FTS5 search & cursor pagination; syncs `API-006` status=`Applied` and snapshots `API-008` pack metadata via contract clients).
- `API-010` (`GET /v1/applications/export?format=xlsx|csv` via `openpyxl 3.1.5` and `GET /v1/insights` with `min_threshold_met` for `<5` apps + 14-day silent list + `EVT-005` emission).
- Updated `contracts/fakes/tracker_fake.py`.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Email inbox scanning (`SVC-005`) — handled in `PH-10` (`10-email-sync.md`).
- Tracker UI & Insights UI — handled in `PH-14` (`14-tracker-ui.md`) and `PH-17` (`17-outreach-ui.md`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-07` ([07-pack-core.md](./07-pack-core.md)) | `completed` | `API-006`, `API-008`, `contracts/fakes/discovery_fake.py`, `pack_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/07-pack-core.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/07-pack-core.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-004`, §9.2 `TrackedApplication`, §9.3 `SM-004`, §11 `API-009`–`API-010` & `EVT-003`/`005`/`007`, §17.3 `SVC-004` | Exact schema, state machine, export/insights endpoints, completion contract |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-007` (AC1–AC3), `FR-011` (AC1–AC2), `BR-004` (Swiggy multi-role example), `NFR-001`, `NFR-006` | Acceptance criteria and Swiggy worked example |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/tracker/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # TrackedApplication, TimelineEntry, ResponseInsights
│   └── state_machines.py            # SM-004 progression, out-of-order email guard, manual override
├── application/
│   ├── config.py                    # TRACKER_* pydantic-settings (PORT=8004, SILENT_DAYS=14)
│   └── use_cases.py                 # UC-009 create/confirm, UC-010 update/export, UC-011 insights
├── ports/
│   ├── repository.py                # TrackerRepository protocol
│   └── external_clients.py          # Sync API-006 & API-008 client protocols
├── adapters/
│   ├── db/{models.py, repository.py}# SQLite WAL + FTS5 + outbox + EVT-007 wipe
│   ├── spreadsheet_exporter.py      # openpyxl 3.1.5 (.xlsx) + stdlib csv (.csv)
│   └── http_clients.py              # httpx clients for SVC-002 & SVC-003
├── api/{routes.py, main.py}         # API-009, API-010, /internal/events, /healthz, /readyz, /metrics
├── migrations/{env.py, versions/0001_initial_tracker.py}
└── tests/
    ├── unit/test_tracker_domain.py
    ├── integration/test_tracker_db_and_export.py
    └── contract/test_tracker_contract.py

contracts/fakes/tracker_fake.py      # Updated InMemoryTrackerClient
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/tracker/`, `contracts/fakes/tracker_fake.py`, `contracts/openapi/svc-004-tracker.yaml`, `pyproject.toml`, `uv.lock`, `.env.example`.
- **Forbidden paths (`forbidden_paths`):** All other `services/*`, `apps/`, `documents/PRD-*`.
- **Layering rule:** Enforced by `import-linter`; zero cross-service imports.
- **Size budget:** ≤ 22 files, ≤ 2,000 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`UC-009` (`API-009` `POST`):** Creates an independent `TrackedApplication` row (UUIDv7) with `status=Applied`, snapshots pack metadata via `API-008` (if `application_pack_id` present), marks job `Applied` via `API-006` (if `job_listing_id` present), and supports manual external applications (`job_listing_id=None`).
- **`UC-010` (`API-009` `PATCH/DELETE` & `API-010` export):** Supports manual notes, status override (`manual_override=true`), individual deletion (`FR-009.AC2`), and `.xlsx`/`.csv` binary streaming (`FR-007.AC3`).
- **`UC-011` (`API-010` `/v1/insights` & `EVT-005`):** Computes status counts, response rate, and 14-day silent applications (`days_since_update >= TRACKER_SILENT_DAYS`). When `<5` tracked apps exist, sets `min_threshold_met: false` while still returning the 14-day silent list (`FR-011.AC2`).
- **`EVT-003` Consumer:** Applies high-confidence email status updates forward-only (`Applied → UnderReview → Interview → Offer/Rejected`), ignoring out-of-order older `email_date` regressions (appending timeline note only).

## 5.2 Data Models, Storage & Migrations
- `DB-004` (`data/tracker/service.db`, SQLite WAL + FTS5): `tracked_applications` (indexes `(company, role_title)`, `(status, last_status_change_at)` + FTS5), `outbox_events`, `processed_events`.

## 5.3 Contracts, APIs, Events & Ports
- Exposes `API-009`, `API-010`; publishes `EVT-005`; consumes `API-006`, `API-008`, `EVT-003`, `EVT-007`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-004` | Swiggy multi-role independence | Marking both "Data Engineer" and "Analytics Engineer" at Swiggy as Applied creates 2 independent rows; updating one never mutates the other (`FR-007.AC2`). |
| `SM-004` | Out-of-order email protection | An `UnderReview` email dated earlier than an existing `Interview` status does not regress status; appends timeline entry only. |
| `FR-011.AC2` | `<5` tracked apps empty state | Returns `min_threshold_met: false` + 14-day silent applications list cleanly. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-001`, `SEC-005` (`EVT-007` wipe + `VACUUM` + individual delete).
- **Config:** `TRACKER_PORT=8004`, `TRACKER_DB_PATH`, `TRACKER_SILENT_DAYS=14`, `FEATURE_INSIGHTS_ENABLED=false`, `DISCOVERY_SERVICE_URL`, `PACK_SERVICE_URL`.
- **Observability:** `structlog` + `X-Correlation-ID`, `/metrics` (`MET-004`), `/healthz`, `/readyz`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Scaffold `services/tracker/` and write `SPEC.md` + `pyproject.toml`.
- [x] **T-02:** Implement `domain/` (`entities.py`, `SM-004`) and `application/use_cases.py` (`UC-009`–`UC-011`).
- [x] **T-03:** Implement `adapters/db/` (`DB-004` + FTS5 + Alembic), `spreadsheet_exporter.py` (`.xlsx`/`.csv`), `http_clients.py`, and `api/` routes + `main.py`.
- [x] **T-04:** Write unit, integration (including 500-row search `<3s` & `.xlsx`/`.csv` parse), and contract tests (`test_FR007_*`, `test_FR011_*`, `test_BR004_*`) and update `contracts/fakes/tracker_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_BR004_swiggy_two_roles_stored_independently` | Unit / Int | `BR-004`, `FR-007.AC1`–`AC2` | 2 distinct rows for Swiggy; edits isolated |
| `test_SM004_out_of_order_email_does_not_regress_status` | Unit | `SM-004`, `EVT-003` | Status stays `Interview`; timeline note appended |
| `test_FR007_AC3_export_xlsx_and_csv_valid` | Integration | `FR-007.AC3`, `DEC-022` | `openpyxl` reads exported `.xlsx` with all rows & columns |
| `test_FR011_insights_threshold_and_14_day_silent` | Unit / Int | `FR-011.AC1`–`AC2`, `EVT-005` | `<5` sets `min_threshold_met=false`; 14-day silent flagged |
| `test_NFR001_500_row_fts5_search_under_3s` | Integration | `NFR-001`, `NFR-006` | 500-row query completes in `<3s` |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/tracker/ contracts/fakes/tracker_fake.py
uv run ruff check services/tracker/ contracts/fakes/tracker_fake.py
uv run pyright services/tracker/ contracts/fakes/tracker_fake.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration & contract tests (>=85% coverage)
uv run pytest services/tracker/tests/ --cov=services/tracker/domain --cov=services/tracker/application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-004`)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-009`–`UC-011`, `FR-007.AC1`–`AC3`, `FR-011.AC1`–`AC2`, `BR-004` (Swiggy example), `SM-004` mapped to passing tests
- [x] `API-009`–`API-010` and `EVT-005` match `/contracts` exactly; passes isolation with faked `SVC-002`/`SVC-003`/`SVC-005`
- [x] Starts on `127.0.0.1:8004` with own `DB-004` (WAL + FTS5) + Alembic migrations; 500-row search `<3s`
- [x] `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%; `SPEC.md` & `tracker_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-09` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T17:38:27+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` 12/12 PASS in Round 2 after resolving `[DEV-01]`, `[DEV-02]`, `[TEST-01]`, `[TEST-02]`)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted in working tree for user review)
- **Commands Executed & Results:**
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/09-tracker-service.md" --mode pre-completion` → `exit 0` (`38` files within `owns_paths`, `0 error(s), 0 warning(s)`, `VERDICT: PASS`)
  - `uv run --frozen --all-packages ruff format --check services/tracker/ contracts/fakes/tracker_fake.py` → `exit 0` (`31 files already formatted`)
  - `uv run --frozen --all-packages ruff check services/tracker/ contracts/fakes/tracker_fake.py` → `exit 0` (`All checks passed!`)
  - `uv run --frozen --all-packages pyright services/tracker/ contracts/fakes/tracker_fake.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run --frozen --all-packages lint-imports` → `exit 0` (`Analyzed 207 files, 856 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run --frozen --all-packages pytest services/tracker/tests/ --cov=services/tracker/domain --cov=services/tracker/application --cov-report=term-missing --cov-fail-under=85 -v` → `exit 0` (`17 passed, 1 warning in 1.59s`; coverage `90.33%`: `domain/entities.py 99%`, `domain/state_machines.py 94%`, `application/config.py 100%`, `application/use_cases.py 85%`)
  - Full workspace `ruff format --check` / `ruff check` / `pyright` (`tools/ services/ shared/ contracts/`) → `exit 0` (`186 files already formatted`, `All checks passed!`, `0 errors, 0 warnings, 0 informations`)
  - Full workspace `uv run --frozen --all-packages pytest -q` (with temporary `*_DB_PATH` & `*_BLOB_DIR` overrides) → `exit 0` (`206 passed, 7 warnings in 4.30s`)
  - `uv run --frozen --all-packages pip-audit` → `exit 0` (`No known vulnerabilities found`)
  - `uv run --frozen --all-packages python tools/check_licences.py` → `exit 0` (`All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
  - Live `uvicorn services.tracker.main:app --host 127.0.0.1 --port 18004` smoke test → `exit 0` (`/healthz 200`, `/readyz 200`, `/metrics 200`, `/openapi.json 200`)
- **Files Created / Modified:**
  - Root & contract updates (user-approved `owns_paths`): `pyproject.toml`, `uv.lock`, `.env.example`, `contracts/openapi/svc-004-tracker.yaml`, `contracts/fakes/tracker_fake.py`
  - `services/tracker/`: `SPEC.md`, `pyproject.toml`, `__init__.py`, `main.py`, `domain/{__init__.py,entities.py,state_machines.py}`, `ports/{__init__.py,repository.py,external_clients.py}`, `application/{__init__.py,config.py,use_cases.py}`, `adapters/{__init__.py,spreadsheet_exporter.py,http_clients.py}`, `adapters/db/{__init__.py,models.py,repository.py}`, `api/{__init__.py,routes.py,main.py}`, `migrations/{alembic.ini,env.py,script.py.mako,versions/0001_initial_tracker.py}`
  - `services/tracker/tests/`: `__init__.py`, `unit/{__init__.py,test_tracker_domain.py}`, `integration/{__init__.py,test_tracker_db_and_export.py}`, `contract/{__init__.py,test_tracker_contract.py}`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **User-Approved Execution Decisions (2026-12-07):**
  - `owns_paths` extended to cover `contracts/openapi/svc-004-tracker.yaml`, `pyproject.toml` (`services.tracker` in `[tool.importlinter]`), `uv.lock` (`jobgers-tracker`, `openpyxl==3.1.5`), and `.env.example` (`TRACKER_PORT=8004`, `TRACKER_SILENT_DAYS=14`), with full cross-phase `make check` regression verification at completion.
  - `InsightsResponse` (`API-010`) includes additive optional `silent_applications` array in `contracts/openapi/svc-004-tracker.yaml`, `services/tracker/`, and `contracts/fakes/tracker_fake.py` (`FR-011.AC2`).
  - `GET /v1/insights` always serves `200 OK` (with `FEATURE_INSIGHTS_ENABLED` configured and `EVT-005` emitted for ≥14-day silent `Applied` rows).
- **Notes for Downstream Phases:** Unlocks `PH-10` (`10-email-sync.md`) and `PH-16` (`16-outreach-service.md`).
