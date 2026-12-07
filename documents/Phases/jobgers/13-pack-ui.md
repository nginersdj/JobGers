---
doc_type: phase_prd
phase_id: PH-13
phase_number: 13
phase_slug: "13-pack-ui"
title: "Application Pack Editor, PDF Export & Mark Applied UI (JRN-003)"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 7
depends_on: ["PH-08", "PH-11"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 14
estimated_loc: 1300
owns_paths:
  - "apps/web-ui/src/features/pack/"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "apps/web-ui/src/App.tsx"
  - "apps/web-ui/src/shared/"
  - "apps/web-ui/src/features/feed/"
  - "apps/web-ui/src/features/tracker/"
  - "apps/web-ui/src/features/setup/"
  - "apps/web-ui/src/features/outreach/"
  - "services/"
prd_ids_covered: ["FR-005", "FR-006", "FR-007", "BR-001", "BR-004", "JRN-003", "NFR-004", "EC-001", "EC-005"]
tech_ids_covered: ["FLW-003", "API-007", "API-008", "API-009"]
completed_at: "2026-12-07T19:13:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement the Application Pack Workspace inside `apps/web-ui/src/features/pack/`: generate pack (with manual JD paste prompt on `EC-005`), master-bullet truthfulness mapping indicator (`BR-001`), side-by-side live editor with dirty-state protection, custom-guidance regeneration (≤300 chars) + version revert (`FR-006.AC1`), PDF download + `.tex`/plain-text fallback (`FR-006.AC2`–`AC3`), one-click skills/cover-letter copy, and explicit "Mark as Applied" / "Withdraw / Skip" handoff (`BR-004`, `JRN-003`). Runs in parallel with `PH-12` and `PH-14`.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `08-pack-pdf.md` (`PH-08`) AND `11-web-shell.md` (`PH-11`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Strict parallel isolation (Wave 7):** Create/modify files **ONLY** inside `apps/web-ui/src/features/pack/`. **NEVER** edit `App.tsx`, `src/shared/`, `features/feed/`, or `features/tracker/` (parallel peers).
3. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§10.2 `FLW-003`, §11 `API-007`–`API-009`) and `jobgers-PRD.md` (`JRN-003`, `FR-005`, `FR-006`, `BR-001`, `BR-004`).
4. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver the complete `JRN-003` Application Pack Workspace UI wired to `API-007`, `API-008`, and `API-009` with live edit safety, version revert, PDF + `.tex` fallback export, and explicit Applied confirmation.

## 1.2 In-Scope Deliverables
- `PackWorkspacePage.tsx`: Side-by-side/tabbed Resume, Cover Letter, and Recommended Skills views, `BR-001` selected master-bullet badge panel, and manual JD paste modal when `422 JD_UNREADABLE` occurs (`EC-005`, `FR-005.AC2`).
- `RegenerateBar.tsx`: Input capped at 300 chars, "Regenerate" button, "Revert to v(N-1)" button (`FR-006.AC1`), loading & error states preserving edits.
- `ExportToolbar.tsx`: "Download Resume PDF", "Download Cover Letter PDF", `.tex`/plain-text fallback banner on `500 PDF_RENDER_FAILED` (`FR-006.AC3`), one-click "Copy Skills" & "Copy Cover Letter" with `"Copied!"` confirmation.
- `ApplyConfirmModal.tsx`: Opens external job link, offers explicit "Mark as Applied" (optional custom date → `API-009`) or "Withdraw / Skip" (does NOT enter tracker, `BR-004`).
- `index.ts` exporting route components consumed by `PH-11`'s lazy route slot.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Feed UI (`PH-12`), Tracker table UI (`PH-14`), Playwright E2E (`PH-15`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-08` ([08-pack-pdf.md](./08-pack-pdf.md)) | `completed` | `SVC-003` `API-007`–`API-008` + Tectonic PDF renderer | `grep -E "^status: completed" documents/Phases/jobgers/08-pack-pdf.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/08-pack-pdf.md` |
| `PH-11` ([11-web-shell.md](./11-web-shell.md)) | `completed` | `apps/web-ui` shell, `apiClient.ts`, lazy route slot | `grep -E "^status: completed" documents/Phases/jobgers/11-web-shell.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/11-web-shell.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §10.2 `FLW-003`, §11 `API-007`–`API-009`, §7.4 (dirty-state editor buffers) | Exact endpoints, error codes, and UI state rules |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `JRN-003`, `FR-005`, `FR-006`, `BR-001`, `BR-004`, `EC-005` | Exact UX copy & acceptance criteria |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
apps/web-ui/src/features/pack/
├── index.ts                         # Public feature route exports
├── api.ts                           # TanStack Query hooks for API-007, API-008, API-009
├── PackWorkspacePage.tsx            # Main pack workspace + dirty-state editor protection
├── ManualJdModal.tsx                # EC-005 manual JD paste prompt
├── RegenerateBar.tsx                # <=300 char guidance + Revert version button
├── ExportToolbar.tsx                # PDF download, .tex fallback banner, Copy buttons
├── ApplyConfirmModal.tsx            # Explicit Mark as Applied vs Withdraw/Skip (BR-004)
└── pack.test.tsx                    # Vitest component tests
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `apps/web-ui/src/features/pack/`.
- **Forbidden paths (`forbidden_paths`):** `App.tsx`, `src/shared/`, all other `src/features/*`, `services/`.
- **Size budget:** ≤ 14 files, ≤ 1,300 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- Export buttons stay disabled until a pack exists (`FR-006` empty state).
- Direct edits save cleanly on `PATCH /v1/packs/{id}` (`API-008`); network/render error NEVER wipes unsaved editor text.
- `422 JD_UNREADABLE` opens `ManualJdModal` allowing the user to paste JD text and re-run `API-007` (`FR-005.AC2`).
- `500 PDF_RENDER_FAILED` renders an inline error banner with working "Download `.tex` Source" and "Copy Plain Text" buttons (`FR-006.AC3`).

## 5.2 Data Models, Storage & Migrations
N/A — TanStack Query + local React editor buffers.

## 5.3 Contracts, APIs, Events & Ports
- Consumes `API-007`, `API-008`, `API-009` via `src/shared/apiClient.ts`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `FR-005.AC2` | Unreadable JD (`EC-005`) | Displays manual JD paste modal instead of generating a generic pack. |
| `FR-006.AC3` | PDF compile error | Preserves edits and offers `.tex` + plain-text fallback download/copy. |
| `BR-004` | Explicit Applied confirmation | Clicking "Withdraw / Skip" never calls `POST /v1/applications`. |

## 5.5 Security, Config & Observability Controls
- Renders resume/cover letter text safely (no `dangerouslySetInnerHTML`).

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Create `api.ts` hooks & `zod` schemas for `API-007`, `API-008`, `API-009`.
- [x] **T-02:** Implement `PackWorkspacePage.tsx`, `ManualJdModal.tsx`, and `RegenerateBar.tsx`.
- [x] **T-03:** Implement `ExportToolbar.tsx`, `ApplyConfirmModal.tsx`, and `index.ts`.
- [x] **T-04:** Write Vitest tests in `pack.test.tsx` (`test_FR005_*`, `test_FR006_*`, `test_BR004_*`).
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `apps/web-ui/src/features/pack/pack.test.tsx` | Component | `FR-005.AC1`–`AC2`, `FR-006.AC1`–`AC3`, `BR-004`, `EC-005` | Manual JD modal, regenerate/revert, PDF `.tex` fallback, clipboard copy, Mark Applied vs Withdraw all pass |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
pnpm --dir apps/web-ui exec tsc --noEmit
pnpm --dir apps/web-ui run lint
pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/pack
pnpm --dir apps/web-ui test -- --run src/features/pack/pack.test.tsx
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] All §7.2 commands exit `0`; zero edits outside `apps/web-ui/src/features/pack/`
- [x] Unsaved editor text preserved on every error path

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-13` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T19:13:00+05:30`
- **Completed By:** `phase-exec-team`
- **Git Commit / Diff Ref:** `local-verified`
- **Commands Executed & Results:**
  - `pnpm --dir apps/web-ui exec tsc --noEmit` → exit `0`
  - `pnpm --dir apps/web-ui run lint` → exit `0`
  - `pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/pack` → exit `0` (20 modules, 41 dependencies cruised, 0 violations)
  - `pnpm --dir apps/web-ui test -- --run src/features/pack/pack.test.tsx` → exit `0` (5 test files passed, 16 tests passed; `pack.test.tsx` 6/6 passed, 0 skipped)
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/13-pack-ui.md" --mode pre-completion` → exit `0` (`VERDICT: PASS`, 8 files within `owns_paths`, 0 errors)
- **Files Created / Modified:**
  - `apps/web-ui/src/features/pack/index.ts`
  - `apps/web-ui/src/features/pack/api.ts`
  - `apps/web-ui/src/features/pack/PackWorkspacePage.tsx`
  - `apps/web-ui/src/features/pack/ManualJdModal.tsx`
  - `apps/web-ui/src/features/pack/RegenerateBar.tsx`
  - `apps/web-ui/src/features/pack/ExportToolbar.tsx`
  - `apps/web-ui/src/features/pack/ApplyConfirmModal.tsx`
  - `apps/web-ui/src/features/pack/pack.test.tsx`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** Once `PH-12`, `PH-13`, and `PH-14` are all `completed`, Wave 8 (`PH-15`) is unlocked.
