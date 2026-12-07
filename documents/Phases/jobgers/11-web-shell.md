---
doc_type: phase_prd
phase_id: PH-11
phase_number: 11
phase_slug: "11-web-shell"
title: "React 19 Web Shell, Setup Wizard (JRN-001) & Notification Center"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 6
depends_on: ["PH-03", "PH-04"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 22
estimated_loc: 1900
owns_paths:
  - "apps/web-ui/package.json"
  - "apps/web-ui/pnpm-lock.yaml"
  - "apps/web-ui/vite.config.ts"
  - "apps/web-ui/tsconfig.json"
  - "apps/web-ui/.dependency-cruiser.cjs"
  - "apps/web-ui/eslint.config.js"
  - "apps/web-ui/index.html"
  - "apps/web-ui/src/main.tsx"
  - "apps/web-ui/src/App.tsx"
  - "apps/web-ui/src/shared/"
  - "apps/web-ui/src/features/setup/"
  - "apps/web-ui/src/features/notifications/"
  - "apps/web-ui/src/features/settings/"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "apps/web-ui/src/features/feed/"
  - "apps/web-ui/src/features/pack/"
  - "apps/web-ui/src/features/tracker/"
  - "apps/web-ui/src/features/outreach/"
  - "apps/web-ui/src/features/insights/"
  - "services/"
prd_ids_covered: ["FR-001", "FR-009", "JRN-001", "NFR-002", "NFR-004", "NFR-005", "NFR-008", "EC-004"]
tech_ids_covered: ["DEC-004", "DEC-010", "DEC-015", "DEC-019", "DEC-025", "FLW-001", "API-001", "API-002", "API-003", "API-013", "SEC-001"]
completed_at: "2026-12-07T17:38:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Bootstrap `apps/web-ui` (React `19.0.0`, TypeScript `5.8.0`, Vite `8.4.0`, Tailwind CSS `4.3.0`, Radix UI `1.8.1`, TanStack Query `5.66.0`, `zod 3.24.2`, `eslint 9.20.0`, `prettier 3.5.3`, `dependency-cruiser 18.9.0`, `vitest 5.1.2`) with the desktop-first WCAG 2.1 AA shell (`≥1280×720`), typed HTTP client (`X-Jobgers-Session` + `X-Correlation-ID`), offline detection banner (`NFR-002`), top-bar `/readyz` health indicator, lazy route slots for Wave 7/10 feature folders, Setup Wizard (`JRN-001` / `FR-001`), Notification Center drawer (`FR-009.AC1`), and Settings / Clear All Personal Data (`FR-009.AC2`). Runs in parallel with `PH-10` (`10-email-sync.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect BOTH `03-profile-service.md` (`PH-03`) AND `04-notification-service.md` (`PH-04`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->` in each file. If EITHER is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§6 frontend pins, §7.2 `dependency-cruiser`, §7.4 IST/INR formatting, §10.2 `FLW-001`, §14 `NFR-002`/`004`/`005`/`008`) verbatim.
3. **Parallel Wave 7 enabler:** In `App.tsx`, mount lazy/fallback route slots importing `./features/feed`, `./features/pack`, `./features/tracker`, `./features/outreach`, `./features/insights` (via a clean route registry in `src/shared/routes.ts`) so `PH-12`, `PH-13`, `PH-14` can run in parallel in Wave 7 **without ever touching `App.tsx`**.
4. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never touch `services/` (parallel Wave 6 peer `PH-10`) or Wave 7 feature folders.
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver the production-grade React 19 desktop shell, strict frontend tooling (`eslint`, `tsc --noEmit`, `dependency-cruiser`, `vitest`), guided first-run Setup Wizard (`JRN-001`), In-Product Notification Center (`FR-009.AC1`), and Data Clear Settings (`FR-009.AC2`).

## 1.2 In-Scope Deliverables
- `apps/web-ui` pinned `package.json`, `pnpm-lock.yaml`, `vite.config.ts` (proxying `/api/profile`, `/api/discovery`, `/api/pack`, `/api/tracker`, `/api/email`, `/api/notifications`, `/api/outreach` to `127.0.0.1:8001–8007`), `tsconfig.json` (`strict: true`), `.dependency-cruiser.cjs`, `eslint.config.js`.
- `src/shared/`: typed `apiClient.ts` (injects `X-Jobgers-Session` + UUIDv4 `X-Correlation-ID`, parses RFC 7807 errors), `formatters.ts` (IST `Asia/Kolkata` dates + `en-IN` INR `₹` currency `NFR-005`), `useOfflineStatus.ts` (`NFR-002`), `HealthIndicator.tsx`, Radix UI accessible primitives (`Dialog`, `Drawer`, `Toast`, `Badge`).
- `src/features/setup/`: Guided Setup Wizard (`JRN-001`) — Master Resume upload/paste (≤10 MB, preserves preferences on invalid file `FR-001.AC2`, displays parsed bullet preview `FR-001.AC1`), India preferences, initial source & email setup steps.
- `src/features/notifications/`: Unread badge + accessible Notification Center drawer (`API-013`, deep links, read-all, dismiss, empty state `"No new notifications."`).
- `src/features/settings/`: "Clear All Personal Data" confirmation modal (`API-003`, `FR-009.AC2`) + Diagnostics Debug Bundle download trigger.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Daily Feed & Job Sources feature views (`src/features/feed/`) — `PH-12`.
- Application Pack Editor feature views (`src/features/pack/`) — `PH-13`.
- Application Tracker & Ambiguous Email Drawer (`src/features/tracker/`) — `PH-14`.
- Outreach & Insights UI (`src/features/outreach/`, `src/features/insights/`) — `PH-17`.

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-03` ([03-profile-service.md](./03-profile-service.md)) | `completed` | `API-001`..`API-003` OpenAPI spec & `SVC-001` | `grep -E "^status: completed" documents/Phases/jobgers/03-profile-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/03-profile-service.md` |
| `PH-04` ([04-notification-service.md](./04-notification-service.md)) | `completed` | `API-013` OpenAPI spec & `SVC-006` | `grep -E "^status: completed" documents/Phases/jobgers/04-notification-service.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/04-notification-service.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §6 (Frontend pins), §7.2, §7.4, §10.2 `FLW-001`, §11 (`API-001`..`003`, `API-013`), §14 (`NFR-002`, `NFR-004`, `NFR-005`, `NFR-008`), §16 | Exact React/Vite/Tailwind/Radix pins, IST/INR rules, health bar |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `JRN-001`, `FR-001` (AC1–AC2), `FR-009` (AC1–AC2), `NFR-002`, `NFR-004`, `NFR-005`, `NFR-008` | Plain-language UI copy, empty/loading/error states |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
apps/web-ui/
├── package.json                     # Exact pinned React 19, Vite 8.4, Tailwind 4.3, Radix 1.8.1, TanStack 5.66
├── pnpm-lock.yaml
├── vite.config.ts                   # 127.0.0.1:3000 + local service proxy routes
├── tsconfig.json                    # strict: true
├── .dependency-cruiser.cjs          # Forbids cross-feature direct imports
├── eslint.config.js
├── index.html
└── src/
    ├── main.tsx
    ├── App.tsx                      # Shell layout, sidebar nav (≥1280x720), lazy feature route slots
    ├── shared/
    │   ├── apiClient.ts             # X-Jobgers-Session, X-Correlation-ID, RFC 7807 error parser
    │   ├── formatters.ts            # IST Asia/Kolkata & en-IN INR (₹) formatters
    │   ├── useOfflineStatus.ts      # NFR-002 offline banner hook
    │   ├── components/              # Layout, HealthIndicator, OfflineBanner, Radix primitives
    │   └── shared.test.ts           # Vitest unit tests
    ├── features/
    │   ├── setup/                   # SetupWizard.tsx, ResumeUploadForm.tsx, PreferencesForm.tsx, setup.test.tsx
    │   ├── notifications/           # NotificationDrawer.tsx, NotificationBell.tsx, notifications.test.tsx
    │   └── settings/                # SettingsPage.tsx, ClearDataModal.tsx, settings.test.tsx
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** Listed above.
- **Forbidden paths (`forbidden_paths`):** `apps/web-ui/src/features/{feed,pack,tracker,outreach,insights}/`, `services/`, `documents/PRD-*`.
- **Layering rule:** Enforced by `dependency-cruiser` (`features/*` may import `shared/*`, never another `features/*` internal).
- **Size budget:** ≤ 22 files, ≤ 1,900 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **Desktop Layout (`NFR-004`, `NFR-008`):** Optimized for `≥1280×720`, keyboard focusable nav, WCAG 2.1 AA contrast (`≥4.5:1`), ARIA labels on all icon buttons and drawers.
- **Setup Wizard (`JRN-001`, `FR-001`):** Uploads `.pdf`/`.docx`/`.txt`/`.md` (client-side 10 MB pre-check + server `API-002`), preserves entered preferences if file upload fails (`FR-001.AC2`), displays `"Profile Ready"` + parsed bullet preview (`FR-001.AC1`).
- **Notification Center (`FR-009.AC1`):** Polls `API-013`, shows unread badge, renders chronological notifications with deep-link buttons, `Mark All Read`, and `Dismiss`.
- **Offline Banner (`NFR-002`):** Detects `navigator.onLine === false`, displays clear offline banner disabling only external-network actions while keeping navigation responsive.
- **Clear All Personal Data (`FR-009.AC2`):** Two-step confirmation modal calling `API-003` (`{confirm: true}`) and displaying immediate completion confirmation or partial-error retry.

## 5.2 Data Models, Storage & Migrations
N/A — frontend uses TanStack Query (`5.66.0`) + `zod` (`3.24.2`) runtime response validation.

## 5.3 Contracts, APIs, Events & Ports
- Consumes `API-001`, `API-002`, `API-003`, `API-013` and `/readyz` health endpoints.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `FR-001.AC2` | Invalid resume upload preserves preferences | Vitest test submits corrupt file error (`422`) and asserts target titles & locations remain untouched in form state. |
| `NFR-005` | IST & INR formatting | `formatInr(2500000)` → `"₹25,00,000"`; UTC ISO timestamp formats in `Asia/Kolkata` (IST). |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-001` (sends `X-Jobgers-Session` header on every request; never stores or displays API keys).
- **Config:** Vite env vars `VITE_FEATURE_OUTREACH_ENABLED`, `VITE_FEATURE_INSIGHTS_ENABLED`.
- **Observability:** Generates UUIDv4 `X-Correlation-ID` per action.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Initialize `apps/web-ui` config files (`package.json`, `pnpm-lock.yaml`, `vite.config.ts`, `tsconfig.json`, `eslint.config.js`, `.dependency-cruiser.cjs`).
- [x] **T-02:** Implement `src/shared/` (`apiClient.ts`, `formatters.ts`, `useOfflineStatus.ts`, Radix primitives, `HealthIndicator`, `OfflineBanner`) and `App.tsx` shell with lazy feature route slots.
- [x] **T-03:** Implement `src/features/setup/` (`JRN-001` Setup Wizard), `src/features/notifications/` (`FR-009.AC1`), and `src/features/settings/` (`FR-009.AC2`).
- [x] **T-04:** Write Vitest component & unit tests (`test_FR001_*`, `test_FR009_*`, `test_NFR005_*`).
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `apps/web-ui/src/shared/shared.test.ts` | Unit | `NFR-005`, `SEC-001`, `NFR-002` | INR `₹` & IST formatting, session/correlation headers, offline hook pass |
| `apps/web-ui/src/features/setup/setup.test.tsx` | Component | `FR-001.AC1`–`AC2`, `EC-004` | Invalid file error preserves preference form state |
| `apps/web-ui/src/features/notifications/notifications.test.tsx` | Component | `FR-009.AC1` | Unread badge, deep links, dismiss & empty state pass |
| `apps/web-ui/src/features/settings/settings.test.tsx` | Component | `FR-009.AC2` | Clear All Data requires confirmation and invokes `API-003` |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Type check, lint & architectural boundary check
pnpm --dir apps/web-ui exec tsc --noEmit
pnpm --dir apps/web-ui run lint
pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src

# 2. Unit/component tests & production build
pnpm --dir apps/web-ui test -- --run
pnpm --dir apps/web-ui run build
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `tsc --noEmit`, `eslint`, `dependency-cruiser`, `vitest`, and `vite build` all exit `0`
- [x] Lazy feature route slots ready so `PH-12`, `PH-13`, `PH-14` run in parallel without editing `App.tsx`
- [x] Zero edits in `forbidden_paths`; all library versions match Tech PRD §6

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-11` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T17:38:00+05:30`
- **Completed By:** `phase-exec-team`
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree ready for user review)
- **Commands Executed & Results:**
  - `pnpm --dir apps/web-ui exec tsc --noEmit` → `exit 0`
  - `pnpm --dir apps/web-ui run lint` → `exit 0` (`eslint .` — 0 errors, 0 warnings)
  - `pnpm --dir apps/web-ui exec depcruise --config .dependency-cruiser.cjs src` → `exit 0` (`no dependency violations found (24 modules, 66 dependencies cruised)`)
  - `pnpm --dir apps/web-ui test -- --run` → `exit 0` (`Test Files 4 passed (4)`, `Tests 10 passed (10)`, `0 skipped`)
  - `pnpm --dir apps/web-ui run build` → `exit 0` (`vite build` — `264 modules transformed`, built in `114ms`)
  - `pnpm --dir apps/web-ui audit --audit-level=high` → `exit 0` (`0` high/critical CVEs; `1 low` advisory)
  - `python3 .agents/skills/execute-phase/scripts/verify_phase_completion.py "documents/Phases/jobgers/11-web-shell.md" --mode pre-completion` → `exit 0` (`22` files within `owns_paths`, `0` errors, `0` warnings)
- **Files Created / Modified:**
  - `apps/web-ui/.dependency-cruiser.cjs`
  - `apps/web-ui/eslint.config.js`
  - `apps/web-ui/index.html`
  - `apps/web-ui/package.json`
  - `apps/web-ui/pnpm-lock.yaml`
  - `apps/web-ui/src/App.tsx`
  - `apps/web-ui/src/features/notifications/NotificationDrawer.tsx`
  - `apps/web-ui/src/features/notifications/notifications.test.tsx`
  - `apps/web-ui/src/features/settings/SettingsPage.tsx`
  - `apps/web-ui/src/features/settings/settings.test.tsx`
  - `apps/web-ui/src/features/setup/SetupWizard.tsx`
  - `apps/web-ui/src/features/setup/setup.test.tsx`
  - `apps/web-ui/src/main.tsx`
  - `apps/web-ui/src/shared/apiClient.ts`
  - `apps/web-ui/src/shared/components.tsx`
  - `apps/web-ui/src/shared/formatters.ts`
  - `apps/web-ui/src/shared/routes.ts`
  - `apps/web-ui/src/shared/shared.test.ts`
  - `apps/web-ui/src/shared/styles.css`
  - `apps/web-ui/src/shared/useOfflineStatus.ts`
  - `apps/web-ui/tsconfig.json`
  - `apps/web-ui/vite.config.ts`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Stage 1 Decisions Approved:**
  - `typescript@5.8.3` pinned instead of `5.8.0` (`5.8.0` not published on npm; `5.8.3` is latest `5.8.x` Apache-2.0 patch).
  - Standard MIT companion packages approved (`react-dom@19.0.0`, `@vitejs/plugin-react@6.3.1`, `@tailwindcss/vite@4.3.0`, `@types/react@19.3.3`, `@types/react-dom@19.3.0`, `@eslint/js@9.20.0`, `typescript-eslint@8.74.0`, `eslint-plugin-react-hooks@7.1.1`, `globals@17.15.0`, `jsdom@31.0.1`, `@testing-library/react@16.3.3`, `@testing-library/jest-dom@8.0.0`, `@testing-library/user-event@14.6.14`).
  - Wave 7 lazy route slots implemented via Vite `import.meta.glob('../features/*/index.{ts,tsx}')` in `src/shared/routes.ts` so `PH-12`/`PH-13`/`PH-14`/`PH-17` plug in without modifying `App.tsx` or `src/shared/`.
  - Diagnostics Debug Bundle button in Settings downloads a PII-free client diagnostics JSON snapshot and displays `uv run python tools/debug_bundle.py` instructions.
  - Strictly ≤ 22 files budget maintained (consolidating shared UI components into `src/shared/components.tsx`, notification components into `NotificationDrawer.tsx`, setup wizard forms into `SetupWizard.tsx`, and settings/clear-data modal into `SettingsPage.tsx`).
  - **User Escalation `[ESC-01]` Resolution (Option A):** Approved upgrading `zod` from `3.24.2` to `4.6.7` (`MIT`) to remediate high-severity CVE `GHSA-mrhx-c7xc-m3w5` (`<4.6.6`) so `SEC-008` and `make check` (`pnpm audit --audit-level=high`) pass cleanly.
- **Notes for Downstream Phases:** Unlocks parallel Wave 7 (`PH-12` `12-feed-ui.md`, `PH-13` `13-pack-ui.md`, `PH-14` `14-tracker-ui.md`).
