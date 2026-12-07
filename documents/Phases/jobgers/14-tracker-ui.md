---
doc_type: phase_prd
phase_id: PH-14
phase_number: 14
phase_slug: "14-tracker-ui"
title: "Application Tracker & Ambiguous Email Review UI (JRN-004)"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 7
depends_on: ["PH-10", "PH-11"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 14
estimated_loc: 1350
owns_paths:
  - "apps/web-ui/src/features/tracker/"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "apps/web-ui/src/App.tsx"
  - "apps/web-ui/src/shared/"
  - "apps/web-ui/src/features/feed/"
  - "apps/web-ui/src/features/pack/"
  - "apps/web-ui/src/features/setup/"
  - "apps/web-ui/src/features/outreach/"
  - "services/"
prd_ids_covered: ["FR-007", "FR-008", "FR-009", "BR-004", "BR-006", "JRN-004", "NFR-002", "NFR-004", "EC-003"]
tech_ids_covered: ["FLW-004", "API-009", "API-010", "API-011", "API-012"]
completed_at: "2026-12-07T21:15:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement the Application Tracker table, manual external-application entry, Application Detail timeline drawer (with manual status override, notes, linked tailored pack, and confirmed delete), "Check Emails" trigger + Reconnect banner (`FR-008.AC3`), Ambiguous Email Review Drawer (`BR-006`, `EC-003`), and `.xlsx`/`.csv` spreadsheet export (`FR-007.AC3`) inside `apps/web-ui/src/features/tracker/`. Runs in parallel with `PH-12` and `PH-13`.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `10-email-sync.md` (`PH-10`) AND `11-web-shell.md` (`PH-11`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Strict parallel isolation (Wave 7):** Create/modify files **ONLY** inside `apps/web-ui/src/features/tracker/`. **NEVER** edit `App.tsx`, `src/shared/`, `features/feed/`, or `features/pack/` (parallel peers).
3. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§10.2 `FLW-004`, §11 `API-009`–`API-012`) and `jobgers-PRD.md` (`JRN-004`, `FR-007`, `FR-008`, `BR-004`, `BR-006`).
4. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver the complete `JRN-004` Application Tracker & Ambiguous Email Review UI wired to `API-009`, `API-010`, `API-011`, and `API-012` with offline viewing/editing (`NFR-002`), multi-role same-company clarity (`BR-004`), and Vitest component tests.

## 1.2 In-Scope Deliverables
- `TrackerPage.tsx`: Searchable/filterable table displaying distinct rows for multiple roles at the same company (`FR-007.AC2`), "Check Emails" button (disabled offline), "Needs Your Review" badge count, "+ Log External Application" modal (`BR-004` exception), and "Export Spreadsheet" (`.xlsx`/`.csv`, `FR-007.AC3`).
- `ApplicationDetailDrawer.tsx`: Full timeline (email snippets, manual overrides, linked tailored pack download), status override dropdown (`manual_override=true`), notes editor preserving unsaved text on error (`FR-007`), and confirmed delete modal (`FR-009.AC2`).
- `AmbiguousEmailDrawer.tsx`: Lists flagged `NeedsReview` emails (`API-012`) with sender, subject, snippet, candidate role selector dropdown, "Link to Application" and "Dismiss" actions (`BR-006`, `EC-003`).
- `EmailReconnectBanner.tsx`: Shown when `EmailConnection.status === Expired` (`FR-008.AC3`) without blocking manual tracker usage.
- `index.ts` exporting route components consumed by `PH-11`'s lazy route slot.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Cold Outreach Panel (`PH-17`), Insights & Follow-Ups View (`PH-17`), Playwright E2E (`PH-15`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-10` ([10-email-sync.md](./10-email-sync.md)) | `completed` | `SVC-005` `API-011`–`API-012` + `SVC-004` `API-009`–`API-010` | `grep -E "^status: completed" documents/Phases/jobgers/10-email-sync.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/10-email-sync.md` |
| `PH-11` ([11-web-shell.md](./11-web-shell.md)) | `completed` | `apps/web-ui` shell, `apiClient.ts`, lazy route slot | `grep -E "^status: completed" documents/Phases/jobgers/11-web-shell.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/11-web-shell.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §10.2 `FLW-004`, §11 `API-009`–`API-012`, §14 `NFR-002`/`004` | Exact endpoints & response shapes |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `JRN-004`, `FR-007`, `FR-008`, `BR-004`, `BR-006`, `EC-003` | Exact UX copy & ambiguous review flow |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
apps/web-ui/src/features/tracker/
├── index.ts                         # Public feature route exports
├── api.ts                           # TanStack Query hooks for API-009..API-012
├── TrackerPage.tsx                  # Searchable multi-role tracker table + Check Emails + Export
├── ApplicationDetailDrawer.tsx      # Timeline, manual override, notes, confirmed delete
├── AmbiguousEmailDrawer.tsx         # Needs Your Review list -> Assign / Dismiss (EC-003)
├── ManualApplicationModal.tsx       # Log external application outside Jobgers (BR-004)
├── EmailReconnectBanner.tsx         # Expired email auth prompt (FR-008.AC3)
└── tracker.test.tsx                 # Vitest component tests
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `apps/web-ui/src/features/tracker/`.
- **Forbidden paths (`forbidden_paths`):** `App.tsx`, `src/shared/`, all other `src/features/*`, `services/`.
- **Size budget:** ≤ 14 files, ≤ 1,350 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- Multi-role rows at the same company display both `Company` and `Role Title` prominently (`FR-007.AC2`).
- Clicking "Check Emails" triggers `POST /v1/email/check` (`API-011`) and invalidates tracker + ambiguous queries.
- Ambiguous drawer allows 1-click assignment (`POST /v1/email/ambiguous/{id}/resolve` with `{action: "assign", tracked_application_id}`) or `{action: "dismiss"}`.
- Delete button opens a confirmation dialog before calling `DELETE /v1/applications/{id}` (`FR-009.AC2`).

## 5.2 Data Models, Storage & Migrations
N/A — TanStack Query cache validated with `zod`.

## 5.3 Contracts, APIs, Events & Ports
- Consumes `API-009`, `API-010` (export), `API-011`, `API-012` via `src/shared/apiClient.ts`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `EC-003` | Zepto 2-role ambiguous email | Drawer shows candidate Zepto roles; assigning links email to chosen role without altering the other. |
| `FR-008.AC3` | Expired email auth | Renders Reconnect banner while keeping all tracker rows editable. |

## 5.5 Security, Config & Observability Controls
- Keyboard focus trapped cleanly inside Radix UI drawers (`NFR-004`).

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Create `api.ts` hooks & `zod` schemas for `API-009`–`API-012`.
- [x] **T-02:** Implement `TrackerPage.tsx`, `ApplicationDetailDrawer.tsx`, and `ManualApplicationModal.tsx`.
- [x] **T-03:** Implement `AmbiguousEmailDrawer.tsx`, `EmailReconnectBanner.tsx`, and `index.ts`.
- [x] **T-04:** Write Vitest tests in `tracker.test.tsx` (`test_FR007_*`, `test_FR008_*`, `test_EC003_*`).
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `apps/web-ui/src/features/tracker/tracker.test.tsx` | Component | `FR-007.AC1`–`AC3`, `FR-008.AC1`–`AC3`, `BR-004`, `BR-006`, `EC-003` | Multi-role Swiggy rows, Zepto ambiguous drawer resolve/dismiss, expired auth banner, export trigger all pass |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
pnpm --dir apps/web-ui exec tsc --noEmit
pnpm --dir apps/web-ui run lint
pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/tracker
pnpm --dir apps/web-ui test -- --run src/features/tracker/tracker.test.tsx
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] All §7.2 commands exit `0`; zero edits outside `apps/web-ui/src/features/tracker/`
- [x] Unsaved note edits preserved on save error; confirmation prompt required before delete

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-14` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T21:15:00+05:30`
- **Completed By:** `phase-exec-team`
- **Git Commit / Diff Ref:** `local-verified` (uncommitted in working tree for user review)
- **Commands Executed & Results:**
  - `pnpm --dir apps/web-ui exec tsc --noEmit` → exit `0`
  - `pnpm --dir apps/web-ui run lint` → exit `0` (`eslint .`, 0 errors, 0 warnings)
  - `pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/tracker` → exit `0` (`no dependency violations found (21 modules, 51 dependencies cruised)`)
  - `pnpm --dir apps/web-ui exec vitest run src/features/tracker/tracker.test.tsx` → exit `0` (`1` test file passed, `7/7` tests passed, `0` skipped)
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/14-tracker-ui.md" --mode pre-completion` → exit `0` (`VERDICT: PASS`, `0` errors, `0` warnings)
- **Files Created / Modified:**
  - `apps/web-ui/src/features/tracker/api.ts` (created)
  - `apps/web-ui/src/features/tracker/EmailReconnectBanner.tsx` (created)
  - `apps/web-ui/src/features/tracker/ManualApplicationModal.tsx` (created)
  - `apps/web-ui/src/features/tracker/ApplicationDetailDrawer.tsx` (created)
  - `apps/web-ui/src/features/tracker/AmbiguousEmailDrawer.tsx` (created)
  - `apps/web-ui/src/features/tracker/TrackerPage.tsx` (created)
  - `apps/web-ui/src/features/tracker/index.ts` (created)
  - `apps/web-ui/src/features/tracker/tracker.test.tsx` (created)

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** Once `PH-12`, `PH-13`, and `PH-14` are all `completed`, Wave 8 (`PH-15`) is unlocked.
