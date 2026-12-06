---
doc_type: phase_prd
phase_id: PH-03
phase_number: 3
phase_slug: "03-profile-service"
title: "SVC-001 Profile Service & Full Data-Clear Saga"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 2
depends_on: ["PH-02"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 18
estimated_loc: 1600
owns_paths:
  - "services/profile/"
  - "contracts/fakes/profile_fake.py"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/notification/"
  - "services/discovery/"
  - "services/pack/"
  - "services/tracker/"
  - "services/email-sync/"
  - "services/outreach/"
  - "apps/"
prd_ids_covered: ["FR-001", "FR-009", "BR-001", "NFR-003", "NFR-005", "EC-004"]
tech_ids_covered: ["SVC-001", "DB-001", "API-001", "API-002", "API-003", "EVT-007", "PORT-006", "PORT-007", "SEC-001", "SEC-002", "SEC-005", "SEC-007"]
completed_at: "2026-12-06T20:42:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement `SVC-001` (`profile-service`) on `127.0.0.1:8001` with its isolated SQLite WAL database (`DB-001`), PDF/DOCX/text resume parser (≤10 MB + magic-byte validation), canonical `ResumeBullet` ID management (`BR-001`), India search preferences (`FR-001`, `NFR-005`), and the `<5s` cascading `Clear All Personal Data` saga (`API-003`, `EVT-007`, `FR-009.AC2`). Runs in parallel with `PH-04` (`04-notification-service.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `02-shared-contracts.md`. Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-02` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-001`, §9.2 `MasterProfile` & `ResumeBullet`, §11 `API-001`..`API-003`, §17.3 `SVC-001`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `services/profile/` and `contracts/fakes/profile_fake.py`. Never touch `services/notification/` (parallel Wave 2 peer) or any other service.
4. **Zero unlisted dependencies:** Use only pinned libraries from Tech PRD §6 (`fastapi 0.165.0`, `sqlalchemy 2.1.9`, `aiosqlite 0.21.0`, `alembic 1.20.1`, `pypdf 7.2.0`, `python-docx 1.2.0`, `pydantic-settings 2.16.3`, `prometheus-client 0.21.1`).
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver a fully tested, isolated, contract-verified `SVC-001` (`profile-service`) satisfying `UC-001`–`UC-003`, `FR-001.AC1`–`AC2`, `FR-009.AC2`, `BR-001` bullet ID integrity, and its entire §17.3 Completion Contract.

## 1.2 In-Scope Deliverables
- `services/profile/SPEC.md` (service context file copied from Tech PRD §8.2 `SVC-001`).
- Hexagonal implementation (`domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`).
- `DB-001` (`data/profile/service.db`) SQLite WAL + Alembic batch migration (`MasterProfile`, `ResumeBullet`, `outbox_events`).
- Resume parser supporting `.pdf` (`pypdf`), `.docx` (`python-docx`), `.txt`/`.md`, and raw text paste with 10 MB cap + magic-byte validation (`EC-004`, `SEC-007`).
- `API-001` (`GET/PUT /v1/profile`), `API-002` (`POST /v1/profile/resume/upload`), `API-003` (`POST /v1/data/clear-all` with 4s synchronous HTTP fan-out of `EVT-007` + partial-error reporting + `DELETE`/`VACUUM` + blob wipe).
- `/healthz`, `/readyz`, `/metrics`, `structlog` PII scrubbing, updated `contracts/fakes/profile_fake.py` (with 18-bullet fixture).

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Job discovery, pack generation, tracker, email, or notification services.
- Frontend Setup Wizard UI — handled in `PH-11`.

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-02` ([02-shared-contracts.md](./02-shared-contracts.md)) | `completed` | `shared/jobgers_shared`, `contracts/openapi/svc-001-profile.yaml`, `contracts/events/evt-007-*.json` | `grep -E "^status: completed" documents/Phases/jobgers/02-shared-contracts.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/02-shared-contracts.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-001`, §9.2 (`MasterProfile`, `ResumeBullet`), §9.5, §9.7–§9.8, §11 (`API-001`..`API-003`, `EVT-007`), §13 (`SEC-002`, `SEC-005`, `SEC-007`), §17.3 `SVC-001` | Exact schema, validation, data-clear saga, and completion contract |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-001` (AC1–AC2), `FR-009.AC2`, `BR-001` (18-bullet worked example), `EC-004`, `NFR-003`, `NFR-005` | Acceptance criteria, error copy, and worked example |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/profile/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # MasterProfile, ResumeBullet (stable UUIDv7 IDs)
│   └── rules.py                     # Preference validation, bullet ID integrity (BR-001), India cities
├── application/
│   ├── config.py                    # PROFILE_* pydantic-settings (PORT=8001, MAX_UPLOAD_MB=10)
│   ├── use_cases.py                 # UC-001, UC-002, UC-003 (clear-all saga)
│   └── resume_parser.py             # Pure bullet extraction from normalized text
├── ports/
│   ├── repository.py                # ProfileRepository protocol
│   └── peer_notifier.py             # DataClearFanout protocol (EVT-007)
├── adapters/
│   ├── db/
│   │   ├── models.py                # SQLAlchemy 2.x tables (DB-001)
│   │   └── repository.py            # Async SQLite WAL repository + VACUUM wipe
│   ├── file_parser.py               # pypdf / python-docx / magic-byte & 10 MB validator
│   └── http_clear_fanout.py         # 4s timeout httpx fan-out to peer /internal/events
├── api/
│   ├── routes.py                    # API-001, API-002, API-003, /healthz, /readyz, /metrics
│   └── main.py                      # Composition root (FastAPI + middleware + DI)
├── migrations/
│   ├── env.py                       # Alembic render_as_batch=True
│   └── versions/0001_initial_profile.py
└── tests/
    ├── unit/test_profile_domain.py
    ├── integration/test_profile_db.py
    ├── contract/test_profile_contract.py
    └── fixtures/                    # Sample valid PDF/DOCX/text + corrupt/empty/>10 MB fixtures

contracts/fakes/profile_fake.py      # Updated InMemoryProfileClient with 18-bullet master resume
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/profile/`, `contracts/fakes/profile_fake.py`.
- **Forbidden paths (`forbidden_paths`):** All other `services/*`, `apps/`, `documents/PRD-*`.
- **Layering rule:** `domain/` imports nothing from FastAPI/SQLAlchemy/`httpx`/`adapters`/`api`; enforced by `import-linter`.
- **Size budget:** ≤ 20 files, ≤ 1,800 LOC (excl. tests/fixtures).

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`UC-001` (Upload/Parse/Save Profile):** Validates `full_name` (1–120), `email`, optional `phone` (≤20), `target_titles` (1–10 non-empty), `preferred_locations` (India cities + `remote_india`), `experience_level` (`Entry|Mid|Senior|Lead`), optional `min_salary_inr >= 0`, `exclusions` (≤50). Parses resume file (≤10 MB, magic-byte verified) into `ResumeBullet` records (`section_type` in `experience|project|education|skill|cert`, `content_text` 5–1000 chars) with stable UUIDv7 IDs.
- **`UC-002` (Edit Bullets):** Allows updating/reordering bullets while preserving stable `ResumeBullet.id` values for `BR-001` references.
- **`UC-003` (Full Data Clear):** Requires `{confirm: true}` (else `400 CONFIRMATION_REQUIRED`). Wipes `DB-001` (`DELETE` + `VACUUM`) and `data/blobs/profile/`, fans out `EVT-007` to configured peer URLs within `4s`, verifies all peers return `200 OK` within `<5s` (`NFR-003`), or returns `500 PARTIAL_CLEAR_ERROR` naming unreachable peers for clean retry.

## 5.2 Data Models, Storage & Migrations
- `DB-001` (`data/profile/service.db`, SQLite WAL): `master_profiles`, `resume_bullets` (FK `ON DELETE CASCADE`, index `(profile_id, section_type, sort_order)`), `outbox_events`.
- Alembic migration tested from empty DB and from previous version.

## 5.3 Contracts, APIs, Events & Ports
- `API-001` (`GET/PUT /v1/profile`), `API-002` (`POST /v1/profile/resume/upload` with `Idempotency-Key`), `API-003` (`POST /v1/data/clear-all`), `EVT-007` (`workspace.data_clear_requested.v1`).
- Consumes `PORT-006` (`EventBus`) and `PORT-007` (`Clock`, `Storage`).

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-001` | Master bullet ID integrity | Every parsed bullet receives a stable UUIDv7 ID; test with the PRD 18-bullet worked example (3 past roles, zero public speaking bullets). |
| `EC-004` | Empty, corrupt, or >10 MB resume upload | Reject with `413 FILE_TOO_LARGE` or `422 INVALID_RESUME_FILE` **without** overwriting existing saved preferences (`FR-001.AC2`). |
| `NFR-003` | `<5s` full personal data deletion | `API-003` completes DB `DELETE`+`VACUUM`, blob unlink, and peer fan-out in `<5s`. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-001` (`127.0.0.1:8001` + `X-Jobgers-Session`), `SEC-002` (never log resume text/email/phone), `SEC-005` (`API-003` wipe), `SEC-007` (10 MB + magic-byte validation).
- **Config:** `PROFILE_PORT=8001`, `PROFILE_DB_PATH`, `PROFILE_BLOB_DIR`, `PROFILE_MAX_UPLOAD_MB=10`, `PEER_CLEAR_URLS`.
- **Observability:** `structlog` + `X-Correlation-ID`, `/healthz`, `/readyz`, `/metrics`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Scaffold `services/profile/` using `tools/new-service` and write `SPEC.md` + `pyproject.toml`.
- [x] **T-02:** Implement `domain/` entities & rules + `application/` use cases (`UC-001`–`UC-003`) & resume parser.
- [x] **T-03:** Implement `adapters/db/` (`DB-001` + Alembic migration), `file_parser.py`, `http_clear_fanout.py`, and `api/` routes + `main.py`.
- [x] **T-04:** Write unit, integration, and OpenAPI contract tests (`test_FR001_*`, `test_FR009_*`, `test_BR001_*`, `test_EC004_*`) and update `contracts/fakes/profile_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_FR001_AC1_save_valid_resume_and_preferences` | Unit / Int | `FR-001.AC1`, `NFR-005` | Saves profile & returns stable bullet IDs |
| `test_FR001_AC2_reject_corrupt_or_oversized_file_preserves_prefs` | Unit / Int | `FR-001.AC2`, `EC-004`, `SEC-007` | Returns `413`/`422`; existing preferences intact |
| `test_BR001_master_bullet_ids_18_bullet_example` | Unit | `BR-001` | All 18 bullets persisted with unique stable UUIDv7 IDs |
| `test_FR009_AC2_clear_all_personal_data_under_5s` | Int | `FR-009.AC2`, `NFR-003`, `EVT-007` | Wipes `DB-001` + blobs + fans out `EVT-007` in `<5s` |
| `services/profile/tests/contract/test_profile_contract.py` | Contract | `API-001`..`API-003` | Matches `contracts/openapi/svc-001-profile.yaml` 100% |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/profile/ contracts/fakes/profile_fake.py
uv run ruff check services/profile/ contracts/fakes/profile_fake.py
uv run pyright services/profile/ contracts/fakes/profile_fake.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration & contract tests with >=85% coverage
uv run pytest services/profile/tests/ --cov=services/profile/domain --cov=services/profile/application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-001`)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-001`–`UC-003`, `FR-001.AC1`–`AC2`, `FR-009.AC2`, `BR-001` (18-bullet example), and `EC-004` mapped to passing tests
- [x] `API-001`–`API-003` and `EVT-007` match `/contracts` exactly; contract tests green
- [x] Runs and passes tests in isolation with `PORT-006`/`PORT-007` and peer clear targets faked
- [x] Starts/stops cleanly on `127.0.0.1:8001` with `/healthz` & `/readyz`, own `DB-001`, own `PROFILE_*` config, zero cross-service imports
- [x] Alembic migrations pass from empty and previous version; `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%
- [x] Zero PII/secrets in logs; `services/profile/SPEC.md` and `contracts/fakes/profile_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-03` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-06T20:42:00+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` 12/12 PASS in Round 1)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree on top of `PH-02`, ready for user review & commit)
- **Commands Executed & Results:**
  - `uv run --no-sync ruff format --check services/profile/ contracts/fakes/profile_fake.py` → `exit 0` (`31 files already formatted`)
  - `uv run --no-sync ruff format --check tools/ services/ shared/ contracts/` → `exit 0` (`54 files already formatted`)
  - `uv run --no-sync ruff check tools/ services/ shared/ contracts/` → `exit 0` (`All checks passed!`)
  - `uv run --no-sync pyright tools/ services/ shared/ contracts/` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run --no-sync lint-imports` → `exit 0` (`Analyzed 70 files, 153 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run --no-sync pytest services/profile/tests/ --cov=services/profile/domain --cov=services/profile/application --cov-report=term-missing --cov-fail-under=85` → `exit 0` (`31 passed, 5 warnings in 1.43s`; coverage `98.70%` across `domain/` + `application/`)
  - `uv run --no-sync pytest` → `exit 0` (`80 passed, 6 warnings in 1.17s` across `services/profile/`, `shared/`, `contracts/ports/tests/`)
  - `uv run --no-sync python tools/check_licences.py` → `exit 0` (`All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
- **Files Created / Modified:**
  - Root (user-approved exceptions): `pyproject.toml` (incremental `[tool.importlinter]` contracts + `include_external_packages = true`), `uv.lock` (regenerated via user-executed `uv sync --all-packages` with `sqlalchemy[asyncio]==2.1.9` / `greenlet==3.5.6`, `aiosqlite==0.21.0`, `alembic==1.20.1`, `pypdf==7.2.0`, `python-docx==1.2.0`, `prometheus-client==0.21.1`, `uvicorn==0.34.0`)
  - `services/profile/`: `SPEC.md`, `pyproject.toml`, `__init__.py`, `main.py`, `domain/__init__.py`, `domain/entities.py`, `domain/rules.py`, `ports/__init__.py`, `ports/repository.py`, `ports/peer_notifier.py`, `application/__init__.py`, `application/config.py`, `application/resume_parser.py`, `application/use_cases.py`, `adapters/__init__.py`, `adapters/file_parser.py`, `adapters/http_clear_fanout.py`, `adapters/db/__init__.py`, `adapters/db/models.py`, `adapters/db/repository.py`, `api/__init__.py`, `api/routes.py`, `api/main.py`, `migrations/alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_initial_profile.py`
  - `services/profile/tests/`: `__init__.py`, `unit/__init__.py`, `unit/test_profile_domain.py`, `integration/__init__.py`, `integration/test_profile_db.py`, `contract/__init__.py`, `contract/test_profile_contract.py`, `fixtures/{valid_18_bullets.txt,valid_resume.pdf,valid_resume.docx,corrupt_resume.pdf,fake_pdf_text.pdf,empty_resume.txt}`
  - `contracts/fakes/profile_fake.py` (tightened `ProfileUpdate` validation + added `BulletEdit` / `update_bullets` for `UC-002`)

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:**
  - User-approved adaptations recorded: (1) `uv.lock` synced via `uv sync --all-packages` with `sqlalchemy[asyncio]==2.1.9`; (2) root `pyproject.toml` `[tool.importlinter]` lists implemented services incrementally (`PH-04`..`PH-16` should add their service module when landing); (3) `API-002` parses `multipart/form-data` with stdlib `email.parser.BytesParser` (zero `python-multipart`); (4) `services/profile/main.py` re-exports `app` from `api/main.py` for `infra/Dockerfile.python`; (5) `test_profile_contract.py` validates against `svc-001-profile.yaml` via `pyyaml` + `httpx` since `schemathesis==3.39.8` conflicts with `fastapi==0.165.0`.
  - Once both `PH-03` and `PH-04` are `completed`, Wave 3 (`PH-05`) and `PH-11` are unlocked.
