---
name: phases-checklist-validator
description: >-
  Audits any generated Implementation Phase PRDs in documents/Phases/ (00-phase-index.md
  plus 01-{two-words}.md, 02-..., ...) against all 15 items in the Phase Validation
  Checklist and cross-checks 100% coverage against the upstream Tech PRD in
  documents/PRD-Tech/. Runs the automated validate_phases.py script plus a semantic review
  and Agent-Execution-Readiness Gate, returning a structured Pass/Fail Audit Report
  splitting drafter fixes, decomposition/sizing fixes, and missing user decisions. Use when
  validating, reviewing, or gating implementation phases before directing coding agents to
  execute them.
---

# Phases Checklist Validator

Audit any generated Implementation Phases directory under `documents/Phases/` against all 15 checkboxes in `00-phase-index.md` §7 (`Validation Checklist`) and its upstream Tech PRD in `documents/PRD-Tech/`.

## Procedure

1. **Read the validator protocol and rubric:**
   - Agent spec: [phases-validator.md](../../agents/phases-validator.md)
   - Detailed rules: [phase-validation-rules.md](../detailed-phases/references/phase-validation-rules.md)

2. **Run the automated mechanical & coverage validator:**
   ```bash
   python3 .agents/skills/detailed-phases/scripts/validate_phases.py "<path-to-phases-dir>" --tech-prd "<path-to-tech-prd.md>" --prd "<path-to-non-tech-prd.md>"
   ```

3. **Run the semantic audit AND Agent-Execution-Readiness Gate:**
   Read `00-phase-index.md` and every `NN-{word1}-{word2}.md` phase file (cross-referencing the Tech PRD and Non-Tech PRD) to verify:
   - Strict `NN-{word1}-{word2}.md` naming, contiguous numbering, and 1-to-1 sync with `00-phase-index.md`.
   - Acyclic topological dependency DAG and strictly disjoint `owns_paths` across phases sharing a `parallel_wave`.
   - Small-yet-complete phase sizing (realistic file/LOC budget, zero mega-phases, zero mid-invariant splits).
   - 100% coverage of in-scope Tech PRD (`SVC-`, `DB-`, `Entity`, `SM-`, `FLW-`, `API-`, `EVT-`, `PORT-`, `INT-`, `SEC-`) and Non-Tech PRD (`FR-`, `BR-`, `NFR-`, `JRN-`) IDs, plus instantiated §17.3 Completion Contracts.
   - Presence of §0 Strict Operating Rules, §4 exact target file/directory structure tree, §7 executable verification commands, and §8–§9 Strict Phase Completion Protocol + Evidence Log in every phase.
   - Zero hidden placeholders outside §9 and zero silent architectural/product inventions.

4. **Return the Audit Report:**
   - Report exact checklist score (`X / 15`), `PASS` / `FAIL` per checklist item, AND **Agent-Execution-Readiness Verdict** (`PASS` / `FAIL`).
   - Separate findings into:
     - **Actionable Drafter Fixes** (can be fixed without re-slicing or user input)
     - **Decomposition / Sizing Fixes** (oversized phases, wave path collisions, DAG errors, uncovered Tech IDs → `phases-architect`)
     - **Missing User Decisions** (must be cleared via `phases-interviewer` or logged as `Q-Pxx` / `ASM-Pxx` if at impasse)
   - Authorize setting `00-phase-index.md` `status: ready-for-execution` and ticking all 15 boxes in §7 **only** when score is `15 / 15`, `blocking_questions` is empty, AND Agent-Execution-Readiness Verdict is `PASS`.
