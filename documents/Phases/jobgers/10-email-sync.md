---
doc_type: phase_prd
phase_id: PH-10
phase_number: 10
phase_slug: "10-email-sync"
title: "SVC-005 Read-Only Email Sync & Ambiguous Review Queue"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 6
depends_on: ["PH-09"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 20
estimated_loc: 1900
owns_paths:
  - "services/email-sync/"
  - "contracts/fakes/email_sync_fake.py"
  - "contracts/ports/tests/test_email_reader_contract.py"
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
  - "services/notification/"
  - "services/outreach/"
  - "apps/"
prd_ids_covered: ["FR-008", "BR-006", "MET-004", "NFR-003", "NFR-007", "EC-003", "RISK-003", "DEP-002"]
tech_ids_covered: ["SVC-005", "DB-005", "SM-005", "SM-006", "API-011", "API-012", "EVT-003", "EVT-004", "EVT-006", "EVT-007", "PORT-003", "INT-005", "DEC-014", "SEC-002", "SEC-004", "RISK-T05"]
completed_at: "2026-12-07T19:47:39+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement `SVC-005` (`email-sync-service`) on `127.0.0.1:8005` with its isolated SQLite WAL database (`DB-005`), strictly read-only `PORT-003 EmailReader` adapters (`ImapReadOnlyAdapter` via stdlib `imaplib.IMAP4_SSL` `readonly=True` + optional `GmailOAuthAdapter` via `httpx` `gmail.readonly`), rules-first + optional `PORT-001` status classifier, strict `BR-006` / `EC-003` multi-role ambiguity flagging (0% false auto-update), `SM-005` & `SM-006`, `API-011`–`API-012`, and `EVT-003`/`004`/`006`. Runs in parallel with `PH-11` (`11-web-shell.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `09-tracker-service.md` (`PH-09`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-09` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-005`, §9.2 `EmailConnection` & `EmailScanEvent`, §9.3 `SM-005` & `SM-006`, §11 `API-011`–`API-012`, §12.1 `PORT-003`, §12.4 `INT-005`, §17.3 `SVC-005`) verbatim.
3. **Strict read-only email invariant (`SEC-004`, `NFR-007`):** `ImapReadOnlyAdapter` MUST open folders exclusively with `readonly=True` and expose ZERO send/reply/delete/flag-write methods. `GmailOAuthAdapter` requests ONLY `gmail.readonly` via direct `httpx` (zero vendor SDKs).
4. **Never store credentials in SQLite or log email bodies (`SEC-002`):** App Password / OAuth tokens come strictly from `.env` via `PORT-007 SecretStore`. Store only ≤400-char minimized snippets in `DB-005`, never full email bodies.
5. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never touch `apps/` (parallel Wave 6 peer) or any other service.
6. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver a fully tested, isolated, contract-verified `SVC-005` (`email-sync-service`) satisfying `UC-012`–`UC-014`, `FR-008.AC1`–`AC3`, `BR-006` (Zepto worked example), `EC-003`, `SM-005`, `SM-006`, `PORT-003` contract parity, and its entire §17.3 Completion Contract.

## 1.2 In-Scope Deliverables
- `services/email-sync/SPEC.md` and hexagonal package (`domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`).
- `DB-005` (`data/email-sync/service.db`): `email_connections`, `email_scan_events` (`UNIQUE(provider_message_id)`), `outbox_events`, `processed_events`.
- `domain/classifier.py`: Rules-first company/role matcher + optional `PORT-001` classifier enforcing `BR-006` (auto-emit `EVT-003` ONLY when `confidence >= 0.85` AND `candidate_count == 1`; if `>= 2` active roles at the same company or `< 0.85`, ALWAYS route to `NeedsReview` + `EVT-004`).
- `adapters/email/`: `ImapReadOnlyAdapter` (configurable `IMAP_FOLDER`, `RISK-T05`, RFC 822 MIME decoding), `GmailOAuthAdapter`, and `FakeReadOnlyInbox` with `.eml` fixtures.
- `API-011` (`GET/PUT/DELETE /v1/email/connection`, `POST /v1/email/check` returning `{auto_updated, ambiguous_flagged, ignored}`; auth error marks `Expired` + `EVT-006` leaving tracker untouched `FR-008.AC3`) and `API-012` (`GET /v1/email/ambiguous`, `POST /v1/email/ambiguous/{id}/resolve`).
- `contracts/ports/tests/test_email_reader_contract.py` and updated `contracts/fakes/email_sync_fake.py`.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Ambiguous Email Review Drawer UI — handled in `PH-14` (`14-tracker-ui.md`).
- Web shell & setup wizard UI — handled in `PH-11` (`11-web-shell.md`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-09` ([09-tracker-service.md](./09-tracker-service.md)) | `completed` | `API-009`, `EVT-003` consumer contract, `contracts/fakes/tracker_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/09-tracker-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/09-tracker-service.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-005`, §9.2 (`EmailConnection`, `EmailScanEvent`), §9.3 (`SM-005`, `SM-006`), §11 `API-011`–`API-012` & `EVT-003`/`004`/`006`/`007`, §12.1 `PORT-003`, §12.4 `INT-005`, §13 `SEC-004`, §17.3 `SVC-005`, `RISK-T05` | Exact schemas, read-only enforcement, state machines, and completion contract |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-008` (AC1–AC3), `BR-006` (Zepto worked example), `EC-003`, `NFR-007` | Multi-role ambiguity and expired-auth expectations |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/email-sync/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # EmailConnection, EmailScanEvent
│   ├── classifier.py                # BR-006 rules-first + optional LLM matcher (0% false auto-update)
│   └── state_machines.py            # SM-005 (match_status) & SM-006 (connection status)
├── application/
│   ├── config.py                    # EMAIL_SYNC_* pydantic-settings (PORT=8005, THRESHOLD=0.85)
│   └── use_cases.py                 # UC-012 connect/test, UC-013 check/classify, UC-014 resolve/dismiss
├── ports/
│   ├── repository.py
│   ├── email_reader.py              # PORT-003 EmailReader protocol (read-only methods only)
│   └── tracker_client.py            # Sync API-009 client protocol
├── adapters/
│   ├── db/{models.py, repository.py}# SQLite WAL + outbox + EVT-007 wipe
│   ├── email/
│   │   ├── imap_adapter.py          # ImapReadOnlyAdapter (imaplib.IMAP4_SSL, readonly=True)
│   │   ├── gmail_oauth_adapter.py   # GmailOAuthAdapter (httpx, gmail.readonly)
│   │   └── fake_inbox.py            # FakeReadOnlyInbox
│   └── http_tracker_client.py
├── api/{routes.py, main.py}         # API-011, API-012, /internal/events, /healthz, /readyz, /metrics
├── migrations/{env.py, versions/0001_initial_email_sync.py}
└── tests/
    ├── unit/test_email_classifier.py
    ├── integration/test_email_sync_db.py
    ├── contract/test_email_sync_contract.py
    └── fixtures/eml/                # Real-format .eml fixtures (Zepto ambiguous, Acme interview, promo)

contracts/fakes/email_sync_fake.py
contracts/ports/tests/test_email_reader_contract.py
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/email-sync/`, `contracts/fakes/email_sync_fake.py`, `contracts/ports/tests/test_email_reader_contract.py`.
- **Forbidden paths (`forbidden_paths`):** All other `services/*`, `apps/`, `documents/PRD-*`.
- **Layering rule:** Enforced by `import-linter`; zero cross-service imports.
- **Size budget:** ≤ 22 files, ≤ 2,200 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`UC-012` (`API-011` connection):** Tests read-only login via `PORT-003.test_connection()`, stores non-secret metadata (`adapter_type`, `email_address`, `imap_host`) in `DB-005`, transitions `SM-006 → Connected`. Disconnect wipes `DB-005` connection row cleanly.
- **`UC-013` (`API-011` `POST /v1/email/check`):** Fetches active tracked applications via `API-009`, scans messages in 30-day window (`EMAIL_LOOKBACK_DAYS=30`), deduplicates by `provider_message_id` (`UNIQUE`), truncates snippet to `≤400 chars` (`NFR-003`), classifies:
  - Unrelated/promotional → `Ignored`
  - `confidence >= 0.85` AND `candidate_count == 1` → `AutoMatched` + emits `EVT-003`
  - Ambiguous (`candidate_count >= 2` or `confidence < 0.85` for a tracked company) → `NeedsReview` + emits `EVT-004` (`COM-003`)
  - Auth error (`401`/IMAP auth failure) → transitions `SM-006 → Expired`, emits `EVT-006` (`COM-004`), returns `401 EMAIL_AUTH_EXPIRED`, leaves tracker 100% untouched (`FR-008.AC3`).
- **`UC-014` (`API-012` resolve/dismiss):** `action=assign` requires `tracked_application_id`, transitions `SM-005 → ManuallyAssigned`, emits `EVT-003` with `manual=true`; `action=dismiss` transitions `SM-005 → Dismissed`.

## 5.2 Data Models, Storage & Migrations
- `DB-005` (`data/email-sync/service.db`, SQLite WAL): `email_connections`, `email_scan_events` (`UNIQUE(provider_message_id)`, index `(match_status, received_at)`), `outbox_events`, `processed_events`.

## 5.3 Contracts, APIs, Events & Ports
- Exposes `API-011`, `API-012`; publishes `EVT-003`, `EVT-004`, `EVT-006`; consumes `API-009`, `EVT-007`; implements `PORT-003` (`INT-005`).

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-006` & `EC-003` | Zepto 2-role ambiguity | User applied to 2 roles at Zepto; email "Update on your Zepto application" arrives without naming role → emits `EVT-004` (`NeedsReview`), emits ZERO `EVT-003` until user assigns via `API-012`. |
| `FR-008.AC1` | Acme India clear interview invite | Clear email naming "Acme India — Senior Engineer" interview → `AutoMatched`, emits `EVT-003` with `new_status=Interview`. |
| `FR-008.AC3` | Expired auth | IMAP auth error marks `Expired` + emits `EVT-006`; zero tracker mutations. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-002` (credentials in `.env` only, zero email bodies in logs), `SEC-004` (`readonly=True` & `gmail.readonly` verified by port contract test).
- **Config:** `EMAIL_SYNC_PORT=8005`, `EMAIL_SYNC_DB_PATH`, `EMAIL_ADAPTER=imap`, `IMAP_FOLDER=INBOX`, `EMAIL_LOOKBACK_DAYS=30`, `EMAIL_CONFIDENCE_THRESHOLD=0.85`.
- **Observability:** `structlog` + `X-Correlation-ID`, `/metrics` (`MET-004` auto-match vs ambiguous counters), `/healthz`, `/readyz`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Scaffold `services/email-sync/` and write `SPEC.md`, `pyproject.toml`, and `.eml` test fixtures.
- [x] **T-02:** Implement `domain/` (`entities.py`, `classifier.py`, `SM-005`/`SM-006`) and `application/use_cases.py` (`UC-012`–`UC-014`).
- [x] **T-03:** Implement `adapters/db/` (`DB-005` + Alembic), `adapters/email/` (`ImapReadOnlyAdapter`, `GmailOAuthAdapter`, `FakeReadOnlyInbox`), and `api/` routes + `main.py`.
- [x] **T-04:** Write unit, integration, contract, and `PORT-003` contract tests (`test_FR008_*`, `test_BR006_*`, `test_EC003_*`, `test_SEC004_*`) and update `contracts/fakes/email_sync_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_FR008_AC1_clear_acme_interview_auto_updates` | Unit / Int | `FR-008.AC1`, `SM-005` | `AutoMatched`, emits `EVT-003` (`Interview`) |
| `test_BR006_EC003_zepto_two_roles_flags_ambiguous_never_overwrites` | Unit / Int | `BR-006`, `EC-003`, `FR-008.AC2` | 0% false auto-update; emits `EVT-004`; manual resolve emits `EVT-003` |
| `test_FR008_AC3_expired_auth_leaves_tracker_untouched` | Unit / Int | `FR-008.AC3`, `SM-006` | Connection → `Expired`, emits `EVT-006`, 0 tracker changes |
| `contracts/ports/tests/test_email_reader_contract.py` | Port Contract | `PORT-003`, `SEC-004`, `NFR-007` | Asserts `readonly=True` / `gmail.readonly` and zero write methods |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/email-sync/ contracts/fakes/email_sync_fake.py contracts/ports/tests/test_email_reader_contract.py
uv run ruff check services/email-sync/ contracts/fakes/email_sync_fake.py contracts/ports/tests/test_email_reader_contract.py
uv run pyright services/email-sync/ contracts/fakes/email_sync_fake.py contracts/ports/tests/test_email_reader_contract.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration, contract & port tests (>=85% coverage)
uv run pytest services/email-sync/tests/ contracts/ports/tests/test_email_reader_contract.py --cov=services.email_sync.domain --cov=services.email_sync.application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-005`)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-012`–`UC-014`, `FR-008.AC1`–`AC3`, `BR-006` (Zepto example), `EC-003`, `SEC-004` verified by passing tests
- [x] `API-011`–`API-012`, `EVT-003`/`004`/`006`, and `PORT-003` contract tests green (0% false auto-update)
- [x] Starts on `127.0.0.1:8005` with own `DB-005` + Alembic migrations; 200-message scan `<30s`
- [x] `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%; zero email bodies/secrets in logs; `SPEC.md` & `email_sync_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-10` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T19:47:39+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` 12/12 PASS in Round 2 after resolving `[DEV-01]` and `[TEST-01]`)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted in working tree for user review)
- **Commands Executed & Results:**
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/10-email-sync.md" --mode pre-completion` → `exit 0` (`48` files within `owns_paths`, `0 error(s), 0 warning(s)`, `VERDICT: PASS`)
  - `uv run ruff format --check services/email-sync/ contracts/fakes/email_sync_fake.py contracts/ports/tests/test_email_reader_contract.py` → `exit 0` (`37 files already formatted`)
  - `uv run ruff check services/email-sync/ contracts/fakes/email_sync_fake.py contracts/ports/tests/test_email_reader_contract.py` → `exit 0` (`All checks passed!`)
  - `uv run pyright services/email-sync/ contracts/fakes/email_sync_fake.py contracts/ports/tests/test_email_reader_contract.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run lint-imports` → `exit 0` (`Analyzed 238 files, 1000 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run pytest services/email-sync/tests/ contracts/ports/tests/test_email_reader_contract.py --cov=services.email_sync.domain --cov=services.email_sync.application --cov-report=term-missing --cov-fail-under=85 -v` → `exit 0` (`25 passed, 1 warning in 1.83s`; coverage `92.99%`: `domain/entities.py 97%`, `domain/state_machines.py 97%`, `domain/classifier.py 92%`, `application/config.py 100%`, `application/use_cases.py 91%`)
  - Full workspace `ruff format --check` / `ruff check` / `pyright` (`tools/ services/ shared/ contracts/`) → `exit 0` (`226 files already formatted`, `All checks passed!`, `0 errors, 0 warnings, 0 informations`)
  - Full workspace `uv run pytest -q` (with temporary `*_DB_PATH` & `*_BLOB_DIR` overrides) → `exit 0` (`238 passed, 7 warnings in 7.62s`)
  - `uv run pytest evals/test_evals_suite.py -q` → `exit 0` (`3 passed, 1 warning in 0.19s`)
  - `uv run pip-audit` → `exit 0` (`No known vulnerabilities found`)
  - `uv run python tools/check_licences.py` → `exit 0` (`All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
  - Live `uvicorn services.email_sync.main:app --host 127.0.0.1 --port 18005` smoke check → `exit 0` (`/healthz 200`, `/readyz 200`, `/metrics 200`, `/openapi.json 200`)
- **Files Created / Modified:**
  - Root & contract updates (user-approved `owns_paths`): `pyproject.toml`, `uv.lock`, `.env.example`, `contracts/fakes/email_sync_fake.py`, `contracts/ports/tests/test_email_reader_contract.py`
  - `services/email-sync/`: `SPEC.md`, `pyproject.toml`, `py.typed`, `__init__.py`, `main.py`, `domain/{__init__.py,entities.py,state_machines.py,classifier.py}`, `ports/{__init__.py,email_reader.py,repository.py,tracker_client.py}`, `application/{__init__.py,config.py,use_cases.py}`, `adapters/{__init__.py,http_tracker_client.py}`, `adapters/db/{__init__.py,models.py,repository.py}`, `adapters/email/{__init__.py,imap_adapter.py,gmail_oauth_adapter.py,fake_inbox.py}`, `api/{__init__.py,routes.py,main.py}`, `migrations/{alembic.ini,env.py,script.py.mako,versions/0001_initial_email_sync.py}`
  - `services/email-sync/tests/`: `__init__.py`, `fixtures/eml/{acme_interview.eml,zepto_ambiguous.eml,promo_newsletter.eml,mime_encoded_offer.eml}`, `unit/{__init__.py,test_email_classifier.py}`, `integration/{__init__.py,test_email_sync_db.py}`, `contract/{__init__.py,test_email_sync_contract.py}`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **User-Approved Execution Decisions (2026-12-07):**
  - `owns_paths` extended to cover `pyproject.toml` (`services.email_sync` in `[tool.importlinter.contracts]`), `uv.lock` (`jobgers-email-sync`), and `.env.example` (`IMAP_FOLDER=INBOX`, `EMAIL_LOOKBACK_DAYS=30`, `EMAIL_CONFIDENCE_THRESHOLD=0.85`).
  - Option A approved for hyphenated `services/email-sync/` packaging: added `services/email-sync/py.typed` in `[tool.hatch.build.targets.wheel.force-include]` and updated §7.2 coverage flag to `--cov=services.email_sync.domain --cov=services.email_sync.application`.
- **Notes for Downstream Phases:** Unlocks `PH-14` (`14-tracker-ui.md`) once `PH-11` is also `completed`.
