# Service Specification: `outreach-service` (`SVC-007`)

- **Local Address:** `http://127.0.0.1:8007` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-007`, §9.2 `OutreachDraft`, §10.2 `FLW-005`, §11 `API-014`, §12.1 `PORT-005`, §12.4 `INT-006`, §17.3 `SVC-007`)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; reads tracked applications from `SVC-004` (`API-009` via `TrackerClient`), reads master resume bullets from `SVC-001` (`API-001` via `ProfileClient`), and logs manual outreach date back to `SVC-004` via `PATCH /v1/applications/{id}`; consumes `EVT-007` on `POST /internal/events`.

## Responsibility & Non-Responsibilities
- Discovers up to 5 publicly listed hiring manager contacts (`PORT-005 ContactFinder`: `PublicSearchContactAdapter`, `FakeContactFinder`) for a tracked application (`FR-010.AC1`).
- Drafts a truthful, editable cold outreach message (`BR-001` deterministic verification via `PORT-001 LLMProvider` and `/prompts/draft_outreach/v1.md`), falling back to a role-tailored editable template when 0 contacts are found, `ContactFinder` fails/times out, master bullets are empty, or LLM output fails (`FR-010.AC2`).
- Strictly manual-send-only (`BR-007`, `NFR-007`): exposes ZERO email-sending, LinkedIn-automation, or auto-messaging endpoints/methods. Users copy/edit drafts and optionally mark `mark_sent_manually=true`.
- Gated by `FEATURE_OUTREACH_ENABLED` (default `false`): returns `503 FEATURE_DISABLED` on `API-014` without touching DB or upstream services when disabled. `EVT-007` data wipe remains active even when the flag is `false`.

## Use Cases & Contracts
- **`UC-017` (`API-014`):** `POST /v1/outreach/discover` (`201 Created`, `Idempotency-Key` supported).
- **`UC-018` (`API-014`):** `GET /v1/outreach/{id}`, `PATCH /v1/outreach/{id}` (updates `draft_message` 10..2000 chars and/or sets `sent_manually_at` + logs to `SVC-004` notes), `DELETE /v1/outreach/{id}` (`200 OK`, discards draft with zero effect on `TrackedApplication`).
- **Events:** Consumes `EVT-007` (`workspace.data_clear_requested.v1` -> `DELETE` + `VACUUM`) idempotently via `processed_events` on `POST /internal/events`.
- **Datastore (`DB-007`):** Isolated SQLite WAL (`data/outreach/service.db`) containing `outreach_drafts` (index on `tracked_application_id`), `processed_events`, and `outreach_idempotency`, managed via Alembic batch migrations.

## Configuration Keys
- `OUTREACH_HOST` (default `127.0.0.1`), `OUTREACH_PORT` / `OUTREACH_SERVICE_PORT` (default `8007`)
- `OUTREACH_DB_PATH` (default `data/outreach/service.db`), `FEATURE_OUTREACH_ENABLED` (default `false`)
- `OUTREACH_CONTACT_PROVIDER` (`fake` | `public_search`, default `fake`), `OUTREACH_CONTACT_API_KEY` (via `PORT-007 SecretStore`), `OUTREACH_CONTACT_SEARCH_URL`, `OUTREACH_CONTACT_TIMEOUT_SECONDS` (default `10.0`)
- `AI_PROVIDER` (`fake` | `gemini` | `openai` | `anthropic` | `ollama`, default `fake`), `AI_MODEL`, `AI_API_KEY`, `OLLAMA_BASE_URL`, `LLM_TIMEOUT_SECONDS` (default `90.0`)
- `PROFILE_SERVICE_URL` (default `http://127.0.0.1:8001`), `TRACKER_SERVICE_URL` (default `http://127.0.0.1:8004`), `PROMPTS_DIR`
- `JOBGERS_SESSION_SECRET`, `LOG_LEVEL` / `JOBGERS_LOG_LEVEL`, `CORS_ALLOWED_ORIGINS` / `CORS_ORIGINS`

## Failure & Security Behaviour
- `FEATURE_OUTREACH_ENABLED=false` → `503 FEATURE_DISABLED`; missing application → `404 APPLICATION_NOT_FOUND`; missing draft → `404 OUTREACH_NOT_FOUND`; invalid draft length → `422 VALIDATION_ERROR`.
- `X-Jobgers-Session` enforced on `/v1/*` and `/internal/events` (`SEC-001`); `X-Correlation-ID` propagated; contact details, draft text, and API keys are never logged (`SEC-002`, `SEC-006`); `/metrics` exposes `jobgers_outreach_discover_total{contact_found=...}` (`MET-005`).
