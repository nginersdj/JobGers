---
doc_type: phase_prd
phase_id: PH-07
phase_number: 7
phase_slug: "07-pack-core"
title: "SVC-003 Pack Service Core, Model-Agnostic LLM Port & BR-001 Guard"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 4
depends_on: ["PH-05"]
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 20
estimated_loc: 1900
owns_paths:
  - "services/pack/SPEC.md"
  - "services/pack/pyproject.toml"
  - "services/pack/domain/"
  - "services/pack/application/"
  - "services/pack/ports/"
  - "services/pack/api/"
  - "services/pack/migrations/"
  - "services/pack/adapters/db/"
  - "services/pack/adapters/llm/"
  - "services/pack/tests/unit/"
  - "services/pack/tests/integration/"
  - "services/pack/tests/contract/"
  - "prompts/"
  - "contracts/fakes/pack_fake.py"
  - "contracts/ports/tests/test_llm_provider_contract.py"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/pack/adapters/renderer/"
  - "services/pack/templates/"
  - "services/discovery/"
  - "services/tracker/"
  - "evals/"
  - "apps/"
prd_ids_covered: ["FR-005", "FR-006", "BR-001", "MET-002", "MET-003", "NFR-001", "EC-001", "EC-005", "RISK-002"]
tech_ids_covered: ["SVC-003", "DB-003", "SM-003", "API-007", "API-008", "EVT-002", "EVT-007", "PORT-001", "INT-001", "DEC-012", "DEC-027", "SEC-002", "SEC-006"]
completed_at: "2026-12-07T13:55:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Implement `SVC-003` (`pack-service`) core on `127.0.0.1:8003`: isolated SQLite WAL database (`DB-003`), versioned prompt templates (`/prompts/`), model-agnostic `PORT-001 LLMProvider` adapters (Gemini, OpenAI, Anthropic, local Ollama via direct `httpx` — zero vendor SDKs), deterministic `BR-001` truthfulness verifier (`domain/truthfulness.py`), AI monthly budget cap (`DEC-027`), `SM-003`, `API-007` & `API-008` (draft/edit/regenerate/revert), tested against `FakePdfRenderer`. Runs in parallel with `PH-06` (`06-job-connectors.md`).

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** Before writing any code, inspect `05-discovery-core.md` (`PH-05`). Verify BOTH YAML frontmatter `status: completed` AND `<!-- PHASE_STATUS: completed -->`. If `PH-05` is still `pending`, `in_progress`, or `blocked`, **STOP IMMEDIATELY** and report the incomplete dependency.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-003`, §9.2 `ApplicationPack`, §9.3 `SM-003`, §11 `API-007`–`API-008`, §12.2 AI abstraction, `ADR-006`) verbatim.
3. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. Never touch `services/discovery/` (parallel Wave 4 peer), `services/pack/adapters/renderer/`, or `evals/` (owned by `PH-08`).
4. **Zero hard-coded model names & zero vendor SDKs (`DEC-012`, `INT-001`):** All LLM provider/model choices come strictly from `.env` (`AI_PROVIDER`, `AI_MODEL`, `AI_FALLBACK_PROVIDER`, per-task overrides). Use `httpx 0.29.0` direct REST calls—never install `openai`/`anthropic`/`google-genai` SDKs.
5. **Deterministic `BR-001` truthfulness guard:** Never rely on LLM self-critique; enforce deterministic `source_bullet_id` existence and numeric-metric checking in `domain/truthfulness.py`.
6. **Stop-on-ambiguity rule:** Set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` and log in §9.2 if blocked.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Deliver `SVC-003` core, `/prompts/` versioned templates, `PORT-001` cloud + local Ollama adapters with contract tests, deterministic `BR-001` truthfulness verification, and `API-007`/`API-008` pack lifecycle so `PH-08` (Tectonic PDF + `/evals`) and `PH-09` (`tracker-service`) can run in parallel in Wave 5.

## 1.2 In-Scope Deliverables
- `services/pack/SPEC.md` and hexagonal core (`domain/`, `application/`, `ports/`, `adapters/db/`, `adapters/llm/`, `api/`, `migrations/`).
- `DB-003` (`data/pack/service.db`): `application_packs` (`UNIQUE(job_listing_id, version_num)`), `ai_usage_records`, `processed_events`.
- `domain/truthfulness.py`: Deterministic `BR-001` verifier ensuring 100% of generated bullets/roles/degrees/skills reference valid `SVC-001` `ResumeBullet.id`s and zero fabricated numbers/metrics; auto-retries LLM once with strict error feedback before raising `422 TRUTHFULNESS_CHECK_FAILED`.
- `prompts/`: `tailor_resume/v1.md`, `draft_cover_letter/v1.md`, `extract_skills/v1.md`, `classify_email/v1.md`, `draft_outreach/v1.md` + `input.schema.json` & `output.schema.json`.
- `adapters/llm/`: `GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`, `OllamaLocalAdapter`, `DeterministicFakeLLM`, data minimizer (strips phone/street address before cloud calls; `SEC-006`), fallback chain, and `AI_MONTHLY_BUDGET_USD` cap (`429 BUDGET_CAP_REACHED`).
- `API-007` (`generate` with optional `manual_jd_text` for `EC-005`, `regenerate` with `guidance <= 300 chars`) and `API-008` (`GET/PATCH`, `revert`, `export/pdf` delegating to `PORT-004`).
- `contracts/ports/tests/test_llm_provider_contract.py` and updated `contracts/fakes/pack_fake.py`.

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- `TectonicLatexAdapter`, Jinja2 `.tex` resume/cover-letter templates, and `/evals` suite — handled in `PH-08` (`08-pack-pdf.md`).
- Pack Workspace UI — handled in `PH-13` (`13-pack-ui.md`).

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| `PH-05` ([05-discovery-core.md](./05-discovery-core.md)) | `completed` | `API-006`, `EVT-002`, `contracts/fakes/discovery_fake.py`, `profile_fake.py` | `grep -E "^status: completed" documents/Phases/jobgers/05-discovery-core.md && grep -F "PHASE_STATUS: completed" documents/Phases/jobgers/05-discovery-core.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §8.2 `SVC-003`, §9.2 `ApplicationPack`, §9.3 `SM-003`, §11 `API-007`–`API-008`, §12.1 `PORT-001`, §12.2 (all 11 rows), §12.4 `INT-001`, `ADR-006`, §17.3 `SVC-003` | Exact AI abstraction, `BR-001` guard, cost controls, and APIs |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `FR-005`, `FR-006`, `BR-001` (18-bullet worked example), `EC-001`, `EC-005`, `MET-003` | Truthfulness worked example and failure copy |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
prompts/
├── tailor_resume/{v1.md, input.schema.json, output.schema.json}
├── draft_cover_letter/{v1.md, input.schema.json, output.schema.json}
├── extract_skills/{v1.md, input.schema.json, output.schema.json}
├── classify_email/{v1.md, input.schema.json, output.schema.json}
└── draft_outreach/{v1.md, input.schema.json, output.schema.json}

services/pack/
├── SPEC.md
├── pyproject.toml
├── domain/
│   ├── entities.py                  # ApplicationPack, PackVersion, AiUsageRecord
│   ├── truthfulness.py              # Deterministic BR-001 claim-ID & numeric-metric verifier
│   └── state_machines.py            # SM-003 transitions
├── application/
│   ├── config.py                    # PACK_* & AI_* pydantic-settings (PORT=8003, BUDGET=10.0)
│   └── use_cases.py                 # UC-007 generate, UC-008 edit/regenerate/revert/export
├── ports/
│   ├── repository.py
│   ├── llm_provider.py              # PORT-001 protocol + ProviderCapabilities
│   └── document_renderer.py         # PORT-004 protocol + FakePdfRenderer
├── adapters/
│   ├── db/{models.py, repository.py}
│   └── llm/
│       ├── __init__.py              # Config-driven provider factory + fallback chain + minimizer
│       ├── gemini_adapter.py        # Direct httpx REST
│       ├── openai_adapter.py        # Direct httpx REST
│       ├── anthropic_adapter.py     # Direct httpx REST
│       ├── ollama_adapter.py        # Direct httpx to 127.0.0.1:11434
│       └── fake_llm.py              # DeterministicFakeLLM
├── api/{routes.py, main.py}
├── migrations/{env.py, versions/0001_initial_pack.py}
└── tests/
    ├── unit/test_truthfulness_and_pack.py
    ├── integration/test_pack_db.py
    └── contract/test_pack_contract.py

contracts/fakes/pack_fake.py
contracts/ports/tests/test_llm_provider_contract.py
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** Listed above.
- **Forbidden paths (`forbidden_paths`):** `services/pack/adapters/renderer/`, `services/pack/templates/`, `evals/`, all other `services/*`, `apps/`.
- **Layering rule:** `domain/` imports zero LLM/HTTP/SQLAlchemy libraries; enforced by `import-linter`.
- **Size budget:** ≤ 22 files, ≤ 2,000 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`domain/truthfulness.py` (`BR-001`):** Accepts `master_bullets: list[ResumeBullet]` and LLM structured output. Fails deterministically if ANY output bullet references a non-existent `source_bullet_id`, if any recommended skill is absent from `master_bullets`, or if any numeric metric in a tailored bullet does not exist in its source bullet.
- **Data Minimisation (`SEC-006`, §12.2):** Before calling cloud adapters (`gemini`/`openai`/`anthropic`), strips `phone`, street address, and unrelated metadata; `ollama` stays 100% on `127.0.0.1:11434` (`cost_usd = 0.0`).
- **Budget Control (`DEC-027`):** Queries monthly `SUM(token_cost_usd)` from `DB-003`; warns at 80%, rejects cloud calls with `429 BUDGET_CAP_REACHED` at 100% (local `ollama` unaffected).
- **Versioning (`FR-006.AC1`):** Every edit or regeneration creates `version_num + 1`; `POST /v1/packs/{id}/revert` restores `version_num - 1` (or `409 NO_PRIOR_VERSION`).

## 5.2 Data Models, Storage & Migrations
- `DB-003` (`data/pack/service.db`, SQLite WAL): `application_packs` (`UNIQUE(job_listing_id, version_num)`), `ai_usage_records`, `processed_events`.

## 5.3 Contracts, APIs, Events & Ports
- Exposes `API-007`, `API-008`; consumes `API-001`, `API-006`, `EVT-002`, `EVT-007`; implements `PORT-001` (`INT-001`); defines `PORT-004` hook for `PH-08`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `BR-001` | Strict truthfulness (18-bullet example) | Master resume has 18 bullets (0 mentioning public speaking); JD asks for public speaking & leadership → verifier accepts 8 real leadership bullets and rejects any fabricated "public speaking" claim. |
| `EC-005` | Missing/unreadable JD | Empty JD returns `422 JD_UNREADABLE`; passing `manual_jd_text` succeeds cleanly (`FR-005.AC2`). |
| `EC-001` | LLM timeout / failure | `90s` timeout → tries `AI_FALLBACK_PROVIDER` if configured, else returns `503 LLM_UNAVAILABLE` preserving prior draft & job. |

## 5.5 Security, Config & Observability Controls
- **Security:** `SEC-002` (never log resume text or API keys), `SEC-006` (data minimizer verified by unit test).
- **Config:** `PACK_PORT=8003`, `PACK_DB_PATH`, `AI_PROVIDER`, `AI_MODEL`, `AI_FALLBACK_PROVIDER`, `AI_MONTHLY_BUDGET_USD=10.0`, `LLM_TIMEOUT_SECONDS=90`.
- **Observability:** `/metrics` tracks `MET-002` latency, `MET-003` truthfulness pass/reject count, and token USD spend.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Create versioned prompt templates & JSON schemas in `prompts/`.
- [x] **T-02:** Scaffold `services/pack/`, write `SPEC.md`, and implement `domain/truthfulness.py` + `SM-003` + `application/use_cases.py`.
- [x] **T-03:** Implement `adapters/db/` (`DB-003` + Alembic) and `adapters/llm/` (Gemini, OpenAI, Anthropic, Ollama, Fake + minimizer + fallback).
- [x] **T-04:** Implement `api/` (`API-007`, `API-008`, `/internal/events`, `/healthz`, `/readyz`, `/metrics`), tests (`test_FR005_*`, `test_BR001_*`, `test_EC005_*`), `test_llm_provider_contract.py`, and `contracts/fakes/pack_fake.py`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `test_BR001_18_bullet_worked_example_rejects_fabricated_claim` | Unit | `BR-001`, `MET-003`, `FR-005.AC1` | 100% unmapped claims/metrics rejected deterministically |
| `test_FR005_AC2_unreadable_jd_prompts_manual_paste` | Unit / Int | `FR-005.AC2`, `EC-005` | Empty JD returns `422 JD_UNREADABLE`; `manual_jd_text` succeeds |
| `test_FR006_AC1_regenerate_and_revert_preserves_prior_version` | Int | `FR-006.AC1`, `SM-003` | Creates `v2`, `revert` restores `v1` |
| `test_DEC027_budget_cap_blocks_cloud_allows_ollama` | Unit | `DEC-027`, `SEC-006` | `429` at 100% cloud cap; PII stripped before cloud call |
| `contracts/ports/tests/test_llm_provider_contract.py` | Port Contract | `PORT-001`, `INT-001` | All 4 adapters (mocked `httpx`) + `DeterministicFakeLLM` pass |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & strict type check
uv run ruff format --check services/pack/ contracts/fakes/pack_fake.py contracts/ports/tests/test_llm_provider_contract.py
uv run ruff check services/pack/ contracts/fakes/pack_fake.py contracts/ports/tests/test_llm_provider_contract.py
uv run pyright services/pack/ contracts/fakes/pack_fake.py contracts/ports/tests/test_llm_provider_contract.py

# 2. Architectural boundary check
uv run lint-imports

# 3. Unit, integration, contract & port tests (>=85% coverage)
uv run pytest services/pack/tests/ contracts/ports/tests/test_llm_provider_contract.py --cov=services/pack/domain --cov=services/pack/application --cov-fail-under=85
```

## 7.3 Phase Completion Contract (Tech PRD §17.3 `SVC-003` Core)
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] `UC-007`–`UC-008`, `FR-005.AC1`–`AC2`, `FR-006.AC1`, `BR-001` (18-bullet example), `EC-001`, `EC-005`, `DEC-027` verified by passing tests
- [x] `API-007`–`API-008` and `PORT-001` contract tests green; zero vendor SDKs or hard-coded model names
- [x] Runs in isolation on `127.0.0.1:8003` with own `DB-003` and faked `SVC-001`/`SVC-002`/`PORT-001`/`PORT-004`
- [x] `import-linter`, `ruff`, `pyright` strict pass; coverage ≥ 85%; zero resume text/secrets in logs; `SPEC.md` & `pack_fake.py` updated

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, test results, coverage %, and file list.
4. Update YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: completed -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-07` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-07T13:55:00+05:30`
- **Completed By:** `phase-exec-team` (`phase-qc` 12/12 PASS in Round 2 after resolving `[TEST-01]`)
- **Git Commit / Diff Ref:** `local-verified` (ready in working tree for user review and commit)
- **Commands Executed & Results:**
  - `uv run ruff format --check services/pack/ contracts/fakes/pack_fake.py contracts/ports/tests/test_llm_provider_contract.py` → `exit 0` (`40 files already formatted`)
  - `uv run ruff check services/pack/ contracts/fakes/pack_fake.py contracts/ports/tests/test_llm_provider_contract.py` → `exit 0` (`All checks passed!`)
  - `uv run pyright services/pack/ contracts/fakes/pack_fake.py contracts/ports/tests/test_llm_provider_contract.py` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `uv run lint-imports` → `exit 0` (`Analyzed 178 files, 714 dependencies. Contracts: 3 kept, 0 broken.`)
  - `uv run pytest services/pack/tests/ contracts/ports/tests/test_llm_provider_contract.py --cov=services/pack/domain --cov=services/pack/application --cov-report=term-missing --cov-fail-under=85` → `exit 0` (`47 passed, 0 failed` in `1.74s`; coverage `92.87%` across `domain/` + `application/`: `domain/entities.py` `96%`, `domain/state_machines.py` `100%`, `domain/truthfulness.py` `93%`, `application/config.py` `98%`, `application/use_cases.py` `90%`; 0 `ResourceWarning`s)
  - `make check` (`ruff format --check`, `ruff check`, `pyright`, `lint-imports`, `pytest`, `pip-audit`, `tools/check_licences.py`) → `exit 0` (`156 files already formatted`, `0` pyright errors, `3/3` import-linter contracts kept, `189 passed` in `3.59s`, `pip-audit` `No known vulnerabilities found`, SPDX allow-list verified)
  - `uv sync --frozen --no-dev --package jobgers-pack --dry-run` → `exit 0`
  - Live `uvicorn services.pack.main:app --host 127.0.0.1 --port 18003` smoke test → `exit 0` (`/healthz` `200`, `/readyz` `200`, `/metrics` `200`, `/openapi.json` `200`)
- **Files Created / Modified:**
  - Root & package-init (user-approved exceptions): `pyproject.toml` (added `services.pack` to all 3 `[tool.importlinter]` contracts), `.env.example` (added `PACK_PORT=8003`, `AI_FALLBACK_PROVIDER=`, `LLM_TIMEOUT_SECONDS=90`), `uv.lock` (registered `jobgers-pack==0.1.0` & `jinja2==3.1.6`), `services/pack/__init__.py`, `services/pack/main.py`, `services/pack/adapters/__init__.py`, `services/pack/tests/__init__.py`
  - `prompts/`: `{tailor_resume,draft_cover_letter,extract_skills,classify_email,draft_outreach}/{v1.md,input.schema.json,output.schema.json}`
  - `services/pack/`: `SPEC.md`, `pyproject.toml`, `domain/{__init__.py,entities.py,state_machines.py,truthfulness.py}`, `ports/{__init__.py,repository.py,llm_provider.py,document_renderer.py,upstream_clients.py}`, `application/{__init__.py,config.py,use_cases.py}`, `adapters/db/{__init__.py,models.py,repository.py}`, `adapters/llm/{__init__.py,gemini_adapter.py,openai_adapter.py,anthropic_adapter.py,ollama_adapter.py,fake_llm.py}`, `api/{__init__.py,clients.py,routes.py,main.py}`, `migrations/{alembic.ini,env.py,script.py.mako,versions/0001_initial_pack.py}`
  - `services/pack/tests/`: `unit/{__init__.py,test_truthfulness_and_pack.py}`, `integration/{__init__.py,test_pack_db.py}`, `contract/{__init__.py,test_pack_contract.py}`
  - `contracts/ports/tests/test_llm_provider_contract.py`, `contracts/fakes/pack_fake.py`

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:**
  - Unlocks parallel Wave 5 (`PH-08` `08-pack-pdf.md` and `PH-09` `09-tracker-service.md`).
  - `services/pack/ports/document_renderer.py` exposes `DocumentRenderer` (re-exported from `contracts.ports.protocols`) and `FakePdfRenderer`, and `services/pack/api/main.py` accepts `document_renderer=` so `PH-08` can plug in `TectonicLatexAdapter` + Jinja2 `.tex` templates cleanly without touching `domain/` or `application/`.
  - `PH-08` note: `PackService.generate_pack` currently generates `resume_tex_source` via `domain.entities.render_plain_tex_resume`; `PH-08` (`TectonicLatexAdapter`) compiles that `.tex` source via `PORT-004 DocumentRenderer.render_pdf(tex_source)` and handles `services/pack/templates/{resume,cover_letter}.tex.j2` + `/evals`.
  - `PH-13` note: `PackService` persists `manual_jd_text` (`EC-005`) via `PORT-007 Storage` (`jd/{job_listing_id}.txt`) so subsequent `POST /v1/packs/{id}/regenerate` calls succeed without re-pasting, and `EVT-007` wipes those blobs automatically; `PackService` also scopes `Idempotency-Key` values by operation (`generate:` vs `regenerate:{pack_id}:`).
  - `contracts/fakes/pack_fake.py` exposes `PackFake` and `InMemoryPackClient` aligned with `API-007`/`API-008` and `SM-003` for `PH-09` (`tracker-service`).
