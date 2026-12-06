---
doc_type: phase_prd
phase_id: PH-01
phase_number: 1
phase_slug: "01-two-words"
title: "<Short Clear Phase Title>"
product_name: "<Product Name>"
status: pending # pending | in_progress | blocked | completed
parallel_wave: 0 # Phases in the same wave touch disjoint owns_paths and may run in parallel
depends_on: [] # e.g., ["PH-01", "PH-02"]
upstream_tech_prd: "documents/PRD-Tech/<product-slug>-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/<product-slug>-PRD.md"
estimated_files: 0 # Target <= 25 files per phase
estimated_loc: 0 # Target <= 2500 LOC per phase
owns_paths:
  - "<exact/path/or/dir/this-phase-owns>"
forbidden_paths:
  - "<exact/path/or/dir/never-to-modify-in-this-phase>"
prd_ids_covered: [] # e.g., ["FR-001", "BR-001", "NFR-003", "EC-004", "JRN-001"]
tech_ids_covered: [] # e.g., ["SVC-001", "DB-001", "API-001", "EVT-007", "PORT-007", "SEC-002"]
completed_at: "" # ISO-8601 date/timestamp filled ONLY when status becomes completed
completed_by: "" # Agent/developer identifier
evidence_commit: "" # Git commit hash or verified local check run ID
---

> **Purpose:** This file is a self-contained, atomic execution specification for an AI coding agent. It covers a small yet complete vertical/bounded slice of the system derived strictly from the upstream Tech PRD. Complete every task, satisfy every verification gate, and follow **§8 Strict Phase Completion Protocol** before marking this phase `completed`.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Authoritative hierarchy:** When this phase doc and existing code disagree, this doc and the upstream Tech PRD win. When this phase doc and the Tech PRD disagree, **stop and raise a blocker** (`Q-Txx`) instead of guessing.
2. **Reading order before writing any code:**
   1. Read root `AGENTS.md` (if present in the repository).
   2. Read this entire phase file (§0 through §9).
   3. Read ONLY the targeted Tech PRD and Non-Tech PRD sections listed in **§3**.
   4. Inspect existing files inside `owns_paths` and consumed `/contracts` files.
3. **Strict file & boundary discipline:**
   - Create or modify files **ONLY** inside `owns_paths` (and the exact file tree in **§4**).
   - **NEVER** edit files inside `forbidden_paths` or another service's internals/datastore.
   - **NEVER** import across service boundaries; communicate strictly via `/contracts` (`API-xxx` / `EVT-xxx`) and test doubles.
4. **Zero unlisted technologies or silent contract changes:**
   - Do **NOT** introduce any library, framework, datastore, tool, or version not pinned in Tech PRD §6.
   - Do **NOT** alter any `API-xxx`, `EVT-xxx`, `PORT-xxx`, or database schema contract without an ADR and human approval (Tech PRD §0.3).
5. **Stop-on-ambiguity rule:** If a requirement, contract, or upstream dependency is missing, broken, or ambiguous, do **NOT** improvise. Set frontmatter `status: blocked`, document the exact blocker in **§9**, and escalate immediately.
6. **Leave the repository green:** Never mark this phase complete with failing tests, skipped quality gates, lint/type errors, or unrecorded evidence.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
<2–4 crisp sentences stating exactly what working, verifiable capability exists at the end of this phase.>

## 1.2 In-Scope Deliverables
- <Concrete deliverable 1 mapped to Tech/PRD IDs>
- <Concrete deliverable 2 mapped to Tech/PRD IDs>

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- <Deferred item 1 — handled in `PH-xx` (`NN-two-words.md`)>
- <Deferred item 2 — handled in `PH-xx` (`NN-two-words.md`)>

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-xx` (`NN-two-words.md`) | `completed` | <Exact files, contracts, migrations, or fakes required> | <Command or file check to run before starting> |

*(Write `None — Phase 01 is the root foundation phase.` if `depends_on: []`.)*

---

# 3. Required Reading & Authoritative References

Read **only** these targeted sections before coding:

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `<upstream_tech_prd>` | `<e.g., §2 DEC-003/005/010, §6 Stack, §7.1–7.5, §8.2 SVC-001, §9.2 MasterProfile, §11 API-001..003, §17.3 SVC-001>` | `<Exact design & contract rules>` |
| `<upstream_non_tech_prd>` | `<e.g., FR-001 (AC1–AC2), BR-001 worked example, EC-004, NFR-003>` | `<Exact acceptance criteria & worked examples>` |
| Repository files | `<e.g., AGENTS.md, contracts/openapi/profile-v1.yaml>` | `<Local conventions & contracts>` |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
<exact-root-or-service-dir>/
├── <file-or-dir-1>          # <concise responsibility>
├── <file-or-dir-2>          # <concise responsibility>
└── tests/
    ├── unit/                # <unit test files>
    ├── integration/         # <integration test files>
    └── contract/            # <contract test files>
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `<list matching frontmatter>`
- **Forbidden paths (`forbidden_paths`):** `<list matching frontmatter>`
- **Layering rule (Tech PRD §7):** `<e.g., domain → (none); application → domain + ports; adapters → ports + domain; api → application + contracts; enforced by import-linter>`
- **Size budget:** ≤ `<N>` files, ≤ `<M>` LOC in this phase.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
<Concrete implementation specification for every service, module, UI component, or infra piece in this phase. Reference exact pinned library versions from Tech PRD §6.>

## 5.2 Data Models, Storage & Migrations
<Exact entities, fields, constraints, indexes, SQLite/DB file or schema, Alembic/migration requirements, or `N/A — no datastore owned by this phase`.>

## 5.3 Contracts, APIs, Events & Ports
<Exact `API-xxx`, `EVT-xxx`, `PORT-xxx`, `INT-xxx`, and fake/test-double requirements, or `N/A — no external/inter-service contracts in this phase`.>

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `<BR-xxx / SM-xxx / EC-xxx>` | `<Summary>` | `<Deterministic logic, error code, and PRD worked example to test>` |

## 5.5 Security, Config & Observability Controls
- **Security (`SEC-xxx`):** <Exact controls required in this phase>
- **Config / `.env.example`:** <Exact env vars with safe defaults; zero hard-coded secrets/models>
- **Observability:** <Structured logs with `X-Correlation-ID`, `/healthz`, `/readyz`, `/metrics`, PII redaction>

---

# 6. Step-by-Step Execution Plan

Execute these atomic subtasks in order, ticking `[x]` only as each is verified:

- [ ] **T-01:** <Atomic subtask 1 + exact files touched>
- [ ] **T-02:** <Atomic subtask 2 + exact files touched>
- [ ] **T-03:** <Atomic subtask 3 + exact files touched>
- [ ] **T-04:** <Atomic subtask 4 — tests, fakes, SPEC.md / docs>
- [ ] **T-05:** <Atomic subtask 5 — run all §7 verification commands and record §9 evidence>

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_<PRD_ID>_<behaviour>` | Unit / Integration / Contract / Port / E2E / Security | `<FR-xxx.ACy, BR-xxx, EC-xxx>` | `<Exact assertion & threshold>` |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & static type check
<exact command>

# 2. Architectural boundary / import check
<exact command>

# 3. Unit, integration & contract tests with coverage gate
<exact command>

# 4. Full local CI gate (if applicable)
<exact command>
```

## 7.3 Phase Completion Contract (Derived from Tech PRD §17.3)
- [ ] All subtasks `T-01`..`T-NN` in §6 are completed and checked `[x]`
- [ ] All required tests in §7.1 exist, follow `test_<PRD_ID>_<behaviour>`, and pass 100%
- [ ] Coverage gate met (e.g., ≥ 85% on `domain/` & `application/`) and 0 lint/type/boundary errors
- [ ] Every file created/modified is strictly within `owns_paths`; zero edits in `forbidden_paths`
- [ ] No unlisted dependencies introduced; config documented in `.env.example`; zero PII/secrets in logs
- [ ] Relevant service `SPEC.md`, `/contracts`, and test doubles/fakes updated (where applicable)

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

An AI agent may mark this phase `completed` **ONLY** by executing every step below in order:

1. **Verify all checks locally:** Run every command in **§7.2** from a clean state and confirm **exit code `0`** with zero skipped/xfailed required tests.
2. **Tick checklists:** Mark every completed subtask in **§6** and every verified contract box in **§7.3** as `[x]`.
3. **Record verifiable evidence in §9:** Fill in the exact Git commit hash (or working-tree diff summary if uncommitted), exact commands run, test pass counts, coverage percentage, and file list changed.
4. **Update this phase file's YAML frontmatter:**
   - Change `status: pending` (or `in_progress`) → `status: completed`
   - Fill `completed_at` (ISO-8601, e.g. `2026-12-04T14:30:00Z`)
   - Fill `completed_by` (e.g. `coding-agent`)
   - Fill `evidence_commit` (exact Git SHA or `local-verified`)
5. **Update `00-phase-index.md`:**
   - Update this phase's row in the Master Phase Tracker table to `completed`, add the date and evidence commit, and increment the completed counter.
6. **If Blocked (Do NOT fake completion):**
   - Set frontmatter `status: blocked` here and in `00-phase-index.md`.
   - Record the exact failing command, missing dependency, or `Q-Txx` decision needed under **§9.2 Blockers / Handoff Notes** and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `<pending>`
- **Completed By:** `<pending>`
- **Git Commit / Diff Ref:** `<pending>`
- **Commands Executed & Results:**
  - `<command>` → `<exit code, passed/failed counts, coverage %>`
- **Files Created / Modified:**
  - `<list>`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** `<Any verified ports, fixture paths, or gotchas for dependent phases>`
