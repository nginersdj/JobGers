---
doc_type: phase_prd
phase_id: PH-08
phase_number: 8
phase_slug: "08-pack-pdf"
title: "PORT-004 Tectonic LaTeX PDF Renderer & /evals AI Quality Suite"
product_name: "Jobgers"
status: pending # pending | in_progress | blocked | completed
parallel_wave: 5
depends_on: ["PH-07"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 15
estimated_loc: 1400
owns_paths:
  - "services/pack/adapters/renderer/"
  - "services/pack/templates/"
  - "services/pack/tests/fixtures/latex/"
  - "contracts/ports/tests/test_document_renderer_contract.py"
  - "evals/"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/pack/domain/"
  - "services/pack/application/"
  - "services/tracker/"
  - "services/discovery/"
  - "apps/"
prd_ids_covered: ["FR-006", "BR-001", "BR-006", "MET-002", "MET-003", "MET-004", "NFR-001"]
tech_ids_covered: ["SVC-003", "PORT-004", "API-008", "DEC-020", "DEC-022", "ADR-008", "SEC-007", "RISK-T02"]
completed_at: ""
completed_by: ""
evidence_commit: ""
---

<!-- PHASE_STATUS: pending -->

> **Purpose:** Implement `PORT-004 DocumentRenderer` (`TectonicLatexAdapter` using Tectonic `0.17.0` + Jinja2 `3.1.6` ATS-friendly `.tex` templates + strict LaTeX special-character escaping + `.tex`/plain-text fallback `FR-006.AC3`) AND build the `/evals` AI quality harness (20 golden Indian JDs + 18-bullet master resume + 25 test emails enforcing 100% `BR-001` truthfulness, ≥95% JSON schema validity, ≥90% email accuracy, 0% false auto-update on ambiguous emails). Runs in parallel with `PH-09` (`09-tracker-service.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `07-pack-core.md` (`PH-07`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-07` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§12.1 `PORT-004`, §12.2, §17.1 AI eval row, §17.3 `SVC-003`, `ADR-008`, `SEC-007`, `RISK-T02`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never modify `services/tracker/` (parallel Wave 5 peer) or `services/pack/domain/`.
4. **LaTeX injection & crash safety (`SEC-007`, `RISK-T02`):** Every user/LLM string interpolated into `.tex` MUST pass through a strict Jinja2 LaTeX-escaping filter handling `\`, `%`, `$`, `&`, `#`, `_`, `{`, `}`, `~`, `^`, `₹` (tested on `C++`, `C#`, `₹25L`, `99.9%`, `R&D`).
5. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Complete `SVC-003`'s PDF generation pipeline behind `PORT-004` with `<3s` Tectonic compilation and clean `.tex`/plain-text fallback, plus the automated `/evals` suite verifying AI truthfulness and email classification gates.

## 1.2 In-Scope Deliverables
- `services/pack/templates/resume.tex.j2` and `cover_letter.tex.j2` (clean ATS-friendly single-column LaTeX templates).
- `services/pack/adapters/renderer/latex_escape.py` and `tectonic_adapter.py` (invoking `tectonic 0.17.0` via `asyncio.create_subprocess_exec` with bounded semaphore, storing `Resume-{Company}-{Role}-v{version}.pdf` in `data/blobs/pack/`, returning structured `.tex` fallback on error `FR-006.AC3`).
- `contracts/ports/tests/test_document_renderer_contract.py` (passes both `TectonicLatexAdapter` and `FakePdfRenderer`).
- `evals/` golden datasets (20 Indian JDs, 18-bullet master resume, 25 test emails including multi-role Zepto/Swiggy cases) and `evals/run_evals.py` enforcing exact §17.1 thresholds.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Core pack DB/LLM logic (already built in `PH-07`).
- Tracker service (`PH-09`) or Pack UI (`PH-13`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-07` ([07-pack-core.md](./07-pack-core.md)) | `completed` | `services/pack/ports/document_renderer.py`, `domain/truthfulness.py`, `prompts/` | `grep -E "^status: completed" documents/Phases/jobgers/07-pack-core.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/07-pack-core.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | `ADR-008`, §9.8, §12.1 `PORT-004`, §12.2, §13 `SEC-007`, §17.1 (AI eval row), §17.3 `SVC-003`, `RISK-T02` | Tectonic compile rules, blob naming, LaTeX escaping, and `/evals` thresholds |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-006.AC2`–`AC3`, `BR-001`, `BR-006`, `MET-003`, `MET-004` | PDF export & fallback expectations |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
services/pack/templates/
├── resume.tex.j2                    # ATS-friendly LaTeX resume template
└── cover_letter.tex.j2              # LaTeX cover letter template

services/pack/adapters/renderer/
├── __init__.py
├── latex_escape.py                  # Strict LaTeX special-char & injection escaper
└── tectonic_adapter.py              # PORT-004 TectonicLatexAdapter (<3s compile + .tex fallback)

services/pack/tests/fixtures/latex/
└── special_chars_resume.json        # Fuzz fixture (C++, C#, ₹25L, 99.9%, R&D, \input{})

contracts/ports/tests/
└── test_document_renderer_contract.py

evals/
├── run_evals.py                     # CLI runner enforcing §17.1 thresholds (exit non-zero on fail)
├── datasets/
│   ├── master_resume_18_bullets.json
│   ├── golden_india_jds_20.json
│   └── golden_emails_25.json
└── test_evals_suite.py              # pytest wrapper running against DeterministicFakeLLM by default
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `services/pack/adapters/renderer/`, `services/pack/templates/`, `services/pack/tests/fixtures/latex/`, `contracts/ports/tests/test_document_renderer_contract.py`, `evals/`.
- **Forbidden paths (`forbidden_paths`):** `services/pack/domain/`, `services/pack/application/`, `services/tracker/`, all other `services/*`, `apps/`.
- **Size budget:** ≤ 15 files, ≤ 1,400 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`latex_escape.py` (`SEC-007`, `RISK-T02`):** Escapes `\`, `%`, `$`, `&`, `#`, `_`, `{`, `}`, `~`, `^`, and maps `₹` safely (`INR` or supported TeX glyph) so arbitrary user text or `\input{/etc/passwd}` cannot execute TeX commands or crash Tectonic.
- **`TectonicLatexAdapter` (`PORT-004`, `ADR-008`):** Renders `.tex` via `jinja2 3.1.6` with auto-escaping filter, compiles via `tectonic` subprocess in an isolated temp dir (`timeout=15s`), asserts valid `%PDF-` header bytes, and raises `PdfRenderError(tex_source=...)` on failure so `API-008` returns `.tex`/plain-text fallback (`FR-006.AC3`).
- **`evals/run_evals.py` (§17.1):** Evaluates 20 Indian JDs + 25 emails against configured `PORT-001` (`AI_PROVIDER=fake` in CI, real cloud/Ollama on prompt/model changes) and asserts:
  - **100%** `BR-001` truthfulness (0 fabricated claims/numbers)
  - **≥ 95%** JSON schema validity
  - **≥ 90%** email classification accuracy
  - **0%** false auto-updates on ambiguous multi-role emails (`BR-006`, `EC-003`).

## 5.2 Data Models, Storage & Migrations
N/A — PDFs stored as blobs under `data/blobs/pack/Resume-{Company}-{Role}-v{version}.pdf`.

## 5.3 Contracts, APIs, Events & Ports
- Implements `PORT-004` (`render_tex(template, ctx) -> str`, `render_pdf(tex_source) -> bytes`).

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `FR-006.AC3` | Tectonic compile error fallback | Simulated broken `.tex` returns `500 PDF_RENDER_FAILED` containing downloadable `.tex` + plain-text fallback without losing edits. |
| `SEC-007` | LaTeX command injection | Fuzz input containing `C++`, `C#`, `₹25L`, `99.9%`, `R&D`, and `\write18{id}` escapes cleanly and compiles safely. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-007` (strict escaping, isolated temp compile dir, no shell=True).
- **Config:** `TECTONIC_BIN_PATH`, `PACK_BLOB_DIR`.
- **Observability:** Logs compile duration ms (`<3s` target) and failure log tail (redacting PII).

---

# 6. Step-by-Step Execution Plan

- [ ] **T-01:** Implement `latex_escape.py`, `resume.tex.j2`, and `cover_letter.tex.j2` + fuzz fixture.
- [ ] **T-02:** Implement `TectonicLatexAdapter` (`PORT-004`) with `<3s` compile and `.tex` fallback error payload.
- [ ] **T-03:** Implement `contracts/ports/tests/test_document_renderer_contract.py` (fuzz + golden PDF + fallback tests).
- [ ] **T-04:** Build `evals/` golden datasets (20 JDs, 18-bullet resume, 25 emails) and `evals/run_evals.py` + `test_evals_suite.py`.
- [ ] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_FR006_AC2_tectonic_compiles_valid_pdf_under_3s` | Integration | `FR-006.AC2`, `NFR-001`, `ADR-008` | Valid `%PDF-` bytes produced in `<3s` |
| `test_FR006_AC3_pdf_error_returns_tex_fallback` | Unit / Int | `FR-006.AC3`, `RISK-T02` | Fallback `.tex` + plain text returned cleanly |
| `test_SEC007_latex_special_chars_and_injection_fuzz` | Unit | `SEC-007`, `RISK-T02` | `C++`, `C#`, `₹25L`, `99.9%`, `R&D`, `\write18` safely escaped |
| `evals/test_evals_suite.py` | AI Eval | `BR-001`, `BR-006`, `MET-003`, `MET-004` | 100% truthfulness, ≥95% schema, ≥90% email, 0% false auto-update |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/pack/adapters/renderer/ contracts/ports/tests/test_document_renderer_contract.py evals/
uv run ruff check services/pack/adapters/renderer/ contracts/ports/tests/test_document_renderer_contract.py evals/
uv run pyright services/pack/adapters/renderer/ contracts/ports/tests/test_document_renderer_contract.py evals/

# 2. Port contract & AI eval suite
uv run pytest contracts/ports/tests/test_document_renderer_contract.py evals/test_evals_suite.py
uv run python evals/run_evals.py --provider fake
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-003` Completion)
- [ ] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [ ] `PORT-004` contract tests pass for both `TectonicLatexAdapter` and `FakePdfRenderer`
- [ ] LaTeX escaping fuzz tests and `.tex` fallback (`FR-006.AC3`) pass 100%
- [ ] `/evals` suite passes all §17.1 thresholds (100% `BR-001`, ≥95% schema, ≥90% email, 0% false auto-update)
- [ ] `ruff`, `pyright` strict pass; zero edits in `forbidden_paths`

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, and `/evals` summary.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: pending -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-08` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `<pending>`
- **Completed By:** `<pending>`
- **Git Commit / Diff Ref:** `<pending>`
- **Commands Executed & Results:**
  - `<command>` → `<exit code, passed/failed counts, eval scores>`
- **Files Created / Modified:**
  - `<list>`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:** Completes `SVC-003` end-to-end and unblocks `PH-13` (`13-pack-ui.md`) once `PH-11` is also `completed`.
