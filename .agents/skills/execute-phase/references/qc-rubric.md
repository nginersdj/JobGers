# Phase QC 12-Point Audit Rubric

`phase-qc` evaluates every phase implementation against all **12 items** below. A phase receives `VERDICT: PASS` **only** when **12 / 12 items pass** and all §7.2 commands exit `0`.

---

## A. Mechanical & Boundary Compliance

### 1. Path Boundary Discipline
- **Pass:** Every created or modified file in the working tree (excluding the phase `.md` file and `00-phase-index.md` updated by the orchestrator) falls strictly inside `owns_paths` and matches §4.1. **Zero** edits in `forbidden_paths` or out-of-scope directories. `verify_phase_completion.py` reports 0 boundary errors.
- **Fail:** Any file modified outside `owns_paths`, any file touched in `forbidden_paths`, or untracked stray/temp files left behind.

### 2. Stack & Dependency Discipline
- **Pass:** Zero unlisted packages, frameworks, runtimes, or unpinned versions introduced outside Tech PRD §6. Zero silent edits to `API-xxx`, `EVT-xxx`, `PORT-xxx`, or database schema contracts.
- **Fail / Blocked:** Unlisted dependency added or contract altered without ADR + user approval (classify as **User Escalation / BLOCKED** if genuinely needed, or **Developer Fix** if accidental).

### 3. Architectural Layering
- **Pass:** Imports strictly respect Tech PRD §7 layering (e.g., `domain` has no adapter/framework imports; services never import another service's internals or datastore). Boundary/import checker exits `0`.
- **Fail:** Layer violation or cross-service internal import.

---

## B. Functional & Spec Compliance

### 4. Deliverables & Subtasks (§1.2, §5, §6)
- **Pass:** Every deliverable in §1.2 and subtask `T-01..T-NN` in §6 is genuinely implemented. Zero `TODO`, `FIXME`, `NotImplementedError`, or stubbed functions. Nothing listed in §1.3 Explicitly Out of Scope was built.
- **Fail:** Missing deliverable, stubbed logic, or scope creep from §1.3.

### 5. Business Rules, State Machines & Edge Cases (§5.4)
- **Pass:** Every `BR-xxx`, `SM-xxx`, and `EC-xxx` in §5.4 is implemented deterministically with exact error codes/behavior matching the PRD worked examples.
- **Fail:** Missing edge-case handling, wrong error code, or logic diverging from worked examples.

### 6. Security, Config & Observability (§5.5)
- **Pass:** All `SEC-xxx` controls in scope are enforced; all new env vars are documented in `.env.example` with safe defaults; zero hard-coded secrets, API keys, or model names; zero PII/secrets written to logs; required structured logging (`X-Correlation-ID`) and health endpoints (`/healthz`, `/readyz`) implemented where specified.
- **Fail:** Hard-coded secret, missing `.env.example` entry, PII logged in plaintext, or missing security control.

---

## C. Verification & Test Gates

### 7. All §7.2 Commands Exit 0
- **Pass:** Every command listed in §7.2 (lint, format, static type check, architectural boundary check, unit/integration/contract tests, coverage gate, local CI) runs from a clean state and exits `0`.
- **Fail:** Any command exits non-zero or coverage falls below the §7.3 threshold.

### 8. Test Completeness & Naming (§7.1)
- **Pass:** Every required test in §7.1 exists in the correct layer (`unit/`, `integration/`, `contract/`, etc.), follows `test_<PRD_ID>_<behaviour>` naming, covers every §5.4 worked example, and has **0 skipped / xfailed** required tests.
- **Fail:** Missing required test, wrong naming convention, or skipped/xfailed required test.

### 9. Test Integrity
- **Pass:** Tests assert real specification behavior (meaningful assertions, deterministic execution, no flaky sleeps or live network calls, no over-mocking that bypasses the unit under test).
- **Fail:** Tautological tests (`assert True`), assertions weakened to match buggy code, or mocked-out core logic.

---

## D. Code Readability & Hygiene

### 10. Zero Unused / Dead Code
- **Pass:** Zero unused imports, unused variables, unused parameters, unreachable branches, dead helper functions, commented-out code blocks, or stray debug statements (`print(`, `console.log(`, `pdb`, `breakpoint()`, `debugger`).
- **Fail:** Any leftover dead code, commented-out blocks, or debug prints found in production or test files.

### 11. Clarity & Purposefulness
- **Pass:** Code is clear, purposeful, and easy for a human engineer to read:
  - Descriptive, intention-revealing names for modules, classes, functions, and variables.
  - Functions are focused and reasonably sized (no sprawling god-functions or deeply nested spaghetti when a clean helper or early return is clearer).
  - No gratuitous copy-paste duplication or over-engineered abstractions not justified by the spec.
- **Fail:** Confusing names, overly convoluted/deeply nested functions, obvious copy-paste duplication, or unclear/bloated code that hurts readability.

### 12. Docs & Fakes Sync (§7.3)
- **Pass:** Relevant service `SPEC.md`, `/contracts`, and test doubles/fakes are updated where required by §7.3, and no existing repo checks regressed.
- **Fail:** Stale `SPEC.md`, missing required fake/test double, or broken contract documentation.

---

## Routing Defects Cleanly

- **Developer Fixes (`[DEV-xx]`):** Items 1 (non-test files), 2, 3, 4, 5, 6, 7 (prod lint/type/runtime errors), 10–11 (prod code hygiene/readability), 12 (`SPEC.md`/`/contracts`).
- **Tester Fixes (`[TEST-xx]`):** Items 1 (test files), 7 (test lint/type errors), 8, 9, 10–11 (test code hygiene/readability), 12 (test doubles/fakes).
- **User Escalations (`[ESC-xx]`):** Spec contradictions, missing upstream artifacts, required unlisted dependencies, or contract changes. Always sets `VERDICT: BLOCKED`.
