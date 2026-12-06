---
doc_type: phase_index
product_name: "<Product Name>"
version: 0.1
status: draft # draft | needs-input | ready-for-execution | in-progress | completed
created: YYYY-MM-DD
updated: YYYY-MM-DD
upstream_tech_prd: "documents/PRD-Tech/<product-slug>-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/<product-slug>-PRD.md"
phases_dir: "documents/Phases"
scope_mode: "mvp-only" # mvp-only | mvp-plus-next | full
counts:
  total_phases: 0
  completed_phases: 0
  parallel_waves: 0
  open_questions: 0
blocking_questions: []
---

# 00. Implementation Phases Master Index — <Product Name>

> **Purpose:** Single source of truth for directing AI coding agents through the phased implementation of **<Product Name>**. Every phase is a small, self-contained, verifiable unit of work derived strictly from `<upstream_tech_prd>`.

---

# 1. Global Strict Rules for All Executing Agents

1. **Never skip dependencies:** Before starting `PH-XX`, verify every phase listed in its `depends_on` has `status: completed` in both its frontmatter and the Master Phase Tracker below.
2. **One phase per agent session:** An executing agent works on **exactly one** phase file at a time, staying strictly inside that phase's `owns_paths` and never editing its `forbidden_paths`.
3. **Parallel execution safety:** Multiple AI agents may run concurrently **only** on phases in the **same `parallel_wave`** whose upstream waves are 100% `completed`. Phases in the same wave have disjoint `owns_paths`.
4. **Tech PRD is law:** No unlisted libraries, no unapproved contract/schema changes, no cross-service imports, no shared datastores. Raise `Q-Txx` and set `status: blocked` if a conflict is discovered.
5. **How to mark a phase complete:** Follow **§8 Strict Phase Completion Protocol** inside the phase file (all §7.2 commands exit 0 → tick §6 & §7.3 boxes → fill §9 evidence → set phase frontmatter `status: completed` → update the Master Phase Tracker table in this file).

---

# 2. Master Phase Tracker

| Phase ID | File | Wave | Depends On | Primary Scope (SVC / Area) | Est. Files | Status | Completed At | Evidence Commit |
|---|---|---|---|---|---:|---|---|---|
| `PH-01` | [01-repo-foundation.md](./01-repo-foundation.md) | 0 | `None` | Monorepo skeleton, tooling, CI gates | 18 | `pending` | — | — |

---

# 3. Dependency DAG & Parallel Execution Waves

```mermaid
flowchart TD
    PH01["PH-01: 01-repo-foundation"]
```

### Wave Execution Schedule
| Wave | Phases (Parallelisable) | Gate to Unlock Next Wave |
|---|---|---|
| Wave 0 | `PH-01` | `PH-01` `completed` + `make check` green |

---

# 4. Target Repository File Structure Overview

*(Summary aligned with Tech PRD §7.3 showing which phase owns each top-level directory.)*

```text
<repo-root>/
├── <dir-1>/        # Owned by PH-01
└── <dir-2>/        # Owned by PH-02
```

---

# 5. Full Traceability Matrix (Tech PRD → Phases)

Every in-scope Tech PRD & Non-Tech PRD artifact is mapped to its implementing phase(s):

| Tech / PRD ID | Type | Implementing Phase(s) | Verification Layer |
|---|---|---|---|
| `SVC-001` | Service | `PH-xx` | Unit / Integration / Contract |

**Uncovered in-scope Tech PRD items:** None.

---

# 6. Planning Assumptions & Open Questions

| ID | Type | Description | Impact / Blocks | Owner | Status | Resolution |
|---|---|---|---|---|---|---|
| `ASM-P01` | assumption | `<Planning assumption>` | `<Scope>` | human | approved | `<Approved default>` |

---

# 7. Validation Checklist (Planner Gate — All 15 Must Pass Before `ready-for-execution`)

**Structure & Naming**
- [ ] Every phase file follows `NN-{word1}-{word2}.md` (contiguous `01..N`, strictly two kebab-case words)
- [ ] `00-phase-index.md` exists and matches all phase files 1-to-1 (`counts.total_phases`, filenames, waves, dependencies)
- [ ] Every phase file contains valid YAML frontmatter and all required sections (§0 through §9)

**Decomposition & Sizing**
- [ ] Dependency DAG is acyclic and topologically ordered (every `depends_on` exists and precedes the dependent phase)
- [ ] Phases in the same `parallel_wave` have strictly disjoint `owns_paths` (zero parallel agent file collisions)
- [ ] Every phase is small yet complete (cohesive deliverable, realistic file/LOC budget, leaves repo green)

**Coverage & Traceability**
- [ ] 100% of in-scope `SVC-xxx`, `DB-xxx`, `Entity`, `SM-xxx`, `FLW-xxx` from the Tech PRD are covered
- [ ] 100% of in-scope `API-xxx`, `EVT-xxx`, `PORT-xxx`, `INT-xxx`, `SEC-xxx` from the Tech PRD are covered
- [ ] 100% of in-scope `FR-xxx` (`must`/`should`), `BR-xxx`, `NFR-xxx`, `JRN-xxx` are covered with explicit test expectations
- [ ] Every `SVC-xxx` Completion Contract from Tech PRD §17.3 is instantiated in its implementing phase(s)

**Agent Execution Rules & Completion**
- [ ] Every phase includes §0 Strict Agent Operating Rules and explicit `owns_paths` / `forbidden_paths`
- [ ] Every phase includes §4 exact target file & directory structure tree aligned with Tech PRD §7.3
- [ ] Every phase includes §7 concrete verification commands & test naming rules and §8–§9 Strict Phase Completion Protocol + Evidence Log

**Hygiene & Alignment**
- [ ] Zero hidden placeholders (`TBD`, `TODO`, `???`, `<…>`, `<...>`) outside §9 evidence placeholders
- [ ] Zero silent product/architectural inventions; all user planning questions resolved or logged as `Q-Pxx` / `ASM-Pxx`
