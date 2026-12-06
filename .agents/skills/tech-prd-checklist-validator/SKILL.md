---
name: tech-prd-checklist-validator
description: >-
  Audits any technical PRD in documents/PRD-Tech/ against all 19 items in §23 Validation
  Checklist of documents/PRD-Tech/PRD-Tech-template.md and cross-checks traceability
  against its upstream Non-Tech PRD in documents/PRD-Non-Tech/. Runs the automated
  validate_tech_prd.py script plus a semantic review and Planner-Readiness Gate, returning
  a structured Pass/Fail Audit Report splitting drafter fixes, research/version verification
  fixes, and missing user tech decisions. Use when validating, reviewing, or gating a Tech
  PRD before setting status to ready-for-next-stage.
---

# Tech PRD Checklist Validator

Audit any Tech PRD file in `documents/PRD-Tech/` against all 19 checkboxes in §23 (`Validation checklist`) of `documents/PRD-Tech/PRD-Tech-template.md` and its upstream Non-Tech PRD in `documents/PRD-Non-Tech/`.

## Procedure

1. **Read the validator protocol and rubric:**
   - Agent spec: [tech-prd-validator.md](../../agents/tech-prd-validator.md)
   - Detailed rules: [tech-validation-rules.md](../detailed-tech-prd/references/tech-validation-rules.md)

2. **Run the automated mechanical & cross-PRD traceability validator:**
   ```bash
   python3 .agents/skills/detailed-tech-prd/scripts/validate_tech_prd.py "<path-to-tech-prd.md>" --prd "<path-to-non-tech-prd.md>"
   ```

3. **Run the semantic audit AND Planner-Readiness Gate:**
   Read the entire Tech PRD (and cross-reference the upstream Non-Tech PRD) to verify:
   - Every §23 checklist item requiring engineering judgment (bundle-safety rules, single-writer data ownership, concrete boundary rules & size budgets, realistic pinned versions & licence compatibility, complete AI abstraction & eval thresholds or valid `N/A`, per-service completion contracts, full `JRN-` sequence flow coverage, zero hidden placeholders, exact `decision_register` + `handoff.counts`).
   - Every **Planner-Readiness Gate** check in [tech-validation-rules.md](../detailed-tech-prd/references/tech-validation-rules.md) (zero silent product decisions, verified pinned versions & licences, zero dangling IDs, contract-first completeness, privacy/security alignment with `NFR-003`/`NFR-007`, actionable §22 planner build-order hints).

4. **Return the Audit Report:**
   - Report exact §23 score (`X / 19`), `PASS` / `FAIL` per checklist item, AND **Planner-Readiness Verdict** (`PASS` / `FAIL`).
   - Separate findings into:
     - **Actionable Drafter Fixes** (can be fixed without asking the user)
     - **Research / Web Verification Fixes** (unpinned versions, licences, or API/ToS facts to verify via `tech-prd-researcher`)
     - **Missing User Tech Decisions** (must be asked via `tech-prd-interviewer` or logged as `Q-Txx` / `ASM-Txx` if at impasse)
   - Authorize setting `status: ready-for-next-stage` and ticking all 19 boxes in §23 **only** when §23 score is `19 / 19`, `decision_register.undecided == 0`, AND Planner-Readiness Verdict is `PASS`.
