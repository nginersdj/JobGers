---
doc_type: phase_prd
phase_id: PH-15
phase_number: 15
phase_slug: "15-e2e-hardening"
title: "MVP E2E Journeys, WCAG, Security, Perf, Backup & Runbooks"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 8
depends_on: ["PH-12", "PH-13", "PH-14"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 20
estimated_loc: 1800
owns_paths:
  - "tests/e2e/"
  - "tests/perf/"
  - "tests/security/"
  - "tools/seed_dev.py"
  - "tools/backup.py"
  - "tools/debug_bundle.py"
  - "docs/runbooks/"
  - "apps/web-ui/package.json"
  - "apps/web-ui/pnpm-lock.yaml"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/outreach/"
  - "apps/web-ui/src/features/outreach/"
  - "apps/web-ui/src/features/insights/"
prd_ids_covered: ["JRN-001", "JRN-002", "JRN-003", "JRN-004", "NFR-001", "NFR-002", "NFR-003", "NFR-004", "NFR-005", "NFR-006", "NFR-007", "NFR-008", "EC-001", "EC-002", "EC-003", "EC-004", "EC-005"]
tech_ids_covered: ["FLW-001", "FLW-002", "FLW-003", "FLW-004", "SEC-001", "SEC-002", "SEC-003", "SEC-004", "SEC-005", "SEC-006", "SEC-007", "SEC-008", "DEC-019", "DEC-020", "DEC-021", "DEC-023", "EVT-007"]
completed_at: "2026-12-07T23:46:30+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Deliver full MVP cross-service verification and operational hardening (Tech PRD §17.4): Playwright E2E + `@axe-core/playwright` WCAG 2.1 AA across `JRN-001`–`JRN-004`, offline mode (`NFR-002`), `<5s` full data deletion (`NFR-003`), performance benchmarks (`NFR-001`, `NFR-006`), `SEC-001`–`SEC-008` security suite, `tools/seed_dev.py`, `tools/backup.py` (backup/restore/rollback drill), `tools/debug_bundle.py` (PII-free diagnostics `.zip`), and the 4 operational runbooks in `docs/runbooks/`.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect ALL THREE Wave 7 phases: `12-feed-ui.md` (`PH-12`), `13-pack-ui.md` (`PH-13`), AND `14-tracker-ui.md` (`PH-14`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in every file. If ANY is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§9.6–§9.7, §13 `SEC-001`–`SEC-008`, §14 `NFR-001`–`NFR-008`, §16, §17.1, §17.4, §18.2) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never modify `services/outreach/` or Next/Later UI folders (`PH-16`/`PH-17`).
4. **Zero PII in Debug Bundle (`SEC-002`, §16):** `tools/debug_bundle.py` MUST explicitly exclude `.env`, SQLite `.db` files, and `data/blobs/`.
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Verify the entire Jobgers MVP end-to-end across all 6 MVP microservices (`SVC-001`–`SVC-006`) and `apps/web-ui`, prove every NFR and security control, and ship production-ready backup/restore, debug bundle, dev seed, and operational runbooks.

## 1.2 In-Scope Deliverables
- `tools/seed_dev.py`: Populates synthetic Indian software-engineer master resume (18 bullets), 3 ATS boards, 25 sample listings, and 4 tracked apps (including 2 Swiggy/Zepto roles at same company for `EC-003`).
- `tools/backup.py`: Online SQLite `.backup()` snapshot of all DBs + `data/blobs/` + `bundle-manifest.json` into `data/backups/jobgers-backup-YYYYMMDD-HHMMSS.zip`, plus checksum-verified restore (`make backup` / `make restore` / `make update` auto-rollback drill `<2 min`).
- `tools/debug_bundle.py`: Packages PII-scrubbed logs, `/healthz` + `/readyz` snapshots, `bundle-manifest.json`, and anonymized metrics into `debug-bundle-<timestamp>.zip` (strictly excluding `.env`, DBs, blobs).
- `tests/e2e/`: Playwright `1.65.2` + `@axe-core/playwright 4.14.1` tests for `JRN-001`–`JRN-004` at `1280×720` (`NFR-008`), WCAG 2.1 AA (`NFR-004`, 0 critical violations), offline viewing (`NFR-002`), and `<5s` full data clear (`FR-009.AC2`, `NFR-003`).
- `tests/perf/`: Benchmarks proving ≥95% dedup, UI nav ≤3s (p95), 500-app tracker load ≤3s, `<500 MB` steady-state RAM, full delete `<5s`.
- `tests/security/`: Automated checks for `SEC-001`–`SEC-008` (localhost binding, missing session header rejection, PII log scan, read-only email check, `pip-audit` + `pnpm audit`).
- `docs/runbooks/`: 4 operational runbooks from Tech PRD §16 (`01-source-needs-attention.md`, `02-email-auth-expired.md`, `03-migration-rollback.md`, `04-tectonic-compile-error.md`).

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Next/Later slice `SVC-007` (`outreach-service`) — `PH-16`.
- `JRN-005` Outreach & Insights UI + E2E — `PH-17`.

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-12` ([12-feed-ui.md](./12-feed-ui.md)) | `completed` | Daily Feed & Sources UI + `SVC-002` | `grep -E "^status: completed" documents/Phases/jobgers/12-feed-ui.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/12-feed-ui.md` |
| `PH-13` ([13-pack-ui.md](./13-pack-ui.md)) | `completed` | Pack Editor UI + `SVC-003` + `/evals` | `grep -E "^status: completed" documents/Phases/jobgers/13-pack-ui.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/13-pack-ui.md` |
| `PH-14` ([14-tracker-ui.md](./14-tracker-ui.md)) | `completed` | Tracker & Ambiguous Email UI + `SVC-004`/`005` | `grep -E "^status: completed" documents/Phases/jobgers/14-tracker-ui.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/14-tracker-ui.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §9.6–§9.7, §10.2 (`FLW-001`–`FLW-004`), §13 (`SEC-001`–`SEC-008`), §14 (`NFR-001`–`NFR-008`), §16, §17.1, §17.4, §18.2 | Exact E2E, perf, security, backup/restore, debug bundle, and runbook specs |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `JRN-001`–`JRN-004`, `NFR-001`–`NFR-008`, `EC-001`–`EC-005` | Full user journey acceptance expectations |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
tools/
├── seed_dev.py                      # Synthetic 18-bullet resume, 3 ATS, 25 jobs, 4 tracked apps
├── backup.py                        # Online SQLite .backup() .zip snapshot & checksum restore
└── debug_bundle.py                  # PII-free diagnostics .zip (excludes .env, DBs, blobs)

tests/
├── e2e/
│   ├── playwright.config.ts         # 1280x720 desktop viewport (NFR-008)
│   ├── jrn001_setup.spec.ts         # FLW-001 + axe-core WCAG 2.1 AA
│   ├── jrn002_discovery.spec.ts     # FLW-002 + dedup + Undo/Archive + axe-core
│   ├── jrn003_pack_apply.spec.ts    # FLW-003 + PDF + Mark Applied + axe-core
│   ├── jrn004_tracker_email.spec.ts # FLW-004 + Zepto ambiguous drawer + export + axe-core
│   └── offline_and_delete.spec.ts   # NFR-002 offline read + NFR-003 <5s full clear
├── perf/
│   └── test_nfr_budgets.py          # NFR-001 & NFR-006 budgets (500 apps, dedup >=95%, <5s delete)
└── security/
    └── test_security_controls.py    # SEC-001..SEC-008 automated verification + debug bundle PII check

docs/runbooks/
├── 01-source-needs-attention.md
├── 02-email-auth-expired.md
├── 03-migration-rollback.md
└── 04-tectonic-compile-error.md
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `tests/e2e/`, `tests/perf/`, `tests/security/`, `tools/seed_dev.py`, `tools/backup.py`, `tools/debug_bundle.py`, `docs/runbooks/`.
- **Forbidden paths (`forbidden_paths`):** `services/outreach/`, `apps/web-ui/src/features/{outreach,insights}/`, `documents/PRD-*`.
- **Size budget:** ≤ 20 files, ≤ 1,800 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **Playwright E2E (`tests/e2e/`):** Runs against the local bundle with `AI_PROVIDER=fake` and `EMAIL_ADAPTER=fake` (zero live internet calls). Verifies `JRN-001`–`JRN-004` happy + failure paths, `1280×720` viewport, and `@axe-core/playwright` (`0` critical WCAG 2.1 AA violations).
- **Backup/Restore & Rollback Drill (`tools/backup.py`, §18.2):** Creates `.zip` with SHA-256 manifest, simulates a failed Alembic migration, verifies automatic restore recovers 100% of DBs & blobs in `<2 minutes`.
- **Debug Bundle (`tools/debug_bundle.py`, §16):** Automated test inspects every zip entry and asserts zero `.env`, zero `.db`, zero blob files, and zero unredacted secret patterns.

## 5.2 Data Models, Storage & Migrations
N/A — operates on existing per-service SQLite WAL DBs via online `.backup()` API.

## 5.3 Contracts, APIs, Events & Ports
- Exercises `FLW-001`–`FLW-004` (`API-001`..`API-013`, `EVT-001`..`EVT-007`) end-to-end.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `NFR-002` | Offline viewing | Playwright `context.setOffline(true)` proves Daily Feed and Tracker remain readable/editable while external actions show offline banner. |
| `NFR-003` | `<5s` cascading delete | Clicking "Clear All Personal Data" wipes all 6 MVP DBs + blobs and returns confirmation in `<5s`. |
| `SEC-001`–`SEC-008` | Security suite | Verifies `403` without `X-Jobgers-Session`, zero `0.0.0.0` bindings, zero PII in logs or debug bundle, 0 high/critical CVEs. |

## 5.5 Security, Config & Observability Controls
- `pip-audit 2.9.0`, `pnpm audit`, and `tools/check_licences.py` all run as part of `make check`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Implement `tools/seed_dev.py`, `tools/backup.py` (with rollback test), and `tools/debug_bundle.py`.
- [x] **T-02:** Write the 4 runbooks in `docs/runbooks/`.
- [x] **T-03:** Implement `tests/perf/test_nfr_budgets.py` and `tests/security/test_security_controls.py`.
- [x] **T-04:** Implement Playwright E2E + axe-core WCAG suite in `tests/e2e/` (`JRN-001`–`JRN-004`, offline, `<5s` delete).
- [x] **T-05:** Run all §7.2 verification commands (`make check`, `make evals`, `make e2e`) and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `tests/e2e/*.spec.ts` | E2E + WCAG | `JRN-001`–`JRN-004`, `NFR-002`–`004`, `NFR-008` | 100% pass at `1280×720`, 0 critical WCAG violations |
| `tests/perf/test_nfr_budgets.py` | Perf | `NFR-001`, `NFR-003`, `NFR-006` | Dedup ≥95%, 500-app nav ≤3s, full delete `<5s` |
| `tests/security/test_security_controls.py` | Security | `SEC-001`–`SEC-008` | 0 high/critical CVEs, 0 PII leaks, rollback drill `<2 min` |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Full local CI gate (lint, types, import-linter, dependency-cruiser, unit/int/contract, audits, licences)
make check

# 2. AI quality eval gate
make evals

# 3. Performance & security suites
uv run pytest tests/perf/ tests/security/

# 4. Playwright E2E + WCAG 2.1 AA suite
make e2e
```

## 7.3 Phase Completion Contract (Tech PRD §17.4 MVP Release Gate)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `make check`, `make evals`, `tests/perf/`, `tests/security/`, and `make e2e` all exit `0`
- [x] Backup/restore & failed-migration rollback drill verified in `<2 minutes`
- [x] Debug bundle verified PII-free (zero `.env`, DBs, blobs); all 4 runbooks written

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-15` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T23:46:30+05:30`
- **Completed By:** `phase-exec-team`
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree for user review)
- **Commands Executed & Results:**
  - `make check` → exit `0` (`ruff format --check`: 268 files formatted; `ruff check`: passed; `pyright tools/`: 0 errors; `lint-imports`: 3 kept, 0 broken; `pnpm lint` & `pnpm typecheck`: exit 0; `uv run pytest`: 280 passed in 8.02s; `pnpm test`: 7 files / 32 passed; `pip-audit`: no known vulnerabilities; `tools/check_licences.py`: allow-list satisfied; `pnpm audit --audit-level=high`: exit 0)
  - `make evals` → exit `0` (`provider: "fake"`, `total_jds: 20`, `total_emails: 25`, `br001_truthfulness_rate: 1.0`, `schema_validity_rate: 1.0`, `email_accuracy_rate: 1.0`, `false_auto_update_rate: 0.0`, `passed: true`)
  - `uv run pytest tests/perf/ tests/security/` → exit `0` (`7 passed in 1.01s`)
  - `make e2e` → exit `0` (`6 passed in 10.5s` across `JRN-001`–`JRN-004`, `NFR-002` offline mode, `NFR-003` `<5s` delete, and `@axe-core/playwright` WCAG 2.1 AA at `1280×720`)
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/15-e2e-hardening.md" --mode pre-completion` → exit `0` (`20` files within `owns_paths`, `0` errors, `0` warnings)
- **Files Created / Modified:**
  - `apps/web-ui/package.json`, `apps/web-ui/pnpm-lock.yaml`
  - `tools/seed_dev.py`, `tools/backup.py`, `tools/debug_bundle.py`
  - `docs/runbooks/01-source-needs-attention.md`, `docs/runbooks/02-email-auth-expired.md`, `docs/runbooks/03-migration-rollback.md`, `docs/runbooks/04-tectonic-compile-error.md`
  - `tests/e2e/playwright.config.ts`, `tests/e2e/e2e_harness.py`, `tests/e2e/helpers.ts`, `tests/e2e/jrn001_setup.spec.ts`, `tests/e2e/jrn002_discovery.spec.ts`, `tests/e2e/jrn003_pack_apply.spec.ts`, `tests/e2e/jrn004_tracker_email.spec.ts`, `tests/e2e/offline_and_delete.spec.ts`
  - `tests/perf/test_nfr_budgets.py`, `tests/security/test_security_controls.py`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** MVP (`PH-01`..`PH-15`) is 100% shippable! Unlocks `PH-17` (`17-outreach-ui.md`) once `PH-16` is also `completed`.
