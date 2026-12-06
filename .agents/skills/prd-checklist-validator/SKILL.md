---
name: prd-checklist-validator
description: >-
  Audits any non-technical PRD in documents/PRD-Non-Tech/ against all 11 items in §15
  Validation Checklist of documents/PRD-Non-Tech/PRD-Template.md. Runs the automated
  validate_prd.py script plus a semantic review and returns a structured Pass/Fail Gap
  Report splitting drafter fixes from user questions. Use when validating, reviewing, or
  gating a non-technical PRD before setting status to ready-for-next-stage.
---

# PRD Checklist Validator

Audit any PRD file in `documents/PRD-Non-Tech/` against all 11 checkboxes in §15 (`Validation checklist`) of `documents/PRD-Non-Tech/PRD-Template.md`.

## Procedure

1. **Read the validator protocol and rubric:**
   - Agent spec: [prd-validator.md](../../agents/prd-validator.md)
   - Detailed rules: [validation-rules.md](../detailed-prd/references/validation-rules.md)

2. **Run the automated mechanical validator:**
   ```bash
   python3 .agents/skills/detailed-prd/scripts/validate_prd.py "<path-to-prd.md>"
   ```

3. **Run the semantic audit AND Architect-Readiness Gate:**
   Read the entire PRD and verify:
   - Every §15 checklist item requiring human/semantic judgment (verbatim §1.1 match, meaningful failure paths, real worked examples in §6, measurable targets or valid `Q-xxx` in §8, zero subtle/veiled technical jargon, no hidden assumptions in prose, `open_questions` counting only `Status: open` rows).
   - Every **Architect-Readiness Gate** check in [validation-rules.md](../detailed-prd/references/validation-rules.md) (platform/OS/install/updates, external/AI processing vs. privacy, external providers & check rules, third-party ToS/blocking vs. metrics, cap overflow & limit scope, concrete matching/missing-field rules, input-to-output completeness & post-import editing, BR exception-to-FR coverage, entity lifecycle & out-of-order transitions, single-priority FR alignment, backup/restore, boundary consistency, and realistic NFRs/metrics).

4. **Return the Audit Report:**
   - Report exact §15 score (`X / 11`), `PASS` / `FAIL` per checklist item, AND **Architect-Readiness Verdict** (`PASS` / `FAIL`, grouped into Fix before approving / Should fix / Minor).
   - Separate **Actionable Drafter Fixes** (can be fixed without asking the user) from **Missing User Decisions** (must be asked via `prd-interviewer` or logged as `Q-xxx` / `ASM-xxx` if at impasse).
   - Authorize setting `status: ready-for-next-stage` and ticking all 11 boxes in §15 **only** when §15 score is `11 / 11` AND Architect-Readiness Verdict is `PASS`.
