# Agents & Skills Orchestration (`.agents/`)

This folder contains the workspace skills and multi-agent orchestration specifications for turning a raw idea into structured non-technical and technical product engineering documents.

---

## 1. Detailed Non-Technical PRD Pipeline

- **Template:** `documents/PRD-Non-Tech/PRD-Template.md`
- **Output Folder:** `documents/PRD-Non-Tech/<product-slug>-PRD.md`
- **Primary Entry Skill:** `.agents/skills/detailed-prd/SKILL.md`
- **Standalone Validator Skill:** `.agents/skills/prd-checklist-validator/SKILL.md`

### Orchestration Flow

```mermaid
flowchart TD
    U[User Raw Idea] --> O[prd-orchestrator]
    O --> I[prd-interviewer: Multi-Round Q&A]
    I -->|Decision Ledger| D[prd-drafter: Drafts from PRD-Template.md]
    D -->|documents/PRD-Non-Tech/slug-PRD.md| V[prd-validator: validate_prd.py + Semantic Audit]
    V -->|11/11 Pass| DONE[Set status: ready-for-next-stage]
    V -->|Drafting / Jargon / Count Gaps| D
    V -->|Missing User Decisions| IMP{Impasse Reached?}
    IMP -->|No| I
    IMP -->|Yes: Log Q-xxx / ASM-xxx| NEEDS[Set status: needs-input + blocking_questions]
```

---

## 2. Detailed Technical PRD Pipeline (Non-Tech PRD → Tech PRD)

- **Input:** Non-Tech PRD produced by `detailed-prd` (`documents/PRD-Non-Tech/<product-slug>-PRD.md`)
- **Template:** `documents/PRD-Tech/PRD-Tech-template.md`
- **Output Folder:** `documents/PRD-Tech/<product-slug>-Tech-PRD.md`
- **Primary Entry Skill:** `.agents/skills/detailed-tech-prd/SKILL.md`
- **Standalone Validator Skill:** `.agents/skills/tech-prd-checklist-validator/SKILL.md`

### Orchestration Flow

```mermaid
flowchart TD
    NPRD[Non-Tech PRD from detailed-prd] --> TO[tech-prd-orchestrator]
    TO --> TR[tech-prd-researcher: Web Search + Tradeoff Briefs]
    TR -->|Options & Tradeoffs| TI[tech-prd-interviewer: 5-Round Tech Decision Q&A]
    TI -->|Tech Decision Ledger| TD[tech-prd-drafter: Drafts from PRD-Tech-template.md]
    TD -->|documents/PRD-Tech/slug-Tech-PRD.md| TV[tech-prd-validator: validate_tech_prd.py + Semantic Audit]
    TV -->|19/19 Pass + Planner-Ready| TDONE[Set status: ready-for-next-stage]
    TV -->|Drafting / Count / Traceability Gaps| TD
    TV -->|Unpinned Versions / API / ToS Gaps| TR
    TV -->|Missing Tech Decisions| TIMP{Impasse Reached?}
    TIMP -->|No| TI
    TIMP -->|Yes: Log Q-Txx / ASM-Txx| TNEEDS[Set status: needs-input + blocking_questions]
```

---

## 3. Implementation Phases Pipeline (Tech PRD → Agent Execution Phases)

- **Input:** Validated Tech PRD produced by `detailed-tech-prd` (`documents/PRD-Tech/<product-slug>-Tech-PRD.md`) + its upstream Non-Tech PRD
- **Templates:** `documents/Phases/Phase-Template.md` and `documents/Phases/Phase-Index-Template.md`
- **Output Folder:** `documents/Phases/` (`00-phase-index.md` + `01-{word1}-{word2}.md`, `02-{word1}-{word2}.md`, ...)
- **Primary Entry Skill:** `.agents/skills/detailed-phases/SKILL.md`
- **Standalone Validator Skill:** `.agents/skills/phases-checklist-validator/SKILL.md`

### Orchestration Flow

```mermaid
flowchart TD
    TPRD[Tech PRD from detailed-tech-prd] --> PO[phases-orchestrator]
    PO --> PA[phases-architect: Decompose Small Complete Phases + Waves]
    PA -->|Blueprint & Open Questions| PI[phases-interviewer: User Scope & Blueprint Sign-Off]
    PI -->|Phase Plan Ledger| PD[phases-drafter: Drafts 00-phase-index + NN-two-words.md]
    PD -->|documents/Phases/| PV[phases-validator: validate_phases.py + Semantic Audit]
    PV -->|15/15 Pass + Execution-Ready| PDONE[Set status: ready-for-execution]
    PV -->|Formatting / Tree / Command Gaps| PD
    PV -->|Oversized / Wave Overlap / Coverage Gaps| PA
    PV -->|Missing User Scope Decisions| PIMP{Impasse Reached?}
    PIMP -->|No| PI
    PIMP -->|Yes: Log Q-Pxx / ASM-Pxx| PNEEDS[Set status: needs-input + blocking_questions]
```

---

## 4. Phase Execution Pipeline (Phase PRD → Verified Clean Code)

- **Input:** A single Implementation Phase PRD produced by `detailed-phases` (`documents/Phases/.../NN-{word1}-{word2}.md`) + sibling `00-phase-index.md` + §3 targeted Tech/Non-Tech PRD sections
- **Primary Entry Skill:** `.agents/skills/execute-phase/SKILL.md`
- **Standalone QC Skill:** `.agents/skills/phase-qc-verifier/SKILL.md`
- **Git Policy:** Never auto-commits — leaves verified changes uncommitted in the working tree (`evidence_commit: local-verified`) for user review and commit.

### Orchestration Flow (Option A: Parallel Start + Sync Gate + Human Escalation)

```mermaid
flowchart TD
    PH[User shares NN-two-words.md] --> PLAN[Stage 1: Plan Mode Intake & Execution Plan]
    PLAN -->|User Approves| EO[phase-exec-orchestrator: status in_progress]
    EO --> DEV[phase-developer: Production files]
    EO --> TST[phase-tester: tests/ & fakes]
    EO --> QCP[phase-qc: Pre-Gate Matrix & Static Readiness]
    DEV -->|Dev Handoff| SYNC[Sync Gate: verify_phase_completion.py]
    TST -->|Tester Handoff| SYNC
    QCP -->|Pre-Gate Matrix| SYNC
    SYNC --> QC[phase-qc: Full 12-Point QC + §7.2 Commands + Code Review]
    QC -->|12/12 PASS| DONE[Stage 4: §8 Completion Protocol — Uncommitted for User]
    QC -->|BLOCKED / Repeat Failure / Round 3| ESC[PAUSE: Explain Issue & Options to User]
    ESC -->|User Decision Locked| EO
    QC -->|FAIL Round < 3| FIX[Parallel Targeted Fixes: Dev / Tester]
    FIX --> SYNC
```

---

## Agents (`.agents/agents/`)

| Agent | Pipeline | Role | Responsibility |
|---|---|---|---|
| `prd-orchestrator.md` | Non-Tech PRD | Pipeline Conductor | Preserves raw idea verbatim, coordinates the Interview → Draft → Validate loop, enforces impasse criteria, and sets final frontmatter status. |
| `prd-interviewer.md` | Non-Tech PRD | Discovery Interviewer | Asks focused batches of 3–6 plain-language questions across 4 discovery rounds plus validator-driven gap-closing rounds. |
| `prd-drafter.md` | Non-Tech PRD | Non-Tech PRD Author | Writes and revises `documents/PRD-Non-Tech/<product-slug>-PRD.md` strictly following `PRD-Template.md` with zero technical jargon. |
| `prd-validator.md` | Non-Tech PRD | Checklist Gatekeeper | Runs `scripts/validate_prd.py` plus a strict semantic audit of all 11 items in §15 Validation Checklist and the Architect-Readiness Gate. |
| `tech-prd-orchestrator.md` | Tech PRD | Tech Pipeline Conductor | Ingests a `detailed-prd` Non-Tech PRD, manages the Tech Decision Ledger (`DEC-001`–`DEC-030`), coordinates Research → Interview → Draft → Validate, and enforces impasse/handoff rules. |
| `tech-prd-researcher.md` | Tech PRD | Tradeoff & Web Researcher | Uses web search (`search_web`) to research options, tradeoffs, latest pinned versions, licences, AI/LLM specs, and API/ToS constraints into concise Tradeoff Briefs. |
| `tech-prd-interviewer.md` | Tech PRD | Tech Decision Interviewer | Runs 5 focused rounds (3–5 decisions/round) presenting researched options, tradeoffs, and recommendations so the user finalizes every tech decision. |
| `tech-prd-drafter.md` | Tech PRD | Tech PRD Author | Writes and revises `documents/PRD-Tech/<product-slug>-Tech-PRD.md` strictly following `PRD-Tech-template.md` with pinned versions, contracts, flows, and §20 traceability. |
| `tech-prd-validator.md` | Tech PRD | Tech Checklist Gatekeeper | Runs `scripts/validate_tech_prd.py` plus a strict semantic audit of all 19 items in §23 Validation Checklist, upstream PRD traceability, and the Planner-Readiness Gate. |
| `phases-orchestrator.md` | Impl. Phases | Phases Pipeline Conductor | Ingests a `detailed-tech-prd` Tech PRD + Non-Tech PRD, manages the Phase Plan Ledger, coordinates Architect → Interview → Draft → Validate, and enforces impasse/readiness rules. |
| `phases-architect.md` | Impl. Phases | Decomposition & Sizing Architect | Decomposes the Tech PRD into small-yet-complete, parallel-safe `NN-{word1}-{word2}.md` phases with disjoint `owns_paths` per wave and 100% Tech/PRD coverage. |
| `phases-interviewer.md` | Impl. Phases | Phase Clarification Interviewer | Presents the proposed Phase Blueprint and clears scope, granularity, output-folder, sequencing, and ambiguity questions with the user before drafting. |
| `phases-drafter.md` | Impl. Phases | Phase PRD Author | Writes and revises `00-phase-index.md` and every `NN-{word1}-{word2}.md` strictly following `Phase-Template.md` with strict operating rules, file trees, verification gates, and completion protocol. |
| `phases-validator.md` | Impl. Phases | Phases Checklist Gatekeeper | Runs `scripts/validate_phases.py` plus a strict semantic audit of all 15 Phase Validation Checklist items, Tech PRD coverage, and the Agent-Execution-Readiness Gate. |
| `phase-exec-orchestrator.md` | Phase Execution | Engineering Lead & Conductor | Runs Plan Mode intake & prerequisite checks, partitions disjoint Developer/Tester files, coordinates parallel Dev + Tester + QC, enforces Anti-Hallucination & Human-Escalation Protocol, and executes §8 completion without auto-committing. |
| `phase-developer.md` | Phase Execution | Phase Developer | Implements production code, schemas/migrations, contracts, `.env.example`, and `SPEC.md` strictly inside assigned `developer_files` (`owns_paths` excluding `tests/`). |
| `phase-tester.md` | Phase Execution | Phase Tester (SDET) | Authors spec-driven unit, integration, contract, and security tests (`test_<PRD_ID>_<behaviour>`) and fakes in parallel strictly inside assigned `tester_files` (`tests/**`). |
| `phase-qc.md` | Phase Execution | Independent QC & Code Reviewer | Strictly read-only auditor running `verify_phase_completion.py`, all §7.2 verification commands, 12-point spec/boundary/security checks, and code readability / dead-code hygiene review. |

---

## Skills (`.agents/skills/`)

| Skill | Purpose |
|---|---|
| `detailed-prd` | Full multi-agent orchestration from raw idea to validated non-tech PRD stored in `documents/PRD-Non-Tech/`. Includes `references/interview-playbook.md`, `references/validation-rules.md`, and `scripts/validate_prd.py`. |
| `prd-checklist-validator` | Standalone audit skill to validate any PRD in `documents/PRD-Non-Tech/` against all 11 checklist items in §15. |
| `detailed-tech-prd` | Full multi-agent orchestration from a `detailed-prd` Non-Tech PRD to a validated, implementation-ready Tech PRD stored in `documents/PRD-Tech/`. Includes web-researched tradeoff questioning, `references/tech-interview-playbook.md`, `references/tech-validation-rules.md`, and `scripts/validate_tech_prd.py`. |
| `tech-prd-checklist-validator` | Standalone audit skill to validate any Tech PRD in `documents/PRD-Tech/` against all 19 checklist items in §23 and upstream Non-Tech PRD traceability. |
| `detailed-phases` | Full multi-agent orchestration from a `detailed-tech-prd` Tech PRD to small-yet-complete AI-agent-executable implementation phases in `documents/Phases/` (`00-phase-index.md` + `01-{two-words}.md`, ...). Includes `references/phase-decomposition-guide.md`, `references/phase-validation-rules.md`, and `scripts/validate_phases.py`. |
| `phases-checklist-validator` | Standalone audit skill to validate any generated phases directory in `documents/Phases/` against all 15 checklist items, wave path disjointness, and upstream Tech PRD coverage. |
| `execute-phase` | Full Plan → Parallel Dev + Tester + QC → Bounded Fix Loop (max 3 rounds) → §8 Completion orchestration for executing a single `NN-{word1}-{word2}.md` phase PRD. Includes `references/execution-protocol.md`, `references/qc-rubric.md`, and `scripts/verify_phase_completion.py`. |
| `phase-qc-verifier` | Standalone read-only QC audit & code-readability review skill to verify any implemented phase against the 12-point QC Rubric, §7.2 commands, and `verify_phase_completion.py`. |
| `idea-to-prd` | Existing lightweight PRD skill (with competitor research). |
| `idea-to-architecture` | Downstream system architecture skill. |
| `microservice-breakdown` | Downstream service & feature breakdown skill. |
