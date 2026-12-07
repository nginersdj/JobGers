---
doc_type: phase_prd
phase_id: PH-12
phase_number: 12
phase_slug: "12-feed-ui"
title: "Daily Job Feed & Job Sources Manager UI (JRN-002)"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 7
depends_on: ["PH-06", "PH-11"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 14
estimated_loc: 1300
owns_paths:
  - "apps/web-ui/src/features/feed/"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "apps/web-ui/src/App.tsx"
  - "apps/web-ui/src/shared/"
  - "apps/web-ui/src/features/pack/"
  - "apps/web-ui/src/features/tracker/"
  - "apps/web-ui/src/features/setup/"
  - "apps/web-ui/src/features/outreach/"
  - "services/"
prd_ids_covered: ["FR-002", "FR-003", "FR-004", "JRN-002", "NFR-001", "NFR-002", "NFR-004", "NFR-005", "EC-001", "EC-004"]
tech_ids_covered: ["FLW-002", "API-004", "API-005", "API-006"]
completed_at: "2026-12-07T19:18:30+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement the Daily Job Feed, non-blocking "Fetch New Jobs" progress bar, Approve/Skip/Undo triage cards, Archived/Skipped restore view, and Job Sources manager (up to 50 watched companies, Pause/Resume, NeedsAttention badges) inside `apps/web-ui/src/features/feed/`. Runs in parallel with `PH-13` (`13-pack-ui.md`) and `PH-14` (`14-tracker-ui.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `06-job-connectors.md` (`PH-06`) AND `11-web-shell.md` (`PH-11`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Strict parallel isolation (Wave 7):** Create/modify files **ONLY** inside `apps/web-ui/src/features/feed/`. **NEVER** edit `App.tsx`, `src/shared/`, `features/pack/`, or `features/tracker/` (parallel peers).
3. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§10.2 `FLW-002`, §11 `API-004`..`API-006`) and `jobgers-PRD.md` (`JRN-002`, `FR-002`–`FR-004`).
4. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver the complete `JRN-002` Daily Job Discovery & Approval UI and Job Sources Manager UI wired to `API-004`, `API-005`, and `API-006` with offline read support (`NFR-002`), non-blocking fetch progress, Undo skip toast, and Vitest component tests.

## 1.2 In-Scope Deliverables
- `DailyFeedPage.tsx`: Manual "Fetch New Jobs" button (disabled offline), non-blocking per-source progress indicator polling `GET /v1/discovery/runs/{run_id}`, partial-error Retry banner (`FR-003.AC3`), `<20` matches suggestion notice (`FR-003.AC2`), filter/sort controls (company, source, location, search).
- `JobCard.tsx`: Title, company, India location/remote tag, INR salary (`formatInr`), source badge, IST date, direct external link, "Approve" & "Skip" buttons with Undo toast (`FR-004.AC3`).
- `ApprovedArchiveTabs.tsx`: "Approved — Ready to Prepare" list (linking to `/pack/:jobId`) and "Archived & Skipped" searchable view with "Restore" button (`FR-004.AC2`–`AC3`).
- `JobSourcesPage.tsx`: Enable LinkedIn/Naukri, add/edit/pause/resume/delete up to 50 company career pages & ATS boards (`API-004`), inline `NeedsAttention` error state (`FR-002.AC2`).
- `index.ts` exporting route components consumed by `PH-11`'s lazy route slot.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Pack editor UI (`PH-13`), Tracker UI (`PH-14`), Playwright E2E (`PH-15`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-06` ([06-job-connectors.md](./06-job-connectors.md)) | `completed` | `SVC-002` `API-004`..`API-006` + all `PORT-002` adapters | `grep -E "^status: completed" documents/Phases/jobgers/06-job-connectors.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/06-job-connectors.md` |
| `PH-11` ([11-web-shell.md](./11-web-shell.md)) | `completed` | `apps/web-ui` shell, `apiClient.ts`, `formatters.ts`, lazy route slot | `grep -E "^status: completed" documents/Phases/jobgers/11-web-shell.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/11-web-shell.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §10.2 `FLW-002`, §11 `API-004`–`API-006`, §14 `NFR-002`/`004`/`005` | Exact API payloads & polling flow |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `JRN-002`, `FR-002`, `FR-003`, `FR-004`, `EC-001`, `EC-004` | Exact empty/loading/error copy & UX flows |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
apps/web-ui/src/features/feed/
├── index.ts                         # Public feature route exports
├── api.ts                           # TanStack Query hooks for API-004..API-006
├── DailyFeedPage.tsx                # Daily Feed + non-blocking fetch progress + filters
├── JobCard.tsx                      # Approve / Skip / external link card
├── FetchProgressBanner.tsx          # Live per-source status + Retry on partial failure
├── ArchiveView.tsx                  # Skipped & 14-day Archived searchable list + Restore
├── JobSourcesPage.tsx               # Watched companies & ATS source manager (max 50)
├── SourceFormModal.tsx              # Add/edit URL with inline NeedsAttention feedback
└── feed.test.tsx                    # Vitest component tests
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `apps/web-ui/src/features/feed/`.
- **Forbidden paths (`forbidden_paths`):** `App.tsx`, `src/shared/`, all other `src/features/*`, `services/`.
- **Size budget:** ≤ 14 files, ≤ 1,300 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- Clicking "Fetch New Jobs" calls `POST /v1/discovery/fetch` (`API-005`) and polls `GET /v1/discovery/runs/{run_id}` without blocking navigation to Tracker/Pack (`FR-003`).
- Clicking "Skip" removes card optimistically and shows an Undo toast calling `PATCH /v1/jobs/{id}/status` (`status=New`) on undo (`FR-004.AC3`).
- Save failure reverts card cleanly and displays `"Could not save your choice—please try again."` (`FR-004`).
- Offline mode keeps saved Daily Feed & Archive 100% readable while disabling "Fetch New Jobs" (`NFR-002`).

## 5.2 Data Models, Storage & Migrations
N/A — TanStack Query cache validated with `zod`.

## 5.3 Contracts, APIs, Events & Ports
- Consumes `API-004`, `API-005`, `API-006` via `src/shared/apiClient.ts`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `FR-003.AC2` | `<20` new matches | Renders all found jobs + notice suggesting broadening target titles or adding more sources. |
| `FR-003.AC3` | Mid-fetch network drop | Preserves fetched listings + displays top error banner with "Retry Fetch" button. |
| `FR-002.AC2` | Broken source URL | Highlights failing source with `NeedsAttention` badge, plain-language reason, and Edit/Pause buttons. |

## 5.5 Security, Config & Observability Controls
- External job links open with `target="_blank" rel="noopener noreferrer"`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Create `api.ts` TanStack Query hooks & `zod` schemas for `API-004`–`API-006`.
- [x] **T-02:** Implement `DailyFeedPage.tsx`, `JobCard.tsx`, `FetchProgressBanner.tsx`, and `ArchiveView.tsx`.
- [x] **T-03:** Implement `JobSourcesPage.tsx`, `SourceFormModal.tsx`, and `index.ts`.
- [x] **T-04:** Write Vitest tests in `feed.test.tsx` (`test_FR002_*`..`test_FR004_*`).
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `apps/web-ui/src/features/feed/feed.test.tsx` | Component | `FR-002.AC1`–`AC2`, `FR-003.AC1`–`AC3`, `FR-004.AC1`–`AC3` | Fetch progress, `<20` notice, partial Retry, Approve/Skip/Undo, Archive Restore, NeedsAttention source all pass |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
pnpm --dir apps/web-ui exec tsc --noEmit
pnpm --dir apps/web-ui run lint
pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/feed
pnpm --dir apps/web-ui test -- --run src/features/feed/feed.test.tsx
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] All §7.2 commands exit `0`; zero edits outside `apps/web-ui/src/features/feed/`
- [x] WCAG 2.1 AA keyboard navigation & ARIA labels verified on feed cards and modals

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-12` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T19:18:30+05:30`
- **Completed By:** `phase-exec-team`
- **Git Commit / Diff Ref:** `local-verified`
- **Commands Executed & Results:**
  - `pnpm --dir apps/web-ui exec tsc --noEmit` → `exit 0` (0 TypeScript errors)
  - `pnpm --dir apps/web-ui run lint` → `exit 0` (0 ESLint errors/warnings)
  - `pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src/features/feed` → `exit 0` (`no dependency violations found (22 modules, 58 dependencies cruised)`)
  - `pnpm --dir apps/web-ui test -- --run src/features/feed/feed.test.tsx` → `exit 0` (`5 passed (5)` test files, `19 passed (19)` tests, `9/9` in `feed.test.tsx`, `0` skipped)
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/12-feed-ui.md" --mode pre-completion` → `exit 0` (`VERDICT: PASS`, 9 files in `owns_paths`)
- **Files Created / Modified:**
  - `apps/web-ui/src/features/feed/index.ts`
  - `apps/web-ui/src/features/feed/api.ts`
  - `apps/web-ui/src/features/feed/DailyFeedPage.tsx`
  - `apps/web-ui/src/features/feed/JobCard.tsx`
  - `apps/web-ui/src/features/feed/FetchProgressBanner.tsx`
  - `apps/web-ui/src/features/feed/ArchiveView.tsx`
  - `apps/web-ui/src/features/feed/JobSourcesPage.tsx`
  - `apps/web-ui/src/features/feed/SourceFormModal.tsx`
  - `apps/web-ui/src/features/feed/feed.test.tsx`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** Once `PH-12`, `PH-13`, and `PH-14` are all `completed`, Wave 8 (`PH-15`) is unlocked.
