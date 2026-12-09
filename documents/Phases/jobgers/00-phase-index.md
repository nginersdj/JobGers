---
doc_type: phase_index
product_name: "Jobgers"
version: 0.1
status: completed # draft | needs-input | ready-for-execution | in-progress | completed
created: 2026-12-03
updated: 2026-12-09
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
phases_dir: "documents/Phases/jobgers"
scope_mode: "full" # mvp-only | mvp-plus-next | full
counts:
  total_phases: 17
  completed_phases: 17
  parallel_waves: 11
  open_questions: 0
blocking_questions: []
---

# 00. Implementation Phases Master Index — Jobgers

> **Purpose:** Single source of truth for directing AI coding agents through the phased implementation of **Jobgers**. Every phase is a small, self-contained, verifiable unit of work derived strictly from `documents/PRD-Tech/jobgers-Tech-PRD.md` and `documents/PRD-Non-Tech/jobgers-PRD.md`.

---

# 1. Global Strict Rules for All Executing Agents

1. **Mandatory Pre-Start Dependency Gate (Hard Stop):**
   - Before writing or editing ANY file for phase `PH-XX`, read every upstream phase file listed in its `depends_on` array.
   - Verify **BOTH** the YAML frontmatter `status: completed` AND the completion tag `<!-- PHASE_STATUS: completed -->` in every upstream phase file.
   - If **ANY** upstream dependency still shows `status: pending` (or `in_progress` / `blocked`), **STOP IMMEDIATELY**, do NOT modify any repository files, report the exact incomplete upstream phase ID(s), and exit.
2. **One phase per agent session:** An executing agent works on **exactly one** phase file at a time, creating/modifying files **ONLY** inside its `owns_paths` and NEVER editing its `forbidden_paths`.
3. **Parallel execution safety:** Multiple AI agents may run concurrently **only** on phases in the **same `parallel_wave`** whose upstream dependencies are 100% `completed`. All phases sharing a wave have strictly disjoint `owns_paths`.
4. **Tech PRD is law:** No unlisted libraries or versions outside Tech PRD §6, no unapproved contract/schema changes (Tech PRD §0.3), no direct Python imports across `services/*`, no shared datastores (`DEC-029`). Raise `Q-Txx`, set `status: blocked`, and stop on any conflict.
5. **How to mark a phase complete:** Follow **§8 Strict Phase Completion Protocol** inside the phase file: all §7.2 commands exit `0` → tick §6 & §7.3 checkboxes `[x]` → fill §9 evidence → flip frontmatter `status: completed` + `<!-- PHASE_STATUS: completed -->` + `completed_at` + `evidence_commit` → update the Master Phase Tracker row and `counts.completed_phases` in this file.

---

# 2. Master Phase Tracker

| Phase ID | File | Wave | Depends On | Primary Scope (SVC / Area) | Est. Files | Status | Completed At | Evidence Commit |
|---|---|---:|---|---|---:|---|---|---|
| `PH-01` | [01-repo-foundation.md](./01-repo-foundation.md) | 0 | `None` | Monorepo skeleton, `AGENTS.md`, `Makefile`, pins, `infra/`, `tools/new-service`, CI gates | 18 | `completed` | `2026-12-06` | `local-verified` |
| `PH-02` | [02-shared-contracts.md](./02-shared-contracts.md) | 1 | `PH-01` | `shared/jobgers_shared`, `/contracts/openapi`, `/contracts/events`, `/contracts/ports/tests`, `/contracts/fakes` | 22 | `completed` | `2026-12-06` | `local-verified` |
| `PH-03` | [03-profile-service.md](./03-profile-service.md) | 2 | `PH-02` | `SVC-001` (`DB-001`, `API-001..003`, `EVT-007` clear saga, `FR-001`, `FR-009.AC2`) | 18 | `completed` | `2026-12-06` | `local-verified` |
| `PH-04` | [04-notification-service.md](./04-notification-service.md) | 2 | `PH-02` | `SVC-006` (`DB-006`, `API-013`, `COM-001..005` caps, `FR-009.AC1`) | 14 | `completed` | `2026-12-06` | `local-verified` |
| `PH-05` | [05-discovery-core.md](./05-discovery-core.md) | 3 | `PH-03`, `PH-04` | `SVC-002` core (`DB-002`, `SM-001/002`, `BR-002/003/005`, `API-004..006`, `EVT-001/002/006`) | 18 | `completed` | `2026-12-06` | `local-verified` |
| `PH-06` | [06-job-connectors.md](./06-job-connectors.md) | 4 | `PH-05` | `PORT-002` adapters (`INT-002` Apify, `INT-003` ATS APIs, `INT-004` CareerPageHtml + fixtures) | 14 | `completed` | `2026-12-06` | `local-verified` |
| `PH-07` | [07-pack-core.md](./07-pack-core.md) | 4 | `PH-05` | `SVC-003` core (`DB-003`, `SM-003`, `PORT-001` LLM adapters, `/prompts`, `BR-001` guard, `API-007`) | 20 | `completed` | `2026-12-07` | `local-verified` |
| `PH-08` | [08-pack-pdf.md](./08-pack-pdf.md) | 5 | `PH-07` | `PORT-004` Tectonic `0.17.0` LaTeX renderer + `.tex` fallback (`API-008`, `FR-006`) + `/evals` suite | 18 | `completed` | `2026-12-07` | `local-verified` |
| `PH-09` | [09-tracker-service.md](./09-tracker-service.md) | 5 | `PH-07` | `SVC-004` (`DB-004`, `SM-004`, `BR-004`, `API-009/010`, `.xlsx`/`.csv` export, `FR-011` API, `EVT-005`) | 18 | `completed` | `2026-12-07` | `local-verified` |
| `PH-10` | [10-email-sync.md](./10-email-sync.md) | 6 | `PH-09` | `SVC-005` (`DB-005`, `SM-005/006`, `PORT-003` IMAP/Gmail, `BR-006`/`EC-003`, `API-011/012`, `EVT-003/004/006`) | 20 | `completed` | `2026-12-07` | `local-verified` |
| `PH-11` | [11-web-shell.md](./11-web-shell.md) | 6 | `PH-03`, `PH-04` | `apps/web-ui` React 19 shell, API client, offline banner, Notifications, Setup Wizard (`JRN-001`), Settings | 22 | `completed` | `2026-12-07` | `local-verified` |
| `PH-12` | [12-feed-ui.md](./12-feed-ui.md) | 7 | `PH-06`, `PH-11` | `apps/web-ui/src/features/feed` (`JRN-002` Daily Feed, Fetch progress, Approve/Skip/Archive, Sources UI) | 14 | `completed` | `2026-12-07` | `local-verified` |
| `PH-13` | [13-pack-ui.md](./13-pack-ui.md) | 7 | `PH-08`, `PH-11` | `apps/web-ui/src/features/pack` (`JRN-003` Pack editor, Regenerate/Revert, PDF download, Copy skills, Mark Applied) | 14 | `completed` | `2026-12-07` | `local-verified` |
| `PH-14` | [14-tracker-ui.md](./14-tracker-ui.md) | 7 | `PH-10`, `PH-11` | `apps/web-ui/src/features/tracker` (`JRN-004` Tracker table, timeline, Check Emails, Ambiguous Drawer, Export) | 14 | `completed` | `2026-12-07` | `local-verified` |
| `PH-15` | [15-e2e-hardening.md](./15-e2e-hardening.md) | 8 | `PH-12`, `PH-13`, `PH-14` | `FLW-001`–`FLW-004` integration, Playwright E2E + WCAG 2.1 AA, perf/security tests, backup/debug/rollback, runbooks | 20 | `completed` | `2026-12-07` | `local-verified` |
| `PH-16` | [16-outreach-service.md](./16-outreach-service.md) | 9 | `PH-07`, `PH-09` | *(Next Slice)* `SVC-007` (`DB-007`, `PORT-005`, `INT-006`, `API-014`, `FR-010`, `BR-007`, feature-flagged) | 16 | `completed` | `2026-12-07` | `local-verified` |
| `PH-17` | [17-outreach-ui.md](./17-outreach-ui.md) | 10 | `PH-15`, `PH-16` | *(Next/Later Slice)* `JRN-005` Cold Outreach panel (`FR-010`) + Insights & Follow-Ups UI (`FR-011`) + `FLW-005` E2E | 14 | `completed` | `2026-12-09` | `local-verified` |

---

# 3. Dependency DAG & Parallel Execution Waves

```mermaid
flowchart TD
    PH01["PH-01: 01-repo-foundation"] --> PH02["PH-02: 02-shared-contracts"]
    PH02 --> PH03["PH-03: 03-profile-service"]
    PH02 --> PH04["PH-04: 04-notification-service"]
    PH03 --> PH05["PH-05: 05-discovery-core"]
    PH04 --> PH05
    PH03 --> PH11["PH-11: 11-web-shell"]
    PH04 --> PH11
    PH05 --> PH06["PH-06: 06-job-connectors"]
    PH05 --> PH07["PH-07: 07-pack-core"]
    PH07 --> PH08["PH-08: 08-pack-pdf"]
    PH07 --> PH09["PH-09: 09-tracker-service"]
    PH09 --> PH10["PH-10: 10-email-sync"]
    PH06 --> PH12["PH-12: 12-feed-ui"]
    PH11 --> PH12
    PH08 --> PH13["PH-13: 13-pack-ui"]
    PH11 --> PH13
    PH10 --> PH14["PH-14: 14-tracker-ui"]
    PH11 --> PH14
    PH12 --> PH15["PH-15: 15-e2e-hardening"]
    PH13 --> PH15
    PH14 --> PH15
    PH07 --> PH16["PH-16: 16-outreach-service"]
    PH09 --> PH16
    PH15 --> PH17["PH-17: 17-outreach-ui"]
    PH16 --> PH17
```

### Wave Execution Schedule
| Wave | Phases (Parallelisable — Disjoint `owns_paths`) | Gate to Unlock Next Wave |
|---|---|---|
| Wave 0 | `PH-01` | `PH-01` `completed` + `make check` baseline green |
| Wave 1 | `PH-02` | `PH-02` `completed` + `/contracts` schemas & port suites green |
| Wave 2 | `PH-03`, `PH-04` | `PH-03` & `PH-04` `completed` |
| Wave 3 | `PH-05` | `PH-05` `completed` |
| Wave 4 | `PH-06`, `PH-07` | `PH-06` & `PH-07` `completed` |
| Wave 5 | `PH-08`, `PH-09` | `PH-08` & `PH-09` `completed` |
| Wave 6 | `PH-10`, `PH-11` | `PH-10` & `PH-11` `completed` |
| Wave 7 | `PH-12`, `PH-13`, `PH-14` | `PH-12`, `PH-13` & `PH-14` `completed` |
| Wave 8 | `PH-15` | `PH-15` `completed` (MVP 100% shippable & hardened) |
| Wave 9 | `PH-16` | `PH-16` `completed` (Next-slice backend ready behind `FEATURE_OUTREACH_ENABLED`) |
| Wave 10 | `PH-17` | `PH-17` `completed` (Full product + `JRN-005` E2E green) |

---

# 4. Target Repository File Structure Overview

*(Aligned with Tech PRD §7.3 showing phase ownership per top-level directory.)*

```text
/
├── AGENTS.md, Makefile, pyproject.toml, .env.example   # PH-01
├── infra/ (docker-compose.yml, bundle-manifest.json)   # PH-01
├── tools/
│   ├── new-service, check_licences.py                  # PH-01
│   └── seed_dev.py, backup.py, debug_bundle.py         # PH-15
├── shared/jobgers_shared/                              # PH-02
├── contracts/ (openapi/, events/, ports/tests/, fakes/)# PH-02 (fakes/port tests refined by owning service phase)
├── prompts/                                            # PH-07
├── evals/                                              # PH-08
├── services/
│   ├── profile/                                        # PH-03
│   ├── notification/                                   # PH-04
│   ├── discovery/ (core: PH-05, adapters/sources: PH-06)# PH-05, PH-06
│   ├── pack/ (core/llm: PH-07, renderer/templates: PH-08)# PH-07, PH-08
│   ├── tracker/                                        # PH-09
│   ├── email-sync/                                     # PH-10
│   └── outreach/                                       # PH-16
├── apps/web-ui/
│   ├── shell, shared/, features/{setup,notifications,settings}/ # PH-11
│   ├── src/features/feed/                              # PH-12
│   ├── src/features/pack/                              # PH-13
│   ├── src/features/tracker/                           # PH-14
│   └── src/features/{outreach,insights}/               # PH-17
├── tests/ (e2e/, perf/, security/)                     # PH-15 (JRN-005 E2E in PH-17)
└── docs/runbooks/                                      # PH-15
```

---

# 5. Full Traceability Matrix (Tech PRD → Phases)

| Tech / PRD ID | Type | Implementing Phase(s) | Verification Layer |
|---|---|---|---|
| `SVC-001`, `DB-001`, `MasterProfile`, `ResumeBullet`, `API-001`..`API-003`, `EVT-007` | Service / Data / API / EVT | `PH-02`, `PH-03`, `PH-11`, `PH-15` | Unit / Int / Contract / E2E |
| `SVC-002`, `DB-002`, `JobSource`, `JobListing`, `SM-001`, `SM-002`, `API-004`..`API-006`, `EVT-001`, `EVT-002`, `EVT-006` | Service / Data / SM / API / EVT | `PH-02`, `PH-05`, `PH-06`, `PH-12`, `PH-15` | Unit / Int / Port / Contract / E2E |
| `PORT-002`, `INT-002`, `INT-003`, `INT-004` | Port / Integrations | `PH-02`, `PH-06` | Port Contract + Recorded Fixtures |
| `SVC-003`, `DB-003`, `ApplicationPack`, `SM-003`, `API-007`, `API-008` | Service / Data / SM / API | `PH-02`, `PH-07`, `PH-08`, `PH-13`, `PH-15` | Unit / Int / Contract / Eval / E2E |
| `PORT-001`, `INT-001`, `PORT-004` | Ports / Integrations | `PH-02`, `PH-07`, `PH-08` | Port Contract + Tectonic Int + `/evals` |
| `SVC-004`, `DB-004`, `TrackedApplication`, `SM-004`, `API-009`, `API-010`, `EVT-005` | Service / Data / SM / API / EVT | `PH-02`, `PH-09`, `PH-14`, `PH-17`, `PH-15` | Unit / Int / Contract / E2E |
| `SVC-005`, `DB-005`, `EmailConnection`, `EmailScanEvent`, `SM-005`, `SM-006`, `API-011`, `API-012`, `EVT-003`, `EVT-004`, `PORT-003`, `INT-005` | Service / Data / SM / API / EVT / Port | `PH-02`, `PH-10`, `PH-14`, `PH-15` | Unit / Int / Port / Eval / E2E |
| `SVC-006`, `DB-006`, `Notification`, `API-013`, `COM-001`..`COM-005` | Service / Data / API / COM | `PH-02`, `PH-04`, `PH-11`, `PH-15` | Unit / Int / Contract / E2E |
| `SVC-007`, `DB-007`, `OutreachDraft`, `API-014`, `PORT-005`, `INT-006` | Next-Slice Service / Port | `PH-02`, `PH-16`, `PH-17` | Unit / Int / Port / Contract / E2E |
| `PORT-006`, `PORT-007`, `INF-001`..`INF-003` | Core Ports / Infra | `PH-01`, `PH-02` | Unit / Port Contract / Docker Compose |
| `FLW-001`..`FLW-004` (`JRN-001`..`JRN-004`) | Flows / Journeys | `PH-11`..`PH-15` | Multi-Service Int + Playwright E2E |
| `FLW-005` (`JRN-005`) | Next/Later Flow / Journey | `PH-16`, `PH-17` | Playwright E2E |
| `FR-001`..`FR-009` (MVP `must`/`should`) | Functional Reqs | `PH-03`..`PH-15` | Unit / Int / Contract / E2E (`test_FR00X_*`) |
| `FR-010`, `FR-011` (Next/Later `should`/`could`) | Functional Reqs | `PH-09`, `PH-16`, `PH-17` | Unit / Int / E2E (`test_FR010_*`, `test_FR011_*`) |
| `BR-001`..`BR-007` | Business Rules | `PH-03`, `PH-05`, `PH-07`, `PH-09`, `PH-10`, `PH-16` | Unit + Eval (`test_BR00X_*`) |
| `NFR-001`..`NFR-008`, `SEC-001`..`SEC-008`, `EC-001`..`EC-005` | NFRs / Security / Edge Cases | `PH-01`..`PH-15` | Unit / Security / Perf / Playwright axe-core |

**Uncovered in-scope Tech PRD items:** None.

---

# 6. Planning Assumptions & Open Questions

| ID | Type | Description | Impact / Blocks | Owner | Status | Resolution |
|---|---|---|---|---|---|---|
| `ASM-P01` | assumption | Full scope mode selected: MVP phases `PH-01`..`PH-15` complete first, followed by feature-flagged Next/Later slices `PH-16`..`PH-17`. | Scope | human | approved | Confirmed in Round 1 interview. |
| `ASM-P02` | assumption | Output directory isolated under `documents/Phases/jobgers/` to support multi-product reuse of `documents/Phases/`. | Output layout | human | approved | Confirmed in Round 1 interview. |
| `ASM-P03` | assumption | Parallel-safe waves enforced with mandatory pre-start dependency tag verification (`status: completed` + `<!-- PHASE_STATUS: completed -->`); agents must stop immediately if any `depends_on` phase is still `pending`. | Agent execution safety | human | approved | Confirmed in Round 1 interview. |

---

# 7. Validation Checklist (Planner Gate — All 15 Must Pass Before `ready-for-execution`)

**Structure & Naming**
- [x] Every phase file follows `NN-{word1}-{word2}.md` (contiguous `01..N`, strictly two kebab-case words)
- [x] `00-phase-index.md` exists and matches all phase files 1-to-1 (`counts.total_phases`, filenames, waves, dependencies)
- [x] Every phase file contains valid YAML frontmatter and all required sections (§0 through §9)

**Decomposition & Sizing**
- [x] Dependency DAG is acyclic and topologically ordered (every `depends_on` exists and precedes the dependent phase)
- [x] Phases in the same `parallel_wave` have strictly disjoint `owns_paths` (zero parallel agent file collisions)
- [x] Every phase is small yet complete (cohesive deliverable, realistic file/LOC budget, leaves repo green)

**Coverage & Traceability**
- [x] 100% of in-scope `SVC-xxx`, `DB-xxx`, `Entity`, `SM-xxx`, `FLW-xxx` from the Tech PRD are covered
- [x] 100% of in-scope `API-xxx`, `EVT-xxx`, `PORT-xxx`, `INT-xxx`, `SEC-xxx` from the Tech PRD are covered
- [x] 100% of in-scope `FR-xxx` (`must`/`should`), `BR-xxx`, `NFR-xxx`, `JRN-xxx` are covered with explicit test expectations
- [x] Every `SVC-xxx` Completion Contract from Tech PRD §17.3 is instantiated in its implementing phase(s)

**Agent Execution Rules & Completion**
- [x] Every phase includes §0 Strict Agent Operating Rules and explicit `owns_paths` / `forbidden_paths`
- [x] Every phase includes §4 exact target file & directory structure tree aligned with Tech PRD §7.3
- [x] Every phase includes §7 concrete verification commands & test naming rules and §8–§9 Strict Phase Completion Protocol + Evidence Log

**Hygiene & Alignment**
- [x] Zero hidden placeholders (`TBD`, `TODO`, `???`, `<…>`, `<...>`) outside §9 evidence placeholders
- [x] Zero silent product/architectural inventions; all user planning questions resolved or logged as `Q-Pxx` / `ASM-Pxx`
