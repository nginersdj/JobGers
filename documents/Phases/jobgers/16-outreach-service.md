---
doc_type: phase_prd
phase_id: PH-16
phase_number: 16
phase_slug: "16-outreach-service"
title: "SVC-007 Next-Slice Hiring Manager Outreach Service"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 9
depends_on: ["PH-07", "PH-09"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 16
estimated_loc: 1400
owns_paths:
  - "services/outreach/"
  - "contracts/fakes/outreach_fake.py"
  - "contracts/ports/tests/test_contact_finder_contract.py"
  - "pyproject.toml"
  - "uv.lock"
  - ".env.example"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/profile/"
  - "services/discovery/"
  - "services/pack/"
  - "services/tracker/"
  - "services/email-sync/"
  - "services/notification/"
  - "apps/"
prd_ids_covered: ["FR-010", "BR-001", "BR-007", "MET-005", "NFR-007"]
tech_ids_covered: ["SVC-007", "DB-007", "API-014", "EVT-007", "PORT-001", "PORT-005", "INT-006", "SEC-001", "SEC-006"]
completed_at: "2026-12-07T19:41:21+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement Next-slice `SVC-007` (`outreach-service`) on `127.0.0.1:8007` (gated by `FEATURE_OUTREACH_ENABLED`, default `false` in `.env`) with its isolated SQLite WAL database (`DB-007`), `PORT-005 ContactFinder` (`PublicSearchContactAdapter`, `FakeContactFinder`, max 5 public contacts), truthful cold-outreach drafting (`BR-001` via `PORT-001` & `/prompts/draft_outreach/v1.md`), strict manual-send-only enforcement (`BR-007` — zero auto-sending), and `API-014`.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `07-pack-core.md` (`PH-07`) AND `09-tracker-service.md` (`PH-09`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-007`, §9.2 `OutreachDraft`, §11 `API-014`, §12.1 `PORT-005`, §12.4 `INT-006`, §17.3 `SVC-007`) verbatim.
3. **Strict manual-send-only invariant (`BR-007`, `NFR-007`):** `SVC-007` must expose ZERO message-sending, email-sending, or LinkedIn-automation capability. Users only copy/edit drafts and optionally mark `mark_sent_manually=true`.
4. **Feature flag enforcement:** When `FEATURE_OUTREACH_ENABLED=false`, `API-014` returns `503 FEATURE_DISABLED`.
5. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never modify other services or `apps/`.
6. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver a fully tested, isolated, feature-flagged `SVC-007` (`outreach-service`) satisfying `UC-017`–`UC-018`, `FR-010.AC1`–`AC2`, `BR-001`, `BR-007` (PhonePe worked example), `PORT-005` contract parity, and its entire §17.3 Completion Contract.

## 1.2 In-Scope Deliverables
- `services/outreach/SPEC.md` and hexagonal package (`domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`).
- `DB-007` (`data/outreach/service.db`): `outreach_drafts` (index `(tracked_application_id)`), `processed_events`.
- `PORT-005 ContactFinder` (`PublicSearchContactAdapter`, `FakeContactFinder`, max 5 public `{name, title, profile_url}` entries) + `contracts/ports/tests/test_contact_finder_contract.py`.
- `API-014` (`POST /v1/outreach/discover`, `GET/PATCH/DELETE /v1/outreach/{id}`): returns editable role-tailored template even when 0 contacts are found (`FR-010.AC2`), logs manual send date back to `SVC-004` via `API-009` on `mark_sent_manually=true`, supports `EVT-007` full wipe.
- Updated `contracts/fakes/outreach_fake.py`.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Cold Outreach UI panel & `JRN-005` E2E — handled in `PH-17` (`17-outreach-ui.md`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-07` ([07-pack-core.md](./07-pack-core.md)) | `completed` | `/prompts/draft_outreach/v1.md`, `PORT-001` adapters & `BR-001` verifier pattern | `grep -E "^status: completed" documents/Phases/jobgers/07-pack-core.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/07-pack-core.md` |
| `PH-09` ([09-tracker-service.md](./09-tracker-service.md)) | `completed` | `API-009`, `contracts/fakes/tracker_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/09-tracker-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/09-tracker-service.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-007`, §9.2 `OutreachDraft`, §10.2 `FLW-005`, §11 `API-014`, §12.1 `PORT-005`, §12.4 `INT-006`, §17.3 `SVC-007` | Exact schema, feature flag, port signature, completion contract |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-010` (AC1–AC2), `BR-001`, `BR-007` (PhonePe worked example), `MET-005` | Worked example & fallback template rule |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/outreach/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # HiringManagerContact, OutreachDraft
│   └── rules.py                     # BR-001 background verification + BR-007 manual-only guard
├── application/
│   ├── config.py                    # OUTREACH_* pydantic-settings (PORT=8007, FEATURE_OUTREACH_ENABLED=false)
│   └── use_cases.py                 # UC-017 discover & draft, UC-018 edit/mark-sent/discard
├── ports/
│   ├── repository.py
│   ├── contact_finder.py            # PORT-005 ContactFinder protocol
│   └── clients.py                   # Sync API-001 & API-009 client protocols
├── adapters/
│   ├── db/{models.py, repository.py}# SQLite WAL + EVT-007 wipe
│   ├── contacts/
│   │   ├── public_search_adapter.py # PublicSearchContactAdapter (INT-006, max 5)
│   │   └── fake_contact_finder.py   # FakeContactFinder
│   └── http_clients.py
├── api/{routes.py, main.py}         # API-014 (503 when flag false), /internal/events, /healthz, /readyz, /metrics
├── migrations/{env.py, versions/0001_initial_outreach.py}
└── tests/
    ├── unit/test_outreach_domain.py
    ├── integration/test_outreach_db.py
    └── contract/test_outreach_contract.py

contracts/fakes/outreach_fake.py
contracts/ports/tests/test_contact_finder_contract.py
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/outreach/`, `contracts/fakes/outreach_fake.py`, `contracts/ports/tests/test_contact_finder_contract.py`.
- **Forbidden paths (`forbidden_paths`):** All other `services/*`, `apps/`, `documents/PRD-*`.
- **Size budget:** ≤ 18 files, ≤ 1,500 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`UC-017` (`POST /v1/outreach/discover`):** Fetches application via `API-009` and real bullets via `API-001`, calls `PORT-005.find_hiring_managers(company, role, location)` (max 5 public results), calls `PORT-001` (`draft_outreach/v1.md`) enforcing `BR-001`. If `PORT-005` returns `[]` or times out, still returns `200 OK` with `contacts: []` and a role-tailored editable message template (`FR-010.AC2`).
- **`UC-018` (`PATCH/DELETE /v1/outreach/{id}`):** Updates `draft_message`; when `mark_sent_manually=true`, records `sent_manually_at` and logs outreach entry on `SVC-004` timeline via `API-009`. `DELETE` discards draft with zero effect on `TrackedApplication`.

## 5.2 Data Models, Storage & Migrations
- `DB-007` (`data/outreach/service.db`, SQLite WAL): `outreach_drafts`, `processed_events`.

## 5.3 Contracts, APIs, Events & Ports
- Exposes `API-014`; consumes `API-001`, `API-009`, `EVT-007`; implements `PORT-005` (`INT-006`).

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-007` | PhonePe manual-send-only example | Lists 2 PhonePe engineering managers + 4-sentence draft; user edits & marks manually sent; zero automated sending endpoints or SMTP/LinkedIn write calls exist. |
| `FR-010.AC2` | Zero contacts found | Returns `contacts: []` + editable role-tailored template cleanly. |
| Feature Flag | `FEATURE_OUTREACH_ENABLED=false` | Returns `503 FEATURE_DISABLED` cleanly without touching DB. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-001`, `SEC-006` (only public profile metadata stored; zero bulk harvesting).
- **Config:** `OUTREACH_PORT=8007`, `OUTREACH_DB_PATH`, `FEATURE_OUTREACH_ENABLED=false`.
- **Observability:** `structlog` + `X-Correlation-ID`, `/metrics` (`MET-005` contact hit rate).

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Scaffold `services/outreach/` and write `SPEC.md` + `pyproject.toml`.
- [x] **T-02:** Implement `domain/` (`BR-001`, `BR-007`), `ports/`, and `application/use_cases.py` (`UC-017`–`UC-018`).
- [x] **T-03:** Implement `adapters/db/` (`DB-007` + Alembic), `adapters/contacts/`, `http_clients.py`, and `api/` routes + `main.py`.
- [x] **T-04:** Write unit, integration, contract, and `PORT-005` tests (`test_FR010_*`, `test_BR007_*`) and update `contracts/fakes/outreach_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_BR007_phonepe_worked_example_manual_send_only` | Unit / Int | `BR-007`, `BR-001`, `FR-010.AC1` | Returns ≤5 contacts + truthful draft; zero auto-send capability |
| `test_FR010_AC2_zero_contacts_returns_editable_template` | Unit / Int | `FR-010.AC2` | Empty contacts still returns `200` + role-tailored template |
| `test_FEATURE_OUTREACH_disabled_returns_503` | Integration | `API-014` | Returns `503 FEATURE_DISABLED` when flag is false |
| `contracts/ports/tests/test_contact_finder_contract.py` | Port Contract | `PORT-005`, `INT-006` | `PublicSearchContactAdapter` (mocked) & `FakeContactFinder` pass |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/outreach/ contracts/fakes/outreach_fake.py contracts/ports/tests/test_contact_finder_contract.py
uv run ruff check services/outreach/ contracts/fakes/outreach_fake.py contracts/ports/tests/test_contact_finder_contract.py
uv run pyright services/outreach/ contracts/fakes/outreach_fake.py contracts/ports/tests/test_contact_finder_contract.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration, contract & port tests (>=85% coverage)
uv run pytest services/outreach/tests/ contracts/ports/tests/test_contact_finder_contract.py --cov=services/outreach/domain --cov=services/outreach/application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-007`)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-017`–`UC-018`, `FR-010.AC1`–`AC2`, `BR-001`, `BR-007` (PhonePe example), and feature flag verified by passing tests
- [x] `API-014` and `PORT-005` contract tests green; passes isolation with faked `SVC-001`/`SVC-004`/`PORT-001`/`PORT-005`
- [x] Starts on `127.0.0.1:8007` with own `DB-007` + Alembic migrations; lookup + draft `<30s`
- [x] `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%; `SPEC.md` & `outreach_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-16` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T19:41:21+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` `12/12 PASS` in Round 2 after resolving `[DEV-01]`–`[DEV-04]` and `[TEST-01]`–`[TEST-02]`)
- **Git Commit / Diff Ref:** `local-verified` (ready in working tree for user review and commit)
- **Commands Executed & Results:**
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/16-outreach-service.md" --mode pre-completion` → `exit 0` (`43` changed files within `owns_paths`, `0 error(s), 0 warning(s)`, `VERDICT: PASS`)
  - `uv run --frozen --all-packages ruff format --check services/outreach/ contracts/fakes/outreach_fake.py contracts/ports/tests/test_contact_finder_contract.py` → `exit 0` (`37 files already formatted`)
  - `uv run --frozen --all-packages ruff check services/outreach/ contracts/fakes/outreach_fake.py contracts/ports/tests/test_contact_finder_contract.py` → `exit 0` (`All checks passed!`)
  - `uv run --frozen --all-packages pyright services/outreach/ contracts/fakes/outreach_fake.py contracts/ports/tests/test_contact_finder_contract.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run --frozen --all-packages lint-imports` → `exit 0` (`Analyzed 244 files, 1072 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run --frozen --all-packages pytest services/outreach/tests/ contracts/ports/tests/test_contact_finder_contract.py --cov=services/outreach/domain --cov=services/outreach/application --cov-report=term-missing --cov-fail-under=85 -v` → `exit 0` (`35 passed, 1 warning in 1.24s`; coverage `98.61%`: `domain/entities.py 97%`, `domain/rules.py 100%`, `application/config.py 100%`, `application/use_cases.py 98%`)
  - Full Python workspace `ruff format --check` / `ruff check` / `pyright` (`tools/ services/ shared/ contracts/`) → `exit 0` (`226 files already formatted`, `All checks passed!`, `0 errors, 0 warnings, 0 informations`)
  - Full Python workspace `uv run --frozen --all-packages pytest -q` (with temporary `*_DB_PATH` & `*_BLOB_DIR`) → `exit 0` (`248 passed, 7 warnings in 6.94s`)
  - `uv run --frozen --all-packages python tools/check_licences.py` → `exit 0` (`All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
  - `uv run --frozen --all-packages pip-audit` → `exit 0` (`No known vulnerabilities found`)
  - Live `uvicorn services.outreach.main:app --host 127.0.0.1 --port 18007` smoke test → `exit 0` (`/healthz 200`, `/readyz 200`, `/metrics 200`)
- **Files Created / Modified:**
  - Root workspace config (user-approved `owns_paths`): `pyproject.toml`, `uv.lock`, `.env.example`
  - `services/outreach/`: `SPEC.md`, `pyproject.toml`, `__init__.py`, `main.py`, `domain/{__init__.py,entities.py,rules.py}`, `ports/{__init__.py,repository.py,contact_finder.py,clients.py}`, `application/{__init__.py,config.py,use_cases.py}`, `adapters/{__init__.py,http_clients.py,llm_provider.py}`, `adapters/db/{__init__.py,models.py,repository.py}`, `adapters/contacts/{__init__.py,fake_contact_finder.py,public_search_adapter.py}`, `api/{__init__.py,routes.py,main.py}`, `migrations/{alembic.ini,env.py,script.py.mako,versions/0001_initial_outreach.py}`
  - `services/outreach/tests/`: `__init__.py`, `unit/{__init__.py,test_outreach_domain.py,test_outreach_adapters.py}`, `integration/{__init__.py,test_outreach_db.py}`, `contract/{__init__.py,test_outreach_contract.py}`
  - `contracts/`: `fakes/outreach_fake.py`, `ports/tests/test_contact_finder_contract.py`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **User-Approved Execution Decisions (2026-12-07):**
  - `owns_paths` extended to cover `pyproject.toml` (`services.outreach` in `[tool.importlinter]`), `uv.lock` (`jobgers-outreach==0.1.0`), and `.env.example` (`OUTREACH_PORT=8007`, `OUTREACH_CONTACT_PROVIDER=fake`, `OUTREACH_CONTACT_API_KEY=`), following the `PH-07`/`PH-09` precedent.
  - `POST /v1/outreach/discover` returns `201 Created` consistently per `contracts/openapi/svc-007-outreach.yaml` (including when `PORT-005` returns `[]` or times out and falls back to a role-tailored editable template per `FR-010.AC2`).
  - `UC-018` (`mark_sent_manually=true`) reads `TrackedApplication` via `GET /v1/applications` and logs the manual outreach date back to `SVC-004` via `PATCH /v1/applications/{id}` (`notes`) without modifying `services/tracker/`.
- **Notes for Downstream Phases:** Unlocks final phase `PH-17` (`17-outreach-ui.md`) once `PH-15` is also `completed`.
