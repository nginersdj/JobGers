---
doc_type: phase_prd
phase_id: PH-04
phase_number: 4
phase_slug: "04-notification-service"
title: "SVC-006 In-Product Notification Service"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 2
depends_on: ["PH-02"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 14
estimated_loc: 1100
owns_paths:
  - "services/notification/"
  - "contracts/fakes/notification_fake.py"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/profile/"
  - "services/discovery/"
  - "services/pack/"
  - "services/tracker/"
  - "services/email-sync/"
  - "services/outreach/"
  - "apps/"
prd_ids_covered: ["FR-009", "COM-001", "COM-002", "COM-003", "COM-004", "COM-005", "NFR-001", "NFR-003"]
tech_ids_covered: ["SVC-006", "DB-006", "API-013", "EVT-001", "EVT-003", "EVT-004", "EVT-005", "EVT-006", "EVT-007", "PORT-007", "SEC-001", "SEC-005"]
completed_at: "2026-12-06T21:40:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement `SVC-006` (`notification-service`) on `127.0.0.1:8006` with its isolated SQLite WAL database (`DB-006`), idempotent event consumer (`/internal/events`) for `EVT-001`, `EVT-003`–`EVT-007`, strict PRD frequency caps (`COM-001`–`COM-005`), and `API-013` list/read-all/dismiss endpoints with zero outbound email/SMS. Runs in parallel with `PH-03` (`03-profile-service.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `02-shared-contracts.md`. Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-02` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-006`, §9.2 `Notification`, §11 `API-013` & `EVT-001`/`003`/`004`/`005`/`006`/`007`, §17.3 `SVC-006`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `services/notification/` and `contracts/fakes/notification_fake.py`. Never touch `services/profile/` (parallel Wave 2 peer) or any other service.
4. **Zero external notifications:** `SVC-006` must NEVER send external emails, SMS, or push alerts (`FR-009` out-of-scope).
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver a fully tested, isolated, contract-verified `SVC-006` (`notification-service`) implementing `UC-015`–`UC-016`, `FR-009.AC1`, all `COM-001`–`COM-005` frequency caps, idempotent `Event-ID` consumption, `EVT-007` full wipe, and its entire §17.3 Completion Contract.

## 1.2 In-Scope Deliverables
- `services/notification/SPEC.md` and hexagonal package (`domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`).
- `DB-006` (`data/notification/service.db`): `notifications`, `processed_events`, `dedup_windows`.
- `/internal/events` consumer handling `EVT-001`, `EVT-003`, `EVT-004`, `EVT-005`, `EVT-006`, and `EVT-007` (wipe + `VACUUM`).
- `API-013` (`GET /v1/notifications`, `PATCH /v1/notifications/{id}/dismiss`, `POST /v1/notifications/read-all`) under `<200 ms`.
- Updated `contracts/fakes/notification_fake.py`.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Notification Center UI drawer — handled in `PH-11`.
- Event producers (`SVC-002`, `SVC-004`, `SVC-005`) — handled in `PH-05`, `PH-09`, `PH-10`.

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-02` ([02-shared-contracts.md](./02-shared-contracts.md)) | `completed` | `shared/jobgers_shared`, `contracts/openapi/svc-006-notification.yaml`, `contracts/events/evt-*.schema.json` | `grep -E "^status: completed" documents/Phases/jobgers/02-shared-contracts.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/02-shared-contracts.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-006`, §9.2 `Notification`, §11 `API-013` & `EVT-001`/`003`..`007`, §17.3 `SVC-006` | Schema, endpoints, event payloads, completion contract |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-009.AC1`, §7 `COM-001`..`COM-005` | Exact plain-language copy and frequency limits |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/notification/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # Notification, NotificationDedupWindow
│   └── rules.py                     # COM-001..COM-005 throttling & deep-link builder
├── application/
│   ├── config.py                    # NOTIFICATION_* pydantic-settings (PORT=8006, RETENTION_DAYS=90)
│   └── use_cases.py                 # UC-015 record/throttle, UC-016 list/read/dismiss, EVT-007 wipe
├── ports/
│   └── repository.py                # NotificationRepository protocol
├── adapters/
│   └── db/
│       ├── models.py                # SQLAlchemy 2.x tables (DB-006)
│       └── repository.py            # Async SQLite WAL repository + 90-day prune + VACUUM wipe
├── api/
│   ├── routes.py                    # API-013, /internal/events, /healthz, /readyz, /metrics
│   └── main.py                      # Composition root
├── migrations/
│   ├── env.py
│   └── versions/0001_initial_notification.py
└── tests/
    ├── unit/test_notification_rules.py
    ├── integration/test_notification_db.py
    └── contract/test_notification_contract.py

contracts/fakes/notification_fake.py # Updated InMemoryNotificationClient
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/notification/`, `contracts/fakes/notification_fake.py`.
- **Forbidden paths (`forbidden_paths`):** All other `services/*`, `apps/`, `documents/PRD-*`.
- **Layering rule:** Enforced by `import-linter` (zero cross-service imports).
- **Size budget:** ≤ 15 files, ≤ 1,200 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`UC-015` (Event Ingestion & Frequency Caps):**
  - Deduplicates every event strictly by `source_event_id` (`UNIQUE`).
  - `COM-001` (`EVT-001`): Once per triggered fetch run (`run_id`).
  - `COM-002` (`EVT-003`): Batched per email check run.
  - `COM-003` (`EVT-004`): Once per ambiguous `email_event_id` until resolved/dismissed.
  - `COM-004` (`EVT-006`): Once per affected source/connection per failed run (no repeated popups while paused).
  - `COM-005` (`EVT-005`): At most once per `tracked_application_id` per 14-day quiet window.
- **`UC-016` (List / Read / Dismiss):** Cursor-paginated (`default=30`), returns `{unread_count, items[]}`, `PATCH /v1/notifications/{id}/dismiss`, `POST /v1/notifications/read-all`.
- **Retention & Wipe:** Prunes notifications older than `NOTIFICATION_RETENTION_DAYS` (90); `EVT-007` wipes all rows + `VACUUM` immediately.

## 5.2 Data Models, Storage & Migrations
- `DB-006` (`data/notification/service.db`, SQLite WAL): `notifications` (`UNIQUE(source_event_id)`, index `(is_dismissed, is_read, created_at)`), `dedup_windows`, `processed_events`.

## 5.3 Contracts, APIs, Events & Ports
- Exposes `API-013`; consumes `EVT-001`, `EVT-003`, `EVT-004`, `EVT-005`, `EVT-006`, `EVT-007` (compatible with `v1.(N-1)` additive payloads); uses `PORT-007` (`Clock`).

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `FR-009.AC1` | In-product only | Zero external email/SMS adapters; every notification includes `target_route` deep link (e.g. `/tracker/<id>`). |
| `COM-001`–`COM-005` | Frequency throttling | Duplicate `Event-ID` returns `200 OK` idempotently; second `COM-005` within 14 days for same app is suppressed. |
| `EVT-007` | Cascading full wipe | Deletes all notifications and dedup windows and runs `VACUUM` in `<1s`. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-001` (`127.0.0.1:8006` + `X-Jobgers-Session`), `SEC-005` (`EVT-007` wipe).
- **Config:** `NOTIFICATION_PORT=8006`, `NOTIFICATION_DB_PATH`, `NOTIFICATION_RETENTION_DAYS=90`.
- **Observability:** `structlog` + `X-Correlation-ID`, `/healthz`, `/readyz`, `/metrics`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Scaffold `services/notification/` and write `SPEC.md` + `pyproject.toml`.
- [x] **T-02:** Implement `domain/` entities & `COM-001`–`COM-005` rules + `application/` use cases (`UC-015`–`UC-016`).
- [x] **T-03:** Implement `DB-006` SQLAlchemy models, Alembic migration, repository, and `api/` routes + `main.py`.
- [x] **T-04:** Write unit, integration, and contract tests (`test_FR009_*`, `test_COM001_*`..`test_COM005_*`) and update `contracts/fakes/notification_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_FR009_AC1_in_product_notifications_and_deep_links` | Unit / Int | `FR-009.AC1` | Stores notification with deep link; zero outbound network calls |
| `test_COM001_to_COM005_frequency_limits_and_idempotency` | Unit | `COM-001`..`COM-005` | All 5 caps enforced; duplicate `Event-ID` ignored |
| `test_EVT007_notification_wipe` | Int | `EVT-007`, `SEC-005` | Zero rows remain after `EVT-007` |
| `services/notification/tests/contract/test_notification_contract.py` | Contract | `API-013`, `EVT-001`/`003`..`007` | Matches OpenAPI & JSON Schemas 100% |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/notification/ contracts/fakes/notification_fake.py
uv run ruff check services/notification/ contracts/fakes/notification_fake.py
uv run pyright services/notification/ contracts/fakes/notification_fake.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration & contract tests with >=85% coverage
uv run pytest services/notification/tests/ --cov=services/notification/domain --cov=services/notification/application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-006`)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-015`–`UC-016`, `FR-009.AC1`, and `COM-001`–`COM-005` frequency limits mapped to passing tests
- [x] `API-013` and `EVT-001`/`003`–`007` (`v1.(N-1)`) contract tests green
- [x] Passes isolation tests with all producers faked; starts on `127.0.0.1:8006` with own `DB-006`
- [x] List/dismiss latency `<200 ms`; `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%
- [x] `services/notification/SPEC.md` and `contracts/fakes/notification_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: pending -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-04` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-06T21:40:00+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` 12/12 PASS in Round 1)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree, ready for user review & commit)
- **Commands Executed & Results:**
  - `uv run --no-sync ruff format --check services/notification/ contracts/fakes/notification_fake.py` → `exit 0` (`28 files already formatted`)
  - `uv run --no-sync ruff check services/notification/ contracts/fakes/notification_fake.py` → `exit 0` (`All checks passed!`)
  - `uv run --no-sync pyright services/notification/ contracts/fakes/notification_fake.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run --no-sync lint-imports` → `exit 0` (`Analyzed 100 files, 257 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run --no-sync pytest services/notification/tests/ --cov=services/notification/domain --cov=services/notification/application --cov-report=term-missing --cov-fail-under=85` → `exit 0` (`12 passed, 0 failed, 1 warning in 1.15s`; coverage `99.63%` across `domain/` + `application/`)
  - `uv run --no-sync pytest` → `exit 0` (`92 passed, 0 failed, 6 warnings in 1.59s` across `services/notification/`, `services/profile/`, `shared/`, `contracts/ports/tests/`)
  - `uv run --no-sync python tools/check_licences.py` → `exit 0` (`All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
- **Files Created / Modified:**
  - Root (user-approved exceptions): `pyproject.toml` (added `services.notification` to `[tool.importlinter]` contracts), `.env.example` (added `NOTIFICATION_PORT=8006` and `NOTIFICATION_RETENTION_DAYS=90`)
  - `services/notification/`: `SPEC.md`, `pyproject.toml`, `__init__.py`, `main.py`, `domain/__init__.py`, `domain/entities.py`, `domain/rules.py`, `ports/__init__.py`, `ports/repository.py`, `application/__init__.py`, `application/config.py`, `application/use_cases.py`, `adapters/__init__.py`, `adapters/db/__init__.py`, `adapters/db/models.py`, `adapters/db/repository.py`, `api/__init__.py`, `api/routes.py`, `api/main.py`, `migrations/alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/0001_initial_notification.py`
  - `services/notification/tests/`: `__init__.py`, `unit/__init__.py`, `unit/test_notification_rules.py`, `integration/__init__.py`, `integration/test_notification_db.py`, `contract/__init__.py`, `contract/test_notification_contract.py`
  - `contracts/fakes/notification_fake.py` (added `ingest_event` with `COM-001`–`COM-005` & `EVT-007` parity and `InMemoryNotificationClient = NotificationFake` alias)

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:**
  - Both `PH-03` and `PH-04` are now `completed`, unlocking **Wave 3 (`PH-05` `05-discovery-core.md`)** and **`PH-11` (`11-web-shell.md`)**.
  - `POST /internal/events` accepts both `OutboxEvent` envelopes (`LocalHttpOutboxAdapter`) and flat `EVT-007` payloads (`SVC-001`'s `HttpDataClearFanout`) with `v1.(N-1)` additive extra fields allowed.
  - Non-blocking note: `services/notification/api/routes.py` names the dismiss path param `{notification_id}` while OpenAPI uses `{id}` (identical on the wire; `Path(alias="id")` can align literal spec keys if needed in `PH-15`).
