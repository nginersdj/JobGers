# Phase Execution Protocol (Parallel Team & Anti-Hallucination Rules)

This reference defines the exact operational rules for `phase-exec-orchestrator`, `phase-developer`, `phase-tester`, and `phase-qc` when executing an Implementation Phase PRD (`NN-{word1}-{word2}.md`).

---

## 1. Hub-and-Spoke Parallel Architecture (Option A: Parallel Start + Sync Gate)

```mermaid
flowchart TD
    U[User shares NN-two-words.md] --> P[Stage 1: Plan Mode Intake & Execution Plan]
    P -->|User Approves| O[phase-exec-orchestrator: Set status in_progress]
    O --> DEV[phase-developer: Production files]
    O --> TST[phase-tester: tests/ & fakes]
    O --> QC1[phase-qc: Pre-Gate Matrix & Static Readiness]
    DEV -->|Developer Handoff| SYNC[Sync Gate: verify_phase_completion.py --mode pre-completion]
    TST -->|Tester Handoff| SYNC
    QC1 -->|Pre-Gate Matrix| SYNC
    SYNC --> QC2[phase-qc: Full 12-Point QC + §7.2 Commands + Code Review]
    QC2 -->|PASS 12/12| DONE[Stage 4: §8 Completion Protocol — Uncommitted for User]
    QC2 -->|BLOCKED or Repeat Failure or Round >= 3| ESC[PAUSE: Explain Issue & Options to User]
    ESC -->|User Decision Locked| O
    QC2 -->|FAIL Round < 3| FIX[Parallel Targeted Fixes: Developer Fixes / Tester Fixes]
    FIX --> SYNC
```

### Why Hub-and-Spoke (Zero Peer-to-Peer Chatter)
- Agents never message each other in free-form loops.
- Every transition passes through `phase-exec-orchestrator` using structured, evidence-backed handoffs (exact file paths, exact command outputs, exact PRD/Tech IDs).
- This prevents hallucination cascades where one agent invents an assumption and another agent builds tests around that hallucination.

---

## 2. Disjoint File Ownership Rules

Before launching Wave 1, `phase-exec-orchestrator` partitions every path in Phase §4.1 into strictly disjoint sets:

| Owner | Allowed Paths | Explicitly Forbidden |
|---|---|---|
| `phase-developer` | Production source files, schemas, migrations, `/contracts` owned by this phase, `.env.example`, `SPEC.md` inside `owns_paths` | Anything in `tests/`, test fixtures/fakes, `forbidden_paths`, `NN-{two-words}.md`, `00-phase-index.md` |
| `phase-tester` | `tests/**` (unit, integration, contract, security, E2E) and test doubles/fakes inside `owns_paths` | Production source files, migrations, configs, `forbidden_paths`, `NN-{two-words}.md`, `00-phase-index.md` |
| `phase-qc` | **Read-only** across workspace + read-only execution of §7.2 verification commands | Editing **any** repository file |
| `phase-exec-orchestrator` | `NN-{word1}-{word2}.md` and `00-phase-index.md` (status, §6/§7.3 ticks, §9 evidence) | Editing production/test code directly (delegate to Dev/Tester) |

If a shared file (e.g., `pyproject.toml` or `package.json`) is in `owns_paths` and needed by both production and test tooling, assign it exclusively to **`phase-developer`** in the Execution Plan and list the exact pinned test tool config needed.

---

## 3. Anti-Hallucination & Human-Escalation Protocol

### Hard Pause Triggers (Stop Immediately — Do NOT Guess or Loop)
1. **Spec Ambiguity or Contradiction:** Phase PRD §5/§7 conflicts with Tech PRD, Non-Tech PRD, or existing codebase contracts.
2. **Missing Upstream Prerequisite:** A `depends_on` phase is not `completed`, a §2 pre-start check fails, or a consumed `/contracts` file/schema is missing.
3. **Unlisted Dependency or Contract Change Required:** Implementing the phase appears to require a library/version not pinned in Tech PRD §6 or a change to `API-xxx`/`EVT-xxx`/`PORT-xxx`/DB schema (prohibited by Phase §0.4 / Tech PRD §0.3 without ADR + human approval).
4. **Oscillation / Repeat-Failure Guard:** The exact same defect signature (same failing test + assertion, same type/lint error, or same boundary violation) appears in **2 consecutive QC rounds**. Do NOT waste round 3 retrying blindly.
5. **Dev vs. Tester Spec Disagreement:** Developer says "code matches §5" while Tester says "test matches §7.1" on the same behavior. Escalate to the user immediately rather than letting either side silently bend the spec.
6. **Max QC Rounds Reached (3 Rounds):** After 3 QC → Fix rounds without a 12/12 `PASS`, pause and escalate.

### Mandatory Issue & Decision Brief Format (When Pausing for User Discussion)
Whenever a Hard Pause Trigger fires, `phase-exec-orchestrator` MUST stop launching subagents and present this concise brief to the user:

```markdown
## Execution Paused — User Input Needed (<phase_id>)

### 1. What Happened (Factual Evidence)
- **Trigger:** <Spec Ambiguity | Missing Prerequisite | Repeat Failure | Round 3 Limit | Contract/Dep Change>
- **Location:** `<exact file:line or phase/tech PRD section>`
- **Observed Error / Conflict:**
  <verbatim command output or exact side-by-side quote of conflicting requirements>

### 2. Why the Team Is Paused
<2–3 plain-English sentences explaining the root issue without guessing.>

### 3. Options & Tradeoffs
1. **(Recommended) Option A — <short label>:** <what it changes + tradeoff>
2. **Option B — <short label>:** <what it changes + tradeoff>
3. **Option C — Mark Phase `blocked`:** <pause this phase and record blocker in §9.2>

### 4. Next Step
Reply with your chosen option (or custom direction). I will lock the decision in §9.2 and resume execution immediately.
```

---

## 4. Strict §8 Completion Protocol (No Auto-Commit Policy)

- **Never run `git commit` or `git push`.** The user reviews `git status` / `git diff` and commits manually after QC passes.
- Only when `phase-qc` returns `VERDICT: PASS` (12/12) and all §7.2 commands exit `0`:
  1. Tick all §6 subtasks (`- [x] **T-01:** ...`) and all §7.3 Completion Contract boxes (`- [x] ...`).
  2. Fill §9.1 Verification Evidence with exact commands, exit codes, pass counts, coverage %, and changed file list.
  3. Set frontmatter `status: completed`, `completed_at` (ISO-8601), `completed_by: "phase-exec-team"`, and `evidence_commit: "local-verified"`.
  4. Update `00-phase-index.md` tracker row (`completed`, date, `local-verified`) and increment the completed phase counter.
  5. Run `verify_phase_completion.py "<path-to-phase.md>" --mode post-completion` and confirm exit code `0`.
- If the user chooses to defer/block a phase during escalation:
  1. Set `status: blocked` in both the phase file frontmatter and `00-phase-index.md`.
  2. Record the exact blocker and pending user decision in §9.2.
