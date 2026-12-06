---
name: detailed-phases
description: >-
  Orchestrates a multi-agent workflow (phases-orchestrator, phases-architect,
  phases-interviewer, phases-drafter, phases-validator) to turn a Detailed Technical PRD
  created by detailed-tech-prd (documents/PRD-Tech/<product-slug>-Tech-PRD.md) into small,
  complete, AI-agent-executable implementation phase PRDs inside documents/Phases/
  (00-phase-index.md plus 01-{two-words}.md, 02-{two-words}.md, ...). Clarifies all scope,
  sizing, and sequencing questions with the user before drafting, embeds strict agent
  operating rules, exact file structures, and completion protocols in every phase, and loops
  through automated + semantic validation until all 15 checklist items pass or an explicit
  impasse is reached. Use whenever the user wants to break a Tech PRD into executable AI
  agent implementation phases.
---

# Detailed Implementation Phases Orchestration

Turn a Detailed Technical PRD created by [detailed-tech-prd](../detailed-tech-prd/SKILL.md) (`documents/PRD-Tech/<product-slug>-Tech-PRD.md`) into a complete, validated suite of small-yet-complete **Implementation Phase PRDs** stored in `documents/Phases/` (`00-phase-index.md` plus `01-{word1}-{word2}.md`, `02-{word1}-{word2}.md`, ...), strictly conforming to `documents/Phases/Phase-Template.md` and `documents/Phases/Phase-Index-Template.md`.

## Agents in This Orchestration

Read the agent specifications under `.agents/agents/` as needed:
- **Orchestrator:** [phases-orchestrator.md](../../agents/phases-orchestrator.md) — ingests the Tech PRD + upstream Non-Tech PRD, manages the Phase Plan Ledger, coordinates Architect → Interview → Draft → Validate, enforces impasse rules, and sets final execution readiness.
- **Architect:** [phases-architect.md](../../agents/phases-architect.md) — decomposes the Tech PRD into small, complete, dependency-ordered, parallel-safe phases named `NN-{word1}-{word2}.md` with 100% Tech/PRD ID coverage.
- **Interviewer:** [phases-interviewer.md](../../agents/phases-interviewer.md) — presents the proposed Phase Blueprint and clears all scope, sizing, output-folder, sequencing, and ambiguity questions with the user before drafting.
- **Drafter:** [phases-drafter.md](../../agents/phases-drafter.md) — authors and revises `00-phase-index.md` and every `NN-{word1}-{word2}.md` strictly from `Phase-Template.md` and `Phase-Index-Template.md`.
- **Validator:** [phases-validator.md](../../agents/phases-validator.md) — independently runs `scripts/validate_phases.py` + semantic audit of all 15 checklist items and the Agent-Execution-Readiness Gate.

## Supporting References & Scripts

- [phase-decomposition-guide.md](./references/phase-decomposition-guide.md) — phase sizing heuristics, strict `NN-{two-words}.md` naming rules, parallel wave path-disjointness rules, interview playbook, and impasse criteria.
- [phase-validation-rules.md](./references/phase-validation-rules.md) — exact rubric for all 15 Phase Validation Checklist items and the Agent-Execution-Readiness Gate.
- [validate_phases.py](./scripts/validate_phases.py) — deterministic Python 3 (stdlib-only) validator for naming, DAG acyclicity, wave path disjointness, section completeness, hygiene, and Tech PRD ID coverage.

## Execution Workflow

### Step 0: Upstream Tech PRD & Non-Tech PRD Intake
1. Identify the input Tech PRD in `documents/PRD-Tech/<product-slug>-Tech-PRD.md` (created via `detailed-tech-prd`).
   - If the user did not specify a file, list `documents/PRD-Tech/` (excluding `PRD-Tech-template.md`) and ask which Tech PRD to use (or confirm if only one exists).
2. Read the entire input Tech PRD, its linked upstream Non-Tech PRD (`upstream.prd_file`), `documents/Phases/Phase-Template.md`, and `documents/Phases/Phase-Index-Template.md`.
3. Check Tech PRD readiness (`status: ready-for-next-stage`, `decision_register.undecided: 0`, `handoff.blocking_questions: []`). If `needs-input` or blockers exist, surface them immediately and confirm how to proceed.
4. Extract the full **Coverage Inventory** (`SVC-`, `DB-`, `Entity`, `SM-`, `FLW-`, `API-`, `EVT-`, `PORT-`, `INT-`, `SEC-`, `FR-`, `BR-`, `NFR-`, `EC-`, `JRN-`, §6 stack, §7.3 repo tree, §17.3 Completion Contracts, §18–§19 commands, §22 build-order hints).
5. Never overwrite `Phase-Template.md`, `Phase-Index-Template.md`, or the upstream PRDs without explicit user request.

### Step 1: Phase Decomposition Blueprint & User Clarification (`phases-architect` + `phases-interviewer`)
Follow [phases-architect.md](../../agents/phases-architect.md), [phases-interviewer.md](../../agents/phases-interviewer.md), and [phase-decomposition-guide.md](./references/phase-decomposition-guide.md):
1. Build a concrete **Phase Decomposition Blueprint** (`01-{word1}-{word2}.md` through `NN-{word1}-{word2}.md`) with waves, dependencies, `owns_paths`, Tech/PRD coverage, and estimated file counts.
2. Present the Blueprint to the user and ask **2–5 focused clarifying questions** (with options, tradeoffs, and recommendations) to lock:
   - Scope boundary (`mvp-only` vs `mvp-plus-next` vs `full`)
   - Phase granularity (balanced per-service/vertical slices vs finer splits)
   - Target output folder (`documents/Phases/` flat vs `documents/Phases/<product-slug>/`)
   - Execution mode (parallel-safe waves vs sequential)
   - Any Tech PRD ambiguities or blueprint renames/splits
3. Lock confirmed answers into the **Phase Plan Ledger** (refining via `phases-architect` if the user requested changes).

### Step 2: Draft Phase PRDs (`phases-drafter`)
Invoke `phases-drafter` (or execute the `phases-drafter` role directly):
1. Write `00-phase-index.md` (`status: draft`) strictly following `documents/Phases/Phase-Index-Template.md`.
2. Write every `NN-{word1}-{word2}.md` (`status: pending`) strictly following `documents/Phases/Phase-Template.md` (§0 through §9), embedding:
   - §0 Strict Agent Operating Rules
   - §4 Exact target file & directory structure tree + `owns_paths` / `forbidden_paths`
   - §5 Concrete implementation specs & worked examples
   - §6 Ordered atomic subtasks (`T-01`..`T-NN`)
   - §7 Executable verification commands, test naming rules & §17.3 Completion Contract
   - §8 Strict Phase Completion Protocol (how to mark complete or blocked) + §9 Evidence Log
3. Keep `00-phase-index.md` §7 validation checkboxes unticked (`- [ ]`) until validated.

### Step 3: Independent Validation & Execution-Readiness Gate (`phases-validator`)
Run the automated mechanical & Tech PRD coverage validator (if `phases-validator` runs in a read-only subagent without shell execution, run it yourself and pass the full output to `phases-validator`):
```bash
python3 .agents/skills/detailed-phases/scripts/validate_phases.py "<path-to-phases-dir>" --tech-prd "documents/PRD-Tech/<product-slug>-Tech-PRD.md" --prd "documents/PRD-Non-Tech/<product-slug>-PRD.md"
```
Then invoke `phases-validator` to perform:
1. Full semantic audit of all **15 items** using [phase-validation-rules.md](./references/phase-validation-rules.md).
2. **Agent-Execution-Readiness Gate** audit.
3. Return a structured Pass/Fail Audit Report splitting findings into:
   - **Actionable Drafter Fixes** (formatting, counts, missing commands/trees/sections/placeholders)
   - **Decomposition / Sizing Fixes** (oversized phase, wave path overlap, DAG cycle, uncovered Tech IDs)
   - **Missing User Decisions** (requires human scope/sequencing input)

### Step 4: Closed-Loop Refinement (Until Pass or Impasse)
- **If Drafter Fixes exist:** Have `phases-drafter` fix them immediately and re-run Step 3.
- **If Decomposition Fixes exist:** Have `phases-architect` re-slice/update the Ledger, revise via `phases-drafter`, and re-run Step 3.
- **If Missing User Decisions exist:** Check Impasse Criteria in [phase-decomposition-guide.md](./references/phase-decomposition-guide.md):
  - **Not at impasse:** Ask 2–4 targeted questions via `phases-interviewer`, lock answers, revise via `phases-drafter`, and re-run Step 3.
  - **Impasse reached:** Log reversible defaults as `ASM-Pxx` and blocking unknowns as `Q-Pxx` in `00-phase-index.md` §6 + frontmatter `blocking_questions`, clean up mechanical issues, tick ONLY passing boxes in §7, set `status: needs-input`, and exit.

### Step 5: Finalize & Report
- **When all 15/15 checklist items AND the Agent-Execution-Readiness Gate pass:**
  - Tick every checkbox `[x]` in `00-phase-index.md` §7.
  - Confirm `counts.open_questions: 0` and `blocking_questions: []`.
  - Set `00-phase-index.md` frontmatter `status: ready-for-execution` (keeping individual phase files `status: pending`).
  - Re-run `validate_phases.py` once to confirm 0 errors.
- **Reply to the user** with:
  1. Clickable link to `00-phase-index.md` and every generated `NN-{word1}-{word2}.md` phase file.
  2. Final status (`ready-for-execution` or `needs-input`) and checklist score (`15/15` or `X/15`).
  3. Summary of total phases, parallel waves, and exact instructions for directing the first coding agent to `01-...md`.
