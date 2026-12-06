---
doc_type: phase_prd
phase_id: PH-02
phase_number: 2
phase_slug: "02-shared-contracts"
title: "Shared Kernel, OpenAPI/Event Contracts, Port Suites & Fakes"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 1
depends_on: ["PH-01"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 22
estimated_loc: 1800
owns_paths:
  - "shared/"
  - "contracts/"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/"
  - "apps/"
  - "infra/"
prd_ids_covered: ["NFR-001", "NFR-003", "NFR-005"]
tech_ids_covered: ["DEC-007", "DEC-008", "DEC-011", "DEC-015", "DEC-016", "DEC-018", "DEC-019", "API-001", "API-002", "API-003", "API-004", "API-005", "API-006", "API-007", "API-008", "API-009", "API-010", "API-011", "API-012", "API-013", "API-014", "EVT-001", "EVT-002", "EVT-003", "EVT-004", "EVT-005", "EVT-006", "EVT-007", "PORT-001", "PORT-002", "PORT-003", "PORT-004", "PORT-005", "PORT-006", "PORT-007", "SEC-001", "SEC-002"]
completed_at: "2026-12-06T19:44:01+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Deliver the strictly allow-listed `shared/jobgers_shared` utility package (Tech PRD §7.6), all contract-first OpenAPI 3.1 specs (`API-001`..`API-014`), JSON Schema Draft 2020-12 event specs (`EVT-001`..`EVT-007`), reusable port protocol definitions & contract test suites (`PORT-001`..`PORT-007`), and baseline in-memory test doubles in `/contracts/fakes/` so all microservices and the React UI can be developed in parallel with zero coupling.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `01-repo-foundation.md`. Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-01` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§7.6, §11, §12) verbatim.
3. **Strict shared-code allow-list (Tech PRD §7.6):** `shared/jobgers_shared` may contain ONLY: `DomainError` base classes, RFC 7807 `ProblemDetails` error mapper, `structlog` PII-scrubbing logger setup, `X-Correlation-ID` & `X-Jobgers-Session` middleware, `UUIDv7` generator, `OutboxEvent` envelope schema, and `Clock`/`Storage`/`SecretStore`/`EventBus` port protocols + local adapters (`PORT-006`, `PORT-007`). **ZERO business logic, domain entities, SQLAlchemy models, or DB access.**
4. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `shared/` and `contracts/`. Never touch `services/`, `apps/`, or `infra/`.
5. **Zero unlisted dependencies:** Use only pinned libraries from Tech PRD §6 (`pydantic 2.14.4`, `pydantic-settings 2.16.3`, `structlog 26.1.0`, `httpx 0.29.0`, `pytest 9.2.0`).
6. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if any contract schema conflicts with the Tech PRD.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Provide the shared infrastructure primitives (`jobgers_shared`) and 100% of contract-first OpenAPI 3.1, event JSON Schema, port contract test suites, and baseline in-memory service fakes so Waves 2–7 can execute in parallel without cross-service imports.

## 1.2 In-Scope Deliverables
- `shared/jobgers_shared/`: `errors.py` (`DomainError` + RFC 7807 mapper), `logging.py` (`structlog` JSON + PII redactor for `api_key`, `password`, `token`, `email_body`, `resume_text`), `middleware.py` (`X-Correlation-ID` + `X-Jobgers-Session` + strict `http://127.0.0.1:3000` CORS), `ids.py` (`UUIDv7`), `outbox.py` (`OutboxEvent` envelope + `LocalHttpOutboxAdapter` for `PORT-006`), `ports.py` (`PORT-007` `Clock`, `Storage`, `SecretStore` + `SystemClock`/`LocalFsStorage`/`DotEnvSecretStore` and `FrozenClock`/`TempStorage`/`DictSecretStore`).
- `contracts/openapi/`: `svc-001-profile.yaml` through `svc-007-outreach.yaml` covering `API-001`..`API-014` verbatim from Tech PRD §11.
- `contracts/events/`: `evt-001-fetch-completed.schema.json` through `evt-007-data-clear-requested.schema.json` (JSON Schema Draft 2020-12).
- `contracts/ports/tests/`: Reusable pytest contract suites for `PORT-006` (`test_event_bus_contract.py`) and `PORT-007` (`test_core_ports_contract.py`), plus protocol stubs for `PORT-001`..`PORT-005`.
- `contracts/fakes/`: Baseline in-memory test doubles (`profile_fake.py`, `discovery_fake.py`, `pack_fake.py`, `tracker_fake.py`, `email_sync_fake.py`, `notification_fake.py`, `outreach_fake.py`) conforming to the OpenAPI schemas.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Service implementations (`services/*`) — handled in `PH-03`..`PH-10`, `PH-16`.
- Provider-specific port contract tests for `PORT-001`..`PORT-005` adapters — finalized alongside each adapter phase (`PH-06`, `PH-07`, `PH-08`, `PH-10`, `PH-16`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-01` ([01-repo-foundation.md](./01-repo-foundation.md)) | `completed` | `pyproject.toml`, `Makefile`, `infra/bundle-manifest.json` | `grep -E "^status: completed" documents/Phases/jobgers/01-repo-foundation.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/01-repo-foundation.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §7.4, §7.6, §10.1, §11 (`API-001`..`API-014`, `EVT-001`..`EVT-007`), §12.1 (`PORT-001`..`PORT-007`), §12.3, §13 (`SEC-001`, `SEC-002`) | Exact contract endpoints, error codes, event payloads, port method signatures, and shared-code allow-list |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
shared/jobgers_shared/
├── pyproject.toml                   # Package metadata (jobgers-shared 0.1.0)
├── __init__.py
├── errors.py                        # DomainError hierarchy + RFC 7807 ProblemDetails mapper
├── logging.py                       # structlog JSON setup + PII/secret redaction processor
├── middleware.py                    # X-Correlation-ID, X-Jobgers-Session, strict localhost CORS
├── ids.py                           # Time-ordered UUIDv7 generator (deterministic test hook)
├── outbox.py                        # OutboxEvent schema, PORT-006 EventBus, LocalHttpOutboxAdapter, InMemoryEventBus
├── core_ports.py                    # PORT-007 Clock/Storage/SecretStore + real & fake adapters
└── tests/
    └── test_shared_primitives.py    # Unit tests for PII scrubbing, UUIDv7, RFC 7807, session header

contracts/
├── openapi/
│   ├── svc-001-profile.yaml         # API-001..API-003
│   ├── svc-002-discovery.yaml       # API-004..API-006
│   ├── svc-003-pack.yaml            # API-007..API-008
│   ├── svc-004-tracker.yaml         # API-009..API-010
│   ├── svc-005-email-sync.yaml      # API-011..API-012
│   ├── svc-006-notification.yaml    # API-013
│   └── svc-007-outreach.yaml        # API-014
├── events/
│   ├── evt-001-fetch-completed.schema.json
│   ├── evt-002-job-approved.schema.json
│   ├── evt-003-email-status-detected.schema.json
│   ├── evt-004-email-ambiguous-flagged.schema.json
│   ├── evt-005-silent-followup-due.schema.json
│   ├── evt-006-integration-issue.schema.json
│   └── evt-007-data-clear-requested.schema.json
├── ports/
│   ├── protocols.py                 # Typed Python Protocols for PORT-001..PORT-005
│   └── tests/
│       ├── test_event_bus_contract.py
│       └── test_core_ports_contract.py
└── fakes/
    ├── __init__.py
    ├── profile_fake.py              # Seeded 18-bullet master resume fixture
    ├── discovery_fake.py
    ├── pack_fake.py
    ├── tracker_fake.py
    ├── email_sync_fake.py
    ├── notification_fake.py
    └── outreach_fake.py
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `shared/`, `contracts/`.
- **Forbidden paths (`forbidden_paths`):** `documents/PRD-Non-Tech/`, `documents/PRD-Tech/`, `services/`, `apps/`, `infra/`.
- **Layering rule:** `shared/jobgers_shared` imports ZERO modules from `services/*` or `apps/*`.
- **Size budget:** ≤ 25 files, ≤ 2,000 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`errors.py`:** `DomainError(code: str, message: str, status_code: int = 400, details: dict | None = None)` + FastAPI exception handler producing RFC 7807 `ProblemDetails` (`type`, `title`, `status`, `detail`, `error_code`, `correlation_id`).
- **`logging.py` (`SEC-002`, `DEC-019`):** `structlog` JSON processor scrubbing keys matching `api_key`, `password`, `token`, `secret`, `authorization`, `email_body`, `resume_text`, `cover_letter_text`.
- **`middleware.py` (`SEC-001`):** Rejects requests missing or mismatching `X-Jobgers-Session` (exempting `/healthz` and `/readyz`), propagates `X-Correlation-ID` into `structlog` contextvars, enforces CORS allow-origin `http://127.0.0.1:3000`.
- **`outbox.py` (`PORT-006`, `ADR-005`):** `LocalHttpOutboxAdapter` delivers `OutboxEvent` payloads via `httpx.AsyncClient` (`5s` timeout, 3x exponential backoff + jitter, `Event-ID` + `X-Correlation-ID` + `X-Jobgers-Session` headers); `InMemoryEventBus` for isolated service tests.
- **`core_ports.py` (`PORT-007`):** `SystemClock`/`FrozenClock`, `LocalFsStorage`/`TempStorage` (enforcing path traversal protection + 10 MB cap), `DotEnvSecretStore`/`DictSecretStore`.

## 5.2 Data Models, Storage & Migrations
N/A — no database owned by this phase (only Pydantic DTOs and JSON Schemas).

## 5.3 Contracts, APIs, Events & Ports
- Every `API-001`..`API-014` OpenAPI 3.1 file must define exact paths, HTTP methods, request/response schemas, error codes (`400`, `401`, `404`, `409`, `413`, `422`, `429`, `500`, `503`), and `Idempotency-Key` / `X-Jobgers-Session` headers from Tech PRD §11.
- Every `EVT-001`..`EVT-007` JSON Schema Draft 2020-12 file must enforce `event_id`, `correlation_id`, and all required payload fields from Tech PRD §11 with `additionalProperties: true` for `v1.(N-1)` forward/backward compatibility.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `SEC-001` | Local CSRF / DNS-rebinding defense | Middleware rejects missing/invalid `X-Jobgers-Session` with `403 FORBIDDEN_SESSION`. |
| `SEC-002` | Zero PII/secrets in logs | Unit test logs a dict containing `api_key`, `password`, `resume_text`, `email_body` and asserts `[REDACTED]` in serialized JSON output. |
| `DEC-011` | `v1.(N-1)` compatibility | Event JSON Schemas ignore additive unknown fields so partial upgrades never fail deserialization. |

## 5.5 Security, Config & Observability Controls
- **Security (`SEC-001`, `SEC-002`):** Enforced in `middleware.py`, `logging.py`, and `core_ports.py`.
- **Config:** Zero hard-coded paths or URLs; all adapters accept typed config arguments.
- **Observability:** `X-Correlation-ID` bound to every log event.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Implement `shared/jobgers_shared/` (`errors.py`, `logging.py`, `middleware.py`, `ids.py`, `outbox.py`, `core_ports.py`) and `tests/test_shared_primitives.py`.
- [x] **T-02:** Author all 7 OpenAPI 3.1 specs in `contracts/openapi/svc-001-profile.yaml`..`svc-007-outreach.yaml` covering `API-001`..`API-014`.
- [x] **T-03:** Author all 7 JSON Schema Draft 2020-12 event specs in `contracts/events/evt-001-*.schema.json`..`evt-007-*.schema.json`.
- [x] **T-04:** Create `contracts/ports/protocols.py`, reusable port contract tests (`PORT-006`, `PORT-007`), and baseline fakes in `contracts/fakes/`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `shared/jobgers_shared/tests/test_shared_primitives.py` | Unit | `SEC-001`, `SEC-002`, `DEC-007`, `DEC-018`, `DEC-019` | 100% pass, ≥ 85% coverage, 0 PII leaked in logs |
| `contracts/ports/tests/test_event_bus_contract.py` | Port Contract | `PORT-006`, `DEC-008` | Both `LocalHttpOutboxAdapter` (mocked transport) and `InMemoryEventBus` pass |
| `contracts/ports/tests/test_core_ports_contract.py` | Port Contract | `PORT-007`, `SEC-002`, `SEC-007` | Real & fake `Clock`/`Storage`/`SecretStore` pass identically |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check shared/ contracts/
uv run ruff check shared/ contracts/
uv run pyright shared/ contracts/

# 2. Validate OpenAPI 3.1 & JSON Schema syntax
uv run python -c "import glob, yaml, json; [yaml.safe_load(open(f)) for f in glob.glob('contracts/openapi/*.yaml')]; [json.load(open(f)) for f in glob.glob('contracts/events/*.json')]"

# 3. Unit & port contract tests with coverage gate
uv run pytest shared/ contracts/ports/tests/ --cov=shared/jobgers_shared --cov-fail-under=85

# 4. Architecture boundary check
uv run lint-imports
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] All §7.1 tests pass 100% with ≥ 85% coverage on `shared/jobgers_shared`
- [x] All 14 `API-xxx` OpenAPI specs and 7 `EVT-xxx` JSON Schemas parse cleanly and match Tech PRD §11
- [x] Zero business logic or DB models inside `shared/jobgers_shared`; zero edits in `forbidden_paths`
- [x] Baseline fakes exist for all 7 services under `contracts/fakes/`

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test output, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-02` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-06T19:44:01+05:30`
- **Completed By:** `phase-exec-team` (Developer + Tester + QC, 12/12 PASS in Round 2)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree on top of `PH-01`, ready for user review & commit)
- **Commands Executed & Results:**
  - `make check` (`ruff format --check`, `ruff check`, `pyright`, `pytest`, `pip-audit`, `tools/check_licences.py`) → `exit 0` (`24 files already formatted`, `All checks passed!`, `0 errors, 0 warnings, 0 informations`, `49 passed`, `No known vulnerabilities found`, `All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
  - `uv run --no-sync pytest shared/ contracts/ports/tests/ --cov=shared/jobgers_shared --cov-report=term-missing --cov-fail-under=85` → `exit 0` (`49 passed`, `98.63%` total coverage on `shared/jobgers_shared`)
  - `uv run --no-sync python -c "import glob, yaml, json; oas=[yaml.safe_load(open(f)) for f in sorted(glob.glob('contracts/openapi/*.yaml'))]; evts=[json.load(open(f)) for f in sorted(glob.glob('contracts/events/*.json'))]; print(f'OpenAPI specs: {len(oas)}, Event schemas: {len(evts)}')"` → `exit 0` (`OpenAPI specs: 7, Event schemas: 7`)
  - `uv run lint-imports` → deferred until `services/` exists in `PH-03` (`Could not find package 'services' in your Python path.`; guarded in `Makefile` and approved in `implementation_plan.md`)
- **Files Created / Modified:**
  - Root (user-approved workspace sync): `pyproject.toml` (added `pytest-cov==7.1.0` dev pin), `uv.lock` (regenerated via `uv sync --all-packages`)
  - `shared/jobgers_shared/`: `pyproject.toml`, `py.typed`, `__init__.py`, `ids.py`, `errors.py`, `logging.py`, `middleware.py`, `outbox.py`, `core_ports.py`, `tests/__init__.py`, `tests/test_shared_primitives.py`
  - `contracts/`: `__init__.py`, `ports/__init__.py`, `ports/protocols.py`, `ports/tests/__init__.py`, `ports/tests/test_core_ports_contract.py`, `ports/tests/test_event_bus_contract.py`
  - `contracts/openapi/`: `svc-001-profile.yaml`, `svc-002-discovery.yaml`, `svc-003-pack.yaml`, `svc-004-tracker.yaml`, `svc-005-email-sync.yaml`, `svc-006-notification.yaml`, `svc-007-outreach.yaml`
  - `contracts/events/`: `evt-001-fetch-completed.schema.json`, `evt-002-job-approved.schema.json`, `evt-003-email-status-detected.schema.json`, `evt-004-email-ambiguous-flagged.schema.json`, `evt-005-silent-followup-due.schema.json`, `evt-006-integration-issue.schema.json`, `evt-007-data-clear-requested.schema.json`
  - `contracts/fakes/`: `__init__.py`, `profile_fake.py`, `discovery_fake.py`, `pack_fake.py`, `tracker_fake.py`, `email_sync_fake.py`, `notification_fake.py`, `outreach_fake.py`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:**
  - Unlocks parallel Wave 2 (`PH-03` `03-profile-service.md` and `PH-04` `04-notification-service.md`).
  - User-approved `implementation_plan.md` adjustments recorded: (1) root `pyproject.toml` (`pytest-cov==7.1.0`) and `uv.lock` (`fastapi==0.165.0`, `pydantic==2.14.4`, `pydantic-settings==2.16.3`, `structlog==26.1.0`, `httpx==0.29.0`) updated via `uv sync`; (2) `uv run lint-imports` activates once `PH-03` creates `services/`; (3) `PORT-007` module standardized as `shared/jobgers_shared/core_ports.py` per §4.1/§6.
  - Services install `jobgers-shared` via the workspace and import primitives from `jobgers_shared.*`, port protocols from `contracts.ports.protocols`, and test doubles from `contracts.fakes.*`.
