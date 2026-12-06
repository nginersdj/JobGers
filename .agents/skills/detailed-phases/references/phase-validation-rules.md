# Phase Validation Rules & Agent-Execution-Readiness Gate

Exact audit rubric for `phases-validator` and `phases-checklist-validator`.

---

## Part A — The 15-Item Phase Validation Checklist

| # | Category | Criterion | Mechanical (`validate_phases.py`) | Semantic Audit (`phases-validator`) |
|---|---|---|---|---|
| 1 | Structure & Naming | Every phase file follows `NN-{word1}-{word2}.md` (contiguous `01..N`, strictly 2 lowercase kebab-case words) | Regex `^\d{2}-[a-z0-9]+-[a-z0-9]+\.md$` + contiguous check | Confirm each 2-word name accurately describes the phase |
| 2 | Structure & Naming | `00-phase-index.md` exists and matches all phase files 1-to-1 | Checks `counts.total_phases`, filenames, waves, `depends_on` sync | Confirm Mermaid DAG, wave table, and links match every phase |
| 3 | Structure & Naming | Valid YAML frontmatter and all required sections (§0–§9) in every phase | Validates required frontmatter keys + `# 0.`..`# 9.` headings | Confirm no stubbed or empty sections |
| 4 | Decomposition | Dependency DAG is acyclic and topologically ordered | Cycle detection + verifies every `depends_on` exists & has lower `phase_number` | Confirm no hidden runtime/build dependency is missing from `depends_on` |
| 5 | Decomposition | Phases in the same `parallel_wave` have strictly disjoint `owns_paths` | Path-prefix overlap check across all pairs in each wave | Confirm no shared root files (e.g. `docker-compose.yml`, `App.tsx`) are implicitly edited in parallel |
| 6 | Decomposition | Every phase is small yet complete (realistic size budget, leaves repo green) | Flags `estimated_files > 35` or `estimated_loc > 3500` or `== 0` | Confirm no mega-phase (e.g. 2+ services or whole frontend) and no mid-invariant split |
| 7 | Coverage | 100% of in-scope `SVC-`, `DB-`, `Entity`, `SM-`, `FLW-` from Tech PRD covered | Cross-checks all `SVC-`, `DB-`, `SM-`, `FLW-` IDs from `--tech-prd` | Confirm every core Entity and state transition is genuinely assigned (or explicitly out-of-scope per `scope_mode`) |
| 8 | Coverage | 100% of in-scope `API-`, `EVT-`, `PORT-`, `INT-`, `SEC-` from Tech PRD covered | Cross-checks all `API-`, `EVT-`, `PORT-`, `INT-`, `SEC-` IDs from `--tech-prd` | Confirm every adapter, test double/fake, and security control is assigned |
| 9 | Coverage | 100% of in-scope `FR-` (`must`/`should`), `BR-`, `NFR-`, `JRN-` covered with tests | Cross-checks `FR-`, `BR-`, `NFR-`, `JRN-` against `--prd` (when passed) | Confirm worked examples (`BR-xxx`) and acceptance criteria (`FR-xxx.ACy`) appear in §5 and §7.1 |
| 10 | Coverage | Every `SVC-xxx` Completion Contract from Tech PRD §17.3 instantiated | Checks §7.3 exists with checkboxes | Confirm all §17.3 contract clauses for each service appear in its phase(s) |
| 11 | Execution Rules | Every phase includes §0 Strict Agent Operating Rules and `owns_paths` / `forbidden_paths` | Checks non-empty `owns_paths` & `forbidden_paths` + §0 heading | Confirm rules enforce Tech PRD hierarchy, boundary discipline, zero unlisted libs, stop-on-ambiguity |
| 12 | Execution Rules | Every phase includes §4 exact target file/directory structure tree aligned with Tech PRD §7.3 | Checks fenced code block in §4 | Confirm paths match Tech PRD §7.3 and stay inside `owns_paths` |
| 13 | Execution Rules | Every phase includes §7 concrete verification commands & §8–§9 Strict Phase Completion Protocol + Evidence Log | Checks fenced command block in §7.2 + §8 protocol + §9 log | Confirm commands match Tech PRD §18–§19, test naming follows `test_<PRD_ID>_<behaviour>`, and §8 explicitly requires updating both phase frontmatter and `00-phase-index.md` |
| 14 | Hygiene | Zero hidden placeholders (`TBD`, `TODO`, `???`, `<…>`, `<...>`) outside §9 evidence log | Regex scan across §0–§8 of every phase and `00-phase-index.md` | Confirm no unreplaced template instructions or vague prose like "implement as appropriate" |
| 15 | Hygiene | Zero silent product/architectural inventions; all planning questions resolved/logged | Checks `blocking_questions` vs `open_questions` consistency | Confirm zero unlisted libraries/versions and all user planning choices recorded in `00-phase-index.md` §6 |

---

## Part B — Agent-Execution-Readiness Gate (5 Mandatory Invariants)

Authorize `status: ready-for-execution` in `00-phase-index.md` **ONLY** when all 15 checklist items pass **AND** all 5 invariants hold:

1. **Cold-Start Executability:** A fresh coding agent reading only `AGENTS.md`, the phase file, and §3's targeted Tech/Non-Tech PRD sections has 100% of the specs needed to implement and test without guessing.
2. **Zero Contract Drift:** Every endpoint, event, port, entity, path, and pinned version matches the upstream Tech PRD verbatim.
3. **Deterministic Completion:** Every phase has concrete, runnable verification commands (exit code 0) and unambiguous §8 steps to transition `pending → completed` (or `blocked`) and update `00-phase-index.md`.
4. **Parallel Wave Safety:** Zero file-collision or shared-file stomping risk between any two phases sharing a `parallel_wave`.
5. **Clean Bootstrap:** Phase `01-...md` establishes the repo skeleton, `AGENTS.md`, pinned dependencies, and baseline `make check` gate so all subsequent phases run automated checks from day one.
