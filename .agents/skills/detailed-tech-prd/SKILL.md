---
name: detailed-tech-prd
description: >-
  Orchestrates a multi-agent workflow (tech-prd-orchestrator, tech-prd-researcher,
  tech-prd-interviewer, tech-prd-drafter, tech-prd-validator) to turn a non-technical PRD
  created by the detailed-prd skill (documents/PRD-Non-Tech/<product-slug>-PRD.md) into a
  detailed, implementation-ready technical PRD strictly following
  documents/PRD-Tech/PRD-Tech-template.md and saved inside documents/PRD-Tech/. Conducts
  web-researched multi-round questioning with concrete options and tradeoffs to finalize
  every technical decision (DEC-001 through DEC-030), then loops through automated +
  semantic validation until all 19 items in §23 pass or an explicit impasse is reached.
  Use whenever the user wants a detailed tech PRD or wants to finalize technical decisions
  from a non-tech PRD.
---

# Detailed Technical PRD Orchestration

Turn a non-technical PRD created by [detailed-prd](../detailed-prd/SKILL.md) (`documents/PRD-Non-Tech/<product-slug>-PRD.md`) into a complete, validated, implementation-ready Technical PRD stored in `documents/PRD-Tech/<product-slug>-Tech-PRD.md`, strictly conforming to `documents/PRD-Tech/PRD-Tech-template.md`.

## Agents in This Orchestration

Read the agent specifications under `.agents/agents/` as needed:
- **Orchestrator:** [tech-prd-orchestrator.md](../../agents/tech-prd-orchestrator.md) — ingests the upstream Non-Tech PRD, manages the Tech Decision Ledger, coordinates the Research → Interview → Draft → Validate loop, enforces impasse criteria, and sets final frontmatter status.
- **Researcher:** [tech-prd-researcher.md](../../agents/tech-prd-researcher.md) — researches technical options, tradeoffs, latest stable pinned versions, licences, API limits, and ToS constraints using web search (`search_web`) as needed.
- **Interviewer:** [tech-prd-interviewer.md](../../agents/tech-prd-interviewer.md) — runs 5 focused rounds of technical decision questions (3–5 decisions/round), presenting researched options, tradeoffs, and a clear recommendation so the user finalizes every tech decision.
- **Drafter:** [tech-prd-drafter.md](../../agents/tech-prd-drafter.md) — authors and revises `documents/PRD-Tech/<product-slug>-Tech-PRD.md` strictly from `documents/PRD-Tech/PRD-Tech-template.md`.
- **Validator:** [tech-prd-validator.md](../../agents/tech-prd-validator.md) — independently runs `scripts/validate_tech_prd.py` + semantic audit of all 19 items in §23, upstream PRD traceability, and the Planner-Readiness Gate.

## Supporting References & Scripts

- [tech-interview-playbook.md](./references/tech-interview-playbook.md) — 5-round technical decision question bank mapped to `DEC-001`–`DEC-030`, web-research triggers, tradeoff presentation format, and impasse rules.
- [tech-validation-rules.md](./references/tech-validation-rules.md) — exact rubric for all 19 §23 Validation Checklist items, cross-PRD traceability rules, and Planner-Readiness Gate checks.
- [validate_tech_prd.py](./scripts/validate_tech_prd.py) — deterministic Python 3 validator for mechanical checks and upstream Non-Tech PRD traceability.

## Execution Workflow

### Step 0: Upstream Non-Tech PRD Intake
1. Identify the input Non-Tech PRD in `documents/PRD-Non-Tech/<product-slug>-PRD.md` (created via `detailed-prd`).
   - If the user did not specify a file, list `documents/PRD-Non-Tech/` (excluding `PRD-Template.md`) and ask which PRD to use (or confirm if only one exists).
2. Read the entire input Non-Tech PRD and `documents/PRD-Tech/PRD-Tech-template.md`.
3. Extract `product_name`, `version`, `status`, `handoff.blocking_questions`, and every `PER-`, `G-`, `MET-`, `JRN-`, `FR-` (with priority), `BR-`, `COM-`, `NFR-`, `EC-`, `ASM-`, `RISK-`, `DEP-`, and `Q-`.
   - If the input PRD has `status: needs-input` or open `blocking_questions`, highlight them immediately and confirm how to handle them in §1.2 (never silently invent product answers—raise `Q-` and send back to the PRD).
4. Derive target path: `documents/PRD-Tech/<product-slug>-Tech-PRD.md`.
5. Never modify `documents/PRD-Tech/PRD-Tech-template.md` or the upstream Non-Tech PRD without explicit user request.

### Step 1: Multi-Round Web-Researched Tech Discovery & Tradeoff Selection
Follow [tech-prd-researcher.md](../../agents/tech-prd-researcher.md), [tech-prd-interviewer.md](../../agents/tech-prd-interviewer.md), and [tech-interview-playbook.md](./references/tech-interview-playbook.md):
- Before each round where options, versions, pricing, licences, or API/ToS rules need verification, **use web search (`search_web`)** to validate facts and prepare concise Tradeoff Briefs.
- Ask **3–5 focused technical decision questions per round** (never dump all 30 `DEC-` items at once).
- For every decision, present **2–3 researched options + tradeoffs + a clear recommendation** tied to the PRD's drivers. Note that exploratory tradeoff research helps the user decide and does **not** all need to be copied into the final Tech PRD—only the chosen decision, pinned versions, and concise ADR summaries go into the PRD.
- Progress through 5 rounds covering all 30 `DEC-` categories:
  1. **Runtime, Topology & Service Boundaries:** `DEC-001`, `DEC-002`, `DEC-009`, `DEC-028`, `DEC-030`.
  2. **Core Stack, Repo & Code Architecture:** `DEC-003`, `DEC-004`, `DEC-010`, `DEC-011`, `DEC-024`, `DEC-025`, `DEC-026`.
  3. **Data Architecture, Isolation & Inter-Service Flows:** `DEC-005`, `DEC-006`, `DEC-007`, `DEC-008`, `DEC-017`, `DEC-023`, `DEC-029`.
  4. **Integrations, AI/LLM, Security & Cost Controls:** `DEC-012`, `DEC-013`, `DEC-014`, `DEC-015`, `DEC-016`, `DEC-022`, `DEC-027`.
  5. **Resilience, Observability, Testing & CI/CD:** `DEC-018`, `DEC-019`, `DEC-020`, `DEC-021`.
- Propose `N/A — <reason>` for any `DEC-` category clearly unused by the input PRD so the user can confirm quickly.
- After Round 5, run a quick web-verification pass (if any chosen tool still lacks a verified exact version or licence) so §6 has 100% pinned versions.

### Step 2: Draft the Tech PRD (`tech-prd-drafter`)
Invoke `tech-prd-drafter` (defined from `.agents/agents/tech-prd-drafter.md` with write tools enabled) or execute the `tech-prd-drafter` role directly:
1. Populate every section (§0–§23) of `documents/PRD-Tech/PRD-Tech-template.md`.
2. Write the file to `documents/PRD-Tech/<product-slug>-Tech-PRD.md` with `status: draft`.
3. Fill exact `upstream`, `decision_register`, and `handoff.counts` in YAML frontmatter, complete §20 Traceability Matrix against every `must`/`should` FR/NFR/BR in the upstream Non-Tech PRD, and instantiate §17.3 Completion Contracts for every `SVC-xxx`.
4. Keep §23 checkboxes unticked (`- [ ]`) until validated.

### Step 3: Independent Validation & Planner-Readiness Gate (`tech-prd-validator`)
Run the automated mechanical & cross-PRD traceability validator (if `tech-prd-validator` runs in a read-only subagent without shell execution, the orchestrator runs it and passes the output to `tech-prd-validator`):
```bash
python3 .agents/skills/detailed-tech-prd/scripts/validate_tech_prd.py "documents/PRD-Tech/<product-slug>-Tech-PRD.md" --prd "documents/PRD-Non-Tech/<product-slug>-PRD.md"
```
Then invoke `tech-prd-validator` (defined from `.agents/agents/tech-prd-validator.md`) to perform:
1. Full semantic audit of all **19 items** in §23 using [tech-validation-rules.md](./references/tech-validation-rules.md).
2. Cross-PRD traceability & **Planner-Readiness Gate** audit.
3. Return a structured Pass/Fail Audit Report splitting findings into:
   - **Actionable Drafter Fixes** (formatting, counts, missing cross-refs/specs/contracts)
   - **Research / Web Verification Fixes** (unpinned versions, unverified licences, missing ToS/API limits)
   - **Missing Tech Decisions** (requires human tradeoff choice)

### Step 4: Closed-Loop Refinement (Until Pass or Impasse)
- **If Drafter Fixes exist:** Have `tech-prd-drafter` fix them immediately and re-run Step 3.
- **If Research Fixes exist:** Run `tech-prd-researcher` (web search), update the Ledger, revise via `tech-prd-drafter`, and re-run Step 3.
- **If Missing Tech Decisions exist:** Check Impasse Criteria in [tech-interview-playbook.md](./references/tech-interview-playbook.md):
  - **Not at impasse:** Present 2–4 targeted follow-up questions with researched options via `tech-prd-interviewer`, lock answers, revise via `tech-prd-drafter`, and re-run Step 3.
  - **Impasse reached:** (User says "don't know / skip / stop", or the same blocking decision remains unanswered after 2 follow-up rounds):
    1. Record user-approved reversible defaults as `ASM-Txx` in §1.4 / §21.
    2. Record genuinely blocking unresolved items as `Q-Txx` (or `Q-xxx` if product-level) in §21 (`Status: open`, `Owner: human`, explicit `Blocks`) and list them in frontmatter `handoff.blocking_questions`.
    3. Clean up all mechanical/structural items via `tech-prd-drafter` and re-run `validate_tech_prd.py`.
    4. Set frontmatter `status: needs-input`, tick ONLY the §23 checkboxes that genuinely pass, and exit the loop.

### Step 5: Finalize & Report
- **When all 19/19 checklist items AND the Planner-Readiness Gate pass:**
  - Tick every checkbox `[x]` in §23.
  - Confirm `decision_register.undecided: 0` and `handoff.blocking_questions: []`.
  - Set frontmatter `status: ready-for-next-stage`.
  - Re-run `validate_tech_prd.py` once to confirm 0 errors.
- **Reply to the user** with:
  1. Clickable link to `documents/PRD-Tech/<product-slug>-Tech-PRD.md` and the upstream Non-Tech PRD.
  2. Final status (`ready-for-next-stage` or `needs-input`) and §23 checklist score (`19/19` or `X/19`).
  3. Concise summary of finalized tech decisions (runtime, topology, services, stack, datastores).
  4. If `needs-input`, list the exact `Q-Txx` / `Q-xxx` blockers needed to unlock handoff to `planner`.
