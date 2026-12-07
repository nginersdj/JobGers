# Service Specification: `pack-service` (`SVC-003`)

- **Local Address:** `http://127.0.0.1:8003` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-003`, §9.2 `ApplicationPack`, §9.3 `SM-003`, §11 `API-007`–`API-008` & `EVT-002`/`EVT-007`, §12.1–§12.4 `PORT-001`/`PORT-004`/`INT-001`, `ADR-006`, §17.3 `SVC-003`)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; fetches master resume bullets from `SVC-001` (`API-001` via `ProfileClient`) and job descriptions from `SVC-002` (`API-006` via `DiscoveryClient`); consumes `EVT-002` and `EVT-007` on `POST /internal/events`.

## Responsibility & Non-Responsibilities
- Generates tailored Application Packs (customized LaTeX resume source, cover letter, and recommended skills list) strictly from `SVC-001` master resume bullets (`FR-005`, `BR-001`), enforcing deterministic claim-ID and numeric-metric verification (`domain/truthfulness.py`) with 1x corrective LLM retry before raising `422 TRUTHFULNESS_CHECK_FAILED`.
- Implements model-agnostic `PORT-001 LLMProvider` adapters (`GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`, `OllamaLocalAdapter` via direct `httpx` REST calls — zero vendor SDKs, zero hard-coded model names) plus `DeterministicFakeLLM`, `FallbackLLMProvider`, and `SEC-006` cloud PII data minimizer (`minimize_input_for_cloud`).
- Tracks per-call LLM token/USD spend in `DB-003` (`ai_usage_records`) and enforces `AI_MONTHLY_BUDGET_USD` (`DEC-027`): warns at 80% and rejects cloud calls with `429 BUDGET_CAP_REACHED` at 100% while allowing local `ollama`/`fake`.
- Supports direct editing, guidance-prompt regeneration (`<= 300` chars), version history revert (`SM-003`, `FR-006.AC1`), and PDF export via `PORT-004 DocumentRenderer` (`TectonicLatexAdapter` as default adapter; `FakePdfRenderer` as test double) with `.tex` fallback (`FR-006.AC3`).
- Must NOT fetch job boards, scan emails, or auto-submit applications (`BR-007`).

## Use Cases & Contracts
- **`UC-007` (`API-007`):** `POST /v1/packs/generate` (optional `manual_jd_text` for `EC-005`, `Idempotency-Key` supported; caches pasted manual JD under `PORT-007 Storage` `jd/{job_listing_id}.txt` so subsequent `regenerate` calls succeed without re-pasting and `EVT-007` wipes it) & `POST /v1/packs/{id}/regenerate` (`guidance <= 300` chars).
- **`UC-008` (`API-008`):** `GET /v1/packs/{id}`, `PATCH /v1/packs/{id}`, `POST /v1/packs/{id}/revert`, `POST /v1/packs/{id}/export/pdf`.
- **Events:** Consumes `EVT-002` (`discovery.job_approved.v1`) and `EVT-007` (`workspace.data_clear_requested.v1`) idempotently on `POST /internal/events`.
- **Datastore (`DB-003`):** Isolated SQLite WAL (`data/pack/service.db`) containing `application_packs` (`UNIQUE(job_listing_id, version_num)`), `ai_usage_records`, `processed_events`, and `pack_idempotency`, managed via Alembic batch migrations.

## Configuration Keys
- `PACK_HOST` (default `127.0.0.1`), `PACK_PORT` / `PACK_SERVICE_PORT` (default `8003`)
- `PACK_DB_PATH` (default `data/pack/service.db`), `PACK_BLOB_DIR` (default `data/blobs/pack`), `TECTONIC_BIN_PATH` (default `tectonic`)
- `AI_PROVIDER` (`fake` | `gemini` | `openai` | `anthropic` | `ollama`, default `fake`), `AI_MODEL`, `AI_FALLBACK_PROVIDER`, `AI_FALLBACK_MODEL`, `AI_API_KEY` (via `PORT-007 SecretStore`)
- `AI_TASK_<TASK>_PROVIDER`, `AI_TASK_<TASK>_MODEL` (per-task overrides)
- `AI_MONTHLY_BUDGET_USD` (default `10.0`), `LLM_TIMEOUT_SECONDS` (default `90.0`), `LLM_MAX_RETRIES` (default `3`), `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`)
- `PROFILE_SERVICE_URL` (default `http://127.0.0.1:8001`), `DISCOVERY_SERVICE_URL` (default `http://127.0.0.1:8002`)
- `PROMPTS_DIR`, `JOBGERS_SESSION_SECRET`, `LOG_LEVEL` / `JOBGERS_LOG_LEVEL`, `CORS_ALLOWED_ORIGINS`

## Failure & Security Behaviour
- Empty/unreadable JD → `422 JD_UNREADABLE`; `BR-001` violation after 1x retry → `422 TRUTHFULNESS_CHECK_FAILED`; cloud budget cap reached → `429 BUDGET_CAP_REACHED`; LLM timeout/outage (after optional fallback) → `503 LLM_UNAVAILABLE` preserving prior draft.
- Missing pack → `404 PACK_NOT_FOUND`; no prior version on revert → `409 NO_PRIOR_VERSION`; illegal `SM-003` transition → `409 INVALID_PACK_TRANSITION`; PDF render error → `500 PDF_RENDER_FAILED` with `.tex` fallback details.
- `X-Jobgers-Session` enforced on `/v1/*` and `/internal/events` (`SEC-001`); `X-Correlation-ID` propagated; zero resume text or API keys logged (`SEC-002`); LaTeX special characters escaped (`SEC-007`).
