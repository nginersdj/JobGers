---
name: detailed-prd
description: >-
  Orchestrates a multi-agent workflow (prd-orchestrator, prd-interviewer, prd-drafter,
  prd-validator) to turn a raw product or feature idea into a detailed, non-technical PRD
  strictly following documents/PRD-Non-Tech/PRD-Template.md and saved inside
  documents/PRD-Non-Tech/. Conducts multi-round questioning with the user and loops
  through automated + semantic validation until all 11 checklist items in §15 pass or
  an explicit impasse is reached. Use whenever the user wants a detailed non-tech PRD
  from a raw idea using the PRD-Template.md format.
---

# Detailed Non-Technical PRD Orchestration

Turn a raw user idea into a complete, validated, non-technical PRD stored in `documents/PRD-Non-Tech/<product-slug>-PRD.md`, strictly conforming to `documents/PRD-Non-Tech/PRD-Template.md`.

## Agents in This Orchestration

Read the agent specifications under `.agents/agents/` as needed:
- **Orchestrator:** [prd-orchestrator.md](../../agents/prd-orchestrator.md) — manages state, loop termination, and impasse handling.
- **Interviewer:** [prd-interviewer.md](../../agents/prd-interviewer.md) — runs batched multi-round user discovery and gap-closing questions.
- **Drafter:** [prd-drafter.md](../../agents/prd-drafter.md) — authors and revises the PRD strictly from `documents/PRD-Non-Tech/PRD-Template.md`.
- **Validator:** [prd-validator.md](../../agents/prd-validator.md) — independently runs `scripts/validate_prd.py` + semantic audit of all 11 items in §15.

## Supporting References & Scripts

- [interview-playbook.md](./references/interview-playbook.md) — progressive question bank mapped to §1–§13 and impasse rules.
- [validation-rules.md](./references/validation-rules.md) — exact rubric for §15 checklist items and forbidden technical jargon list.
- [validate_prd.py](./scripts/validate_prd.py) — deterministic Python validator for mechanical checks.

## Execution Workflow

### Step 0: Intake (Preserve Raw Idea Verbatim)
1. Capture the user's raw idea **verbatim** (do not edit, rephrase, or fix typos). This exact text goes into §1.1.
2. Read `documents/PRD-Non-Tech/PRD-Template.md`.
3. Derive a clean lowercase kebab-case filename: `documents/PRD-Non-Tech/<product-slug>-PRD.md`.
4. Never modify `documents/PRD-Non-Tech/PRD-Template.md`.

### Step 1: Multi-Round Discovery Interview
Follow [prd-interviewer.md](../../agents/prd-interviewer.md) and [interview-playbook.md](./references/interview-playbook.md):
- Ask **3–6 focused, plain-language questions per round** (never dump all 15 sections at once).
- Offer concrete guesses/defaults where helpful so the user can confirm quickly.
- Skip anything the user already answered.
- Progress through 4 discovery rounds covering:
  1. **Foundation:** problem, personas (`PER-`), current workaround, why now, goals (`G-`), success metrics (`MET-`), non-goals.
  2. **Scope & Journeys:** MVP/Next/Later slices, user journeys (`JRN-`) with unhappy paths, roles & permissions (§2.2).
  3. **Capabilities & Rules:** functional requirements (`FR-`) with inputs/outputs/error states, business rules (`BR-`) with worked examples, communications (`COM-`).
  4. **Quality, Edge Cases & Ops:** quality expectations (`NFR-001`–`NFR-008` with measurable targets), edge cases (`EC-`), day-to-day admin/support (§10), dependencies/assumptions/risks (`DEP-`, `ASM-`, `RISK-`), glossary (§13).
- After each round, briefly confirm what is locked in before asking the next round.

### Step 2: Draft the PRD (`prd-drafter`)
Either invoke a dedicated `prd-drafter` subagent (defined from `.agents/agents/prd-drafter.md` with write tools enabled) or execute the `prd-drafter` role directly:
1. Populate every section (§1–§15) of `documents/PRD-Non-Tech/PRD-Template.md`.
2. Write the file to `documents/PRD-Non-Tech/<product-slug>-PRD.md` with `status: draft`.
3. Fill exact `handoff.counts` in YAML frontmatter and build §14 Traceability summary.
4. Keep §15 checkboxes unticked (`- [ ]`) until validated.

### Step 3: Independent Validation & Architect-Readiness Gate (`prd-validator`)
Run the automated check (if `prd-validator` runs in a read-only subagent without shell execution, the orchestrator runs it and passes the output to `prd-validator`):
```bash
python3 .agents/skills/detailed-prd/scripts/validate_prd.py "documents/PRD-Non-Tech/<product-slug>-PRD.md"
```
Then invoke `prd-validator` (defined from `.agents/agents/prd-validator.md`) to perform:
1. A full semantic audit of all 11 items in §15 using [validation-rules.md](./references/validation-rules.md).
2. The mandatory **Architect-Readiness Gate** (platform/OS/install/updates, AI/external processing vs. privacy, external providers & check rules, third-party ToS/blocking risks vs. metrics, cap overflow & limit scope, concrete matching/missing-field rules, input-to-output completeness & post-import editing, BR exception-to-FR coverage, entity lifecycle & out-of-order transitions, single-priority FR alignment, backup/restore, boundary consistency, and realistic NFRs/metrics).
3. Produce a structured Pass/Fail Audit Report splitting gaps into:
   - **Drafter Fixes** (structural, count, cross-reference, internal-consistency, or jargon issues)
   - **User Questions** (missing product/architecture decisions or measurable targets)

### Step 4: Closed-Loop Refinement (Until Pass or Impasse)
- **If Drafter Fixes exist:** Have `prd-drafter` fix them immediately and re-run Step 3.
- **If User Questions exist:** Check Impasse Criteria in [interview-playbook.md](./references/interview-playbook.md):
  - **Not at impasse:** Ask the user a focused batch of 2–5 gap-closing questions, record their answers, update via `prd-drafter`, and re-run Step 3.
  - **Impasse reached:** (User says "don't know / skip / stop", or the same blocking question remains unanswered after 2 follow-up rounds):
    1. Log every unresolved decision as `Q-xxx` in §12 (`Status: open`, `Owner: human`, explicit `Blocks (IDs)`) or as an approved default `ASM-xxx` in §11.
    2. List all blocking `Q-xxx` IDs in frontmatter `handoff.blocking_questions`.
    3. Clean up all mechanical/structural items via `prd-drafter` and re-run `validate_prd.py`.
    4. Set frontmatter `status: needs-input`, tick ONLY the §15 checklist items that genuinely pass, and exit the loop.

### Step 5: Finalize & Report
- **When all 11/11 checklist items AND the Architect-Readiness Gate pass:**
  - Tick every checkbox `[x]` in §15.
  - Set frontmatter `status: ready-for-next-stage` and `handoff.blocking_questions: []`.
  - Re-run `validate_prd.py` once to confirm 0 errors.
- **Reply to the user** with:
  1. Clickable link to `documents/PRD-Non-Tech/<product-slug>-PRD.md`.
  2. Final status (`ready-for-next-stage` or `needs-input`) and checklist score (`11/11` or `X/11`).
  3. If `needs-input`, list the exact `Q-xxx` blockers causing the impasse so the user knows what is needed to unlock handoff to `architect`.
