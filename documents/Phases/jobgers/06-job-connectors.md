---
doc_type: phase_prd
phase_id: PH-06
phase_number: 6
phase_slug: "06-job-connectors"
title: "PORT-002 Job Source Adapters (Apify, ATS APIs & Career Pages)"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 4
depends_on: ["PH-05"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 14
estimated_loc: 1400
owns_paths:
  - "services/discovery/adapters/sources/"
  - "services/discovery/tests/fixtures/sources/"
  - "contracts/ports/tests/test_job_source_contract.py"
  - "services/discovery/pyproject.toml"
  - "uv.lock"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/discovery/domain/"
  - "services/discovery/application/"
  - "services/pack/"
  - "services/profile/"
  - "services/tracker/"
  - "apps/"
prd_ids_covered: ["FR-002", "FR-003", "BR-003", "NFR-007", "EC-001", "EC-002", "EC-004", "RISK-001"]
tech_ids_covered: ["SVC-002", "PORT-002", "INT-002", "INT-003", "INT-004", "DEC-013", "DEC-018", "SEC-003", "SEC-006"]
completed_at: "2026-12-06T18:00:00Z"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement all real `PORT-002 JobSource` adapters (`INT-002` Apify LinkedIn & Naukri, `INT-003` Greenhouse/Lever/Ashby public JSON APIs, and `INT-004` polite `robots.txt`-respecting Career Page HTML/JSON-LD parser) with recorded HTTP/JSON/HTML fixtures and the shared `PORT-002` port contract test suite—zero live internet calls in `make check`. Runs in parallel with `PH-07` (`07-pack-core.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `05-discovery-core.md` (`PH-05`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-05` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§12.1 `PORT-002`, §12.3, §12.4 `INT-002`..`INT-004`, `ADR-007`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never modify `services/discovery/domain/` or `services/pack/` (parallel Wave 4 peer).
4. **Zero live internet calls in tests:** Every adapter and port contract test MUST run deterministically against recorded JSON/HTML fixtures (`tests/fixtures/sources/`).
5. **Politeness & ToS compliance (`NFR-007`):** Enforce `robots.txt` check on `CareerPageHtmlAdapter`, `1 req / 1s` on ATS APIs, `1 req / 2s` on generic career pages, `User-Agent: Jobgers-Personal/0.1`, max 30 results/run on Apify, and configurable `APIFY_LINKEDIN_ACTOR_ID` / `APIFY_NAUKRI_ACTOR_ID` from `.env`.
6. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Complete `SVC-002`'s external connector layer behind `PORT-002` with full port contract test parity across all 6 real adapters and `RecordedFixtureJobSource`.

## 1.2 In-Scope Deliverables
- `ApifyLinkedInAdapter` & `ApifyNaukriAdapter` (`apify-client 2.5.0`, configurable actor IDs, 30-result cap, `30s` poll / `180s` max wait, credit alert hook).
- `GreenhouseApiAdapter`, `LeverApiAdapter`, `AshbyApiAdapter` (`httpx 0.29.0`, official public JSON endpoints, max 2 concurrent, `1 req/s`).
- `CareerPageHtmlAdapter` (`httpx 0.29.0` + `beautifulsoup4 4.15.0`, `robots.txt` check, Schema.org `JobPosting` JSON-LD + fallback HTML extraction, skips login/CAPTCHA walls cleanly).
- Adapter factory/registry module imported by `services/discovery/api/main.py`.
- Recorded fixtures + `contracts/ports/tests/test_job_source_contract.py` proving all 6 adapters + fake pass identically.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Core dedup/DB/API logic (already built in `PH-05`).
- Pack service or UI — handled in `PH-07` and `PH-12`.

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-05` ([05-discovery-core.md](./05-discovery-core.md)) | `completed` | `services/discovery/ports/job_source.py` (`PORT-002` protocol & `RecordedFixtureJobSource`) | `grep -E "^status: completed" documents/Phases/jobgers/05-discovery-core.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/05-discovery-core.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §6 (`httpx`, `beautifulsoup4`, `apify-client`), §12.1 `PORT-002`, §12.3, §12.4 (`INT-002`..`INT-004`), `ADR-007`, `RISK-T01` | Exact adapter list, timeouts, rate limits, ToS/robots.txt rules |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-002`, `FR-003`, `NFR-007`, `EC-001`, `EC-002`, `EC-004` | Partial failure & politeness expectations |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/discovery/adapters/sources/
├── __init__.py                      # Adapter factory mapping source_type -> PORT-002 adapter
├── apify_adapter.py                 # ApifyLinkedInAdapter & ApifyNaukriAdapter (INT-002)
├── ats_adapters.py                  # GreenhouseApiAdapter, LeverApiAdapter, AshbyApiAdapter (INT-003)
└── career_page_adapter.py           # CareerPageHtmlAdapter w/ robots.txt + JSON-LD (INT-004)

services/discovery/tests/fixtures/sources/
├── apify_linkedin.json
├── apify_naukri.json
├── greenhouse_board.json
├── lever_board.json
├── ashby_board.json
└── career_page_jsonld.html

contracts/ports/tests/
└── test_job_source_contract.py      # Shared PORT-002 contract suite (fake + all 6 adapters)
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/discovery/adapters/sources/`, `services/discovery/tests/fixtures/sources/`, `contracts/ports/tests/test_job_source_contract.py`.
- **Forbidden paths (`forbidden_paths`):** `services/discovery/domain/`, `services/discovery/application/`, `services/pack/`, all other `services/*`, `apps/`.
- **Layering rule:** Adapters implement `PORT-002` only; `domain/` never imports any adapter.
- **Size budget:** ≤ 14 files, ≤ 1,400 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`INT-002` (`apify_adapter.py`):** Uses `apify-client 2.5.0`; reads `APIFY_API_TOKEN`, `APIFY_LINKEDIN_ACTOR_ID`, `APIFY_NAUKRI_ACTOR_ID` via `PORT-007 SecretStore`/config; caps at 30 items/run; handles timeout/quota error cleanly into typed `SourceAdapterError`.
- **`INT-003` (`ats_adapters.py`):** Calls official public endpoints (e.g., `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`), enforces semaphore max 2 concurrent + `1 req/s` per host, normalizes India location & INR salary when present.
- **`INT-004` (`career_page_adapter.py`):** Checks `robots.txt` via stdlib `urllib.robotparser`; skips disallowed/login-walled pages cleanly (`NFR-007`); extracts `application/ld+json` `JobPosting` objects with `beautifulsoup4 4.15.0` fallback; enforces `1 req / 2s` and `30s` timeout.

## 5.2 Data Models, Storage & Migrations
N/A — adapters return pure `RawJob` DTOs defined by `PORT-002`.

## 5.3 Contracts, APIs, Events & Ports
- Implements `PORT-002` (`validate(config) -> bool`, `search(prefs) -> list[RawJob]`, `read_description(url) -> str`) for `INT-002`, `INT-003`, `INT-004`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `NFR-007` | Robots.txt & zero login bypass | `CareerPageHtmlAdapter` returns empty/typed disallowed notice when `robots.txt` disallows path; never sends credentials. |
| `RISK-T01` | Swappable Apify Actor IDs | Actor IDs read strictly from config/env, never hard-coded. |
| `EC-001` | Network timeout / 429 | 3x exponential backoff + jitter; raises typed `SourceAdapterError` so `SVC-002` preserves working sources. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-003` (TLS 1.2+), `SEC-006` (zero outbound calls in tests; only configured URLs in prod).
- **Config:** `APIFY_API_TOKEN`, `APIFY_LINKEDIN_ACTOR_ID`, `APIFY_NAUKRI_ACTOR_ID`.
- **Observability:** Logs adapter name, source URL, elapsed ms, item count (never API token).

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Create recorded JSON/HTML fixtures in `services/discovery/tests/fixtures/sources/`.
- [x] **T-02:** Implement `ats_adapters.py` (`GreenhouseApiAdapter`, `LeverApiAdapter`, `AshbyApiAdapter`).
- [x] **T-03:** Implement `career_page_adapter.py` (with `robots.txt` + JSON-LD + `beautifulsoup4`) and `apify_adapter.py` (LinkedIn + Naukri) plus `__init__.py` factory.
- [x] **T-04:** Implement `contracts/ports/tests/test_job_source_contract.py` verifying all 6 adapters + `RecordedFixtureJobSource` against fixtures.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `contracts/ports/tests/test_job_source_contract.py` | Port Contract | `PORT-002`, `INT-002`..`INT-004`, `NFR-007` | All 6 adapters + fake pass identical suite with 0 live network calls |
| `test_NFR007_career_page_respects_robots_txt` | Unit | `NFR-007`, `INT-004` | Disallowed URL skipped cleanly without fetching |
| `test_RISK001_apify_timeout_raises_typed_error` | Unit | `RISK-001`, `EC-001`, `INT-002` | Typed error raised; token never logged |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/discovery/adapters/sources/ contracts/ports/tests/test_job_source_contract.py
uv run ruff check services/discovery/adapters/sources/ contracts/ports/tests/test_job_source_contract.py
uv run pyright services/discovery/adapters/sources/ contracts/ports/tests/test_job_source_contract.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Port contract & discovery tests (zero live network)
uv run pytest contracts/ports/tests/test_job_source_contract.py services/discovery/tests/
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-002` Port Parity)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] All 6 `PORT-002` adapters (`INT-002`..`INT-004`) and `RecordedFixtureJobSource` pass `test_job_source_contract.py` identically
- [x] Zero live internet calls during `pytest`; `robots.txt` and rate-limit politeness verified
- [x] `ruff`, `pyright` strict, and `import-linter` pass; zero edits in `forbidden_paths`

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-06` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-06T18:00:00Z`
- **Completed By:** `phase-exec-team` (`exec-phase-developer`, `exec-phase-tester`, `exec-phase-qc`; QC Round 2 `PASS` 12/12)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree for user review)
- **Commands Executed & Results:**
  - `uv run ruff format --check services/discovery/adapters/sources/ contracts/ports/tests/test_job_source_contract.py` → `exit 0` (`6 files already formatted`)
  - `uv run ruff check services/discovery/adapters/sources/ contracts/ports/tests/test_job_source_contract.py` → `exit 0` (`All checks passed!`)
  - `uv run pyright services/discovery/adapters/sources/ contracts/ports/tests/test_job_source_contract.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run lint-imports` → `exit 0` (`Analyzed 141 files, 473 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run pytest --cov=services/discovery/adapters/sources --cov-report=term-missing contracts/ports/tests/test_job_source_contract.py services/discovery/tests/` → `exit 0` (`49 passed` — 35 in `test_job_source_contract.py` + 14 in `services/discovery/tests/`; `82%` coverage on `services/discovery/adapters/sources/`)
  - `uv run pytest --cov=services/discovery/domain --cov=services/discovery/application --cov-report=term-missing services/discovery/tests/` → `exit 0` (`14 passed`; `93%` coverage on `domain/` + `application/`)
  - `make check` → `exit 0` (`ruff format --check` 117 files, `ruff check`, `pyright` 0 errors, `lint-imports` 3 kept/0 broken, `pytest` `141 passed`, `pip-audit` 0 vulnerabilities, `tools/check_licences.py` SPDX allow-list passed)
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/06-job-connectors.md" --mode pre-completion` → `exit 0` (`0 error(s), 0 warning(s)`)
- **Files Created / Modified:**
  - `services/discovery/pyproject.toml` (pinned `apify-client==2.5.0`, `beautifulsoup4==4.15.0`)
  - `uv.lock`
  - `services/discovery/adapters/sources/__init__.py`
  - `services/discovery/adapters/sources/_common.py`
  - `services/discovery/adapters/sources/apify_adapter.py`
  - `services/discovery/adapters/sources/ats_adapters.py`
  - `services/discovery/adapters/sources/career_page_adapter.py`
  - `services/discovery/tests/fixtures/sources/apify_linkedin.json`
  - `services/discovery/tests/fixtures/sources/apify_naukri.json`
  - `services/discovery/tests/fixtures/sources/greenhouse_board.json`
  - `services/discovery/tests/fixtures/sources/lever_board.json`
  - `services/discovery/tests/fixtures/sources/ashby_board.json`
  - `services/discovery/tests/fixtures/sources/career_page_jsonld.html`
  - `contracts/ports/tests/test_job_source_contract.py`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** Completes `SVC-002` `PORT-002` connectors (`INT-002`..`INT-004`) end-to-end and unblocks `PH-12` (`12-feed-ui.md`) once `PH-11` is also `completed`. Per user decision during PH-06 planning, `services/discovery/api/main.py` remains untouched (`RecordedFixtureJobSource` default for local test/dev safety); import and wire `build_job_source_registry(...)` from `services/discovery/adapters/sources/__init__.py` in `main.py` when enabling live connectors.
