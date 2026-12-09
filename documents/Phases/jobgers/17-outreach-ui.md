---
doc_type: phase_prd
phase_id: PH-17
phase_number: 17
phase_slug: "17-outreach-ui"
title: "Next/Later Cold Outreach, Insights UI & JRN-005 E2E"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 10
depends_on: ["PH-15", "PH-16"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 14
estimated_loc: 1300
owns_paths:
  - "apps/web-ui/src/features/outreach/"
  - "apps/web-ui/src/features/insights/"
  - "tests/e2e/jrn005_outreach_insights.spec.ts"
  - "tests/e2e/e2e_harness.py"
  - "tests/e2e/playwright.config.ts"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "apps/web-ui/src/App.tsx"
  - "apps/web-ui/src/shared/"
  - "apps/web-ui/src/features/feed/"
  - "apps/web-ui/src/features/pack/"
  - "apps/web-ui/src/features/tracker/"
  - "services/"
prd_ids_covered: ["FR-010", "FR-011", "BR-001", "BR-007", "JRN-005", "MET-005", "NFR-004"]
tech_ids_covered: ["FLW-005", "API-010", "API-014", "EVT-005"]
completed_at: "2026-12-09T19:40:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Deliver the feature-flagged Next/Later frontend views—Cold Outreach Panel (`FR-010`, `BR-007`, `VITE_FEATURE_OUTREACH_ENABLED`) and Insights & 14-Day Silent Follow-Ups View (`FR-011`, `VITE_FEATURE_INSIGHTS_ENABLED`)—plus the `FLW-005` / `JRN-005` Playwright E2E + WCAG 2.1 AA test suite, completing 100% of Jobgers.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `15-e2e-hardening.md` (`PH-15`) AND `16-outreach-service.md` (`PH-16`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§10.2 `FLW-005`, §11 `API-010` & `API-014`) and `jobgers-PRD.md` (`JRN-005`, `FR-010`, `FR-011`, `BR-007`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never modify `App.tsx`, `src/shared/`, MVP feature folders, or `services/`.
4. **Manual-send-only UX (`BR-007`):** Outreach UI offers ONLY "Edit", "Copy Message", "Mark Outreach Sent", and "Discard"—NEVER a "Send Message" or "Send Email" button.
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Complete `JRN-005` / `FLW-005` across `apps/web-ui/src/features/outreach/`, `apps/web-ui/src/features/insights/`, and Playwright E2E, bringing Jobgers to 100% Full-scope completion.

## 1.2 In-Scope Deliverables
- `apps/web-ui/src/features/outreach/`: `OutreachPanel.tsx` ("Find Hiring Manager & Draft Message" button, up to 5 public contact links, editable message textarea, "Copy Message" with `"Copied!"` toast, "Mark Outreach Sent" checkbox/date, "Discard", and friendly `FR-010.AC2` no-contact-found template state).
- `apps/web-ui/src/features/insights/`: `InsightsPage.tsx` (status counts, response/interview/rejection percentages, 14-day silent applications follow-up list, and friendly `<5` apps empty-state message per `FR-011.AC2` that still lists any 14-day silent applications).
- Vitest component tests (`outreach.test.tsx`, `insights.test.tsx`).
- `tests/e2e/jrn005_outreach_insights.spec.ts` (Playwright E2E + axe-core WCAG 2.1 AA for `JRN-005` with flags enabled).

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Backend changes to `SVC-004` (`PH-09`) or `SVC-007` (`PH-16`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-15` ([15-e2e-hardening.md](./15-e2e-hardening.md)) | `completed` | Playwright E2E harness & hardened MVP | `grep -E "^status: completed" documents/Phases/jobgers/15-e2e-hardening.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/15-e2e-hardening.md` |
| `PH-16` ([16-outreach-service.md](./16-outreach-service.md)) | `completed` | `SVC-007` `API-014` & `outreach_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/16-outreach-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/16-outreach-service.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §10.2 `FLW-005`, §11 `API-010` (`/v1/insights`), `API-014` | Exact payload contracts & feature flags |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `JRN-005`, `FR-010` (AC1–AC2), `FR-011` (AC1–AC2), `BR-007` | Exact empty/loading/error copy & UX behavior |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
apps/web-ui/src/features/outreach/
├── index.ts                         # Public feature exports
├── api.ts                           # TanStack Query hooks for API-014
├── OutreachPanel.tsx                # Contacts list, editable draft, Copy, Mark Sent, Discard
└── outreach.test.tsx                # Vitest component tests

apps/web-ui/src/features/insights/
├── index.ts                         # Public feature exports
├── api.ts                           # TanStack Query hooks for API-010 /v1/insights
├── InsightsPage.tsx                 # Response rate summary + <5 empty state + 14-day silent list
└── insights.test.tsx                # Vitest component tests

tests/e2e/
└── jrn005_outreach_insights.spec.ts # Full FLW-005 Playwright E2E + axe-core WCAG 2.1 AA
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `apps/web-ui/src/features/outreach/`, `apps/web-ui/src/features/insights/`, `tests/e2e/jrn005_outreach_insights.spec.ts`, `tests/e2e/e2e_harness.py`, `tests/e2e/playwright.config.ts`.
- **Forbidden paths (`forbidden_paths`):** `App.tsx`, `src/shared/`, MVP feature folders, `services/`, `documents/PRD-*`.
- **Size budget:** ≤ 14 files, ≤ 1,300 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`OutreachPanel.tsx` (`FR-010`, `BR-007`):** Opens from a tracked application when `VITE_FEATURE_OUTREACH_ENABLED=true`. Calls `POST /v1/outreach/discover`, displays up to 5 public contact links (`target="_blank" rel="noopener noreferrer"`), editable draft message, "Copy Message" button, "Mark Outreach Sent" action (`PATCH` with `mark_sent_manually=true`), and "Discard" (`DELETE`). When `contacts.length === 0`, clearly states no contact was confirmed while showing the editable template (`FR-010.AC2`).
- **`InsightsPage.tsx` (`FR-011`):** Calls `GET /v1/insights` (`API-010`). When `min_threshold_met === false` (`<5` apps), displays `"Track at least 5 applications to see response trends here."` while still rendering any 14-day silent applications (`FR-011.AC2`).

## 5.2 Data Models, Storage & Migrations
N/A — TanStack Query cache validated with `zod`.

## 5.3 Contracts, APIs, Events & Ports
- Consumes `API-010` (`/v1/insights`) and `API-014`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-007` | Zero auto-sending | UI renders only Copy / Mark Outreach Sent / Discard; never invokes external send APIs. |
| `FR-010.AC2` | No hiring manager found | Displays clear notice + editable template message cleanly. |
| `FR-011.AC2` | `<5` tracked apps | Shows friendly threshold notice while still listing 14-day silent applications. |

## 5.5 Security, Config & Observability Controls
- Feature-flagged via `VITE_FEATURE_OUTREACH_ENABLED` & `VITE_FEATURE_INSIGHTS_ENABLED`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Implement `apps/web-ui/src/features/outreach/` (`api.ts`, `OutreachPanel.tsx`, `index.ts`, `outreach.test.tsx`).
- [x] **T-02:** Implement `apps/web-ui/src/features/insights/` (`api.ts`, `InsightsPage.tsx`, `index.ts`, `insights.test.tsx`).
- [x] **T-03:** Implement `tests/e2e/jrn005_outreach_insights.spec.ts` (Playwright + axe-core WCAG 2.1 AA).
- [x] **T-04:** Run all §7.2 verification commands (`make check`, `make e2e`) and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `apps/web-ui/src/features/outreach/outreach.test.tsx` | Component | `FR-010.AC1`–`AC2`, `BR-007` | Contacts, zero-contact template, Copy, Mark Sent, Discard pass |
| `apps/web-ui/src/features/insights/insights.test.tsx` | Component | `FR-011.AC1`–`AC2` | `>=5` summary rates and `<5` empty state + 14-day silent list pass |
| `tests/e2e/jrn005_outreach_insights.spec.ts` | E2E + WCAG | `JRN-005`, `FLW-005`, `NFR-004` | Full `JRN-005` passes at `1280×720` with 0 critical WCAG violations |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
pnpm --dir apps/web-ui exec tsc --noEmit
pnpm --dir apps/web-ui run lint
pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/outreach src/features/insights
pnpm --dir apps/web-ui test -- --run src/features/outreach/outreach.test.tsx src/features/insights/insights.test.tsx
make check
make e2e
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-04` in §6 are completed and checked `[x]`
- [x] All §7.2 commands exit `0`; zero edits outside `owns_paths`
- [x] Full Jobgers product (`PH-01`..`PH-17`) passes `make check` and `make e2e` with 0 errors

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-17` row → `completed`, `counts.completed_phases: 17`, and `00-phase-index.md` `status: completed`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-09T19:40:00+05:30`
- **Completed By:** `phase-exec-team`
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree ready for user review)
- **Commands Executed & Results:**
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/17-outreach-ui.md" --mode pre-completion` → exit `0` (`VERDICT: PASS`, 11 changed files within `owns_paths`, 0 errors, 0 warnings)
  - `pnpm --dir apps/web-ui exec tsc --noEmit` → exit `0` (0 TypeScript errors)
  - `pnpm --dir apps/web-ui run lint` → exit `0` (0 ESLint errors/warnings)
  - `pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/outreach src/features/insights` → exit `0` (0 dependency violations across 21 modules, 43 dependencies)
  - `pnpm --dir apps/web-ui test -- --run src/features/outreach/outreach.test.tsx src/features/insights/insights.test.tsx` → exit `0` (9 test files / 37 tests passed, 0 failed, 0 skipped; includes `outreach.test.tsx`: 3 passed, `insights.test.tsx`: 2 passed)
  - `make check` → exit `0` (`ruff format --check` 268 files formatted, `ruff check` passed, `pyright` 0 errors, `lint-imports` 3 kept / 0 broken, `eslint` 0 errors, `tsc --noEmit` 0 errors, `pytest` 280 passed / 0 skipped, `vitest` 9 files / 37 passed, `pip-audit` 0 vulnerabilities, `check_licences.py` SPDX allow-listed, `pnpm audit --audit-level=high` 0 high/critical)
  - `make e2e` → exit `0` (7 Playwright E2E specs passed in 14.7s at `1280×720` with 0 critical WCAG 2.1 AA violations, including `test_JRN005_FLW005_outreach_and_insights_end_to_end_with_wcag_pass` in 3.9s)
- **Files Created / Modified:**
  - `apps/web-ui/src/features/outreach/api.ts` (created)
  - `apps/web-ui/src/features/outreach/OutreachPanel.tsx` (created)
  - `apps/web-ui/src/features/outreach/index.ts` (created)
  - `apps/web-ui/src/features/outreach/outreach.test.tsx` (created)
  - `apps/web-ui/src/features/insights/api.ts` (created)
  - `apps/web-ui/src/features/insights/InsightsPage.tsx` (created)
  - `apps/web-ui/src/features/insights/index.ts` (created)
  - `apps/web-ui/src/features/insights/insights.test.tsx` (created)
  - `tests/e2e/jrn005_outreach_insights.spec.ts` (created)
  - `tests/e2e/e2e_harness.py` (modified)
  - `tests/e2e/playwright.config.ts` (modified)

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** Final phase of Jobgers — all 17 phases complete! User approved adding `tests/e2e/e2e_harness.py` and `tests/e2e/playwright.config.ts` to `owns_paths` (Option 1) so `make e2e` launches `SVC-007` (`127.0.0.1:8007`) and enables `VITE_FEATURE_OUTREACH_ENABLED=true` & `VITE_FEATURE_INSIGHTS_ENABLED=true`.
