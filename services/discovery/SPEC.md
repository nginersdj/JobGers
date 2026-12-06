# Service Specification: `discovery-service` (`SVC-002`)

- **Local Address:** `http://127.0.0.1:8002` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-002`, §9.2 `JobSource` & `JobListing`, §9.3 `SM-001` & `SM-002`, §9.4, §11 `API-004`–`API-006` & `EVT-001`/`002`/`006`/`007`, §17.3 `SVC-002`)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; reads `SVC-001` search preferences via `API-001` (`ProfileClient` port) and emits `EVT-001`, `EVT-002`, `EVT-006` via `PORT-006` Transactional Outbox.

## Responsibility & Non-Responsibilities
- Manages up to 50 watched job sources (`apify_linkedin`, `apify_naukri`, `greenhouse`, `lever`, `ashby`, `career_page`) with `SM-001` 5-failure circuit breaker (`FR-002`), wired via `PORT-002` (`RecordedFixtureJobSource` when `DISCOVERY_SOURCE_MODE=fake`, or `build_job_source_registry()` real `INT-002`..`INT-004` adapters when `DISCOVERY_SOURCE_MODE=live`).
- Executes strictly manual-triggered job discovery (`POST /v1/discovery/fetch`, `BR-003`) with single-run mutex, per-source 30s timeout + 3 retries, incremental per-source DB saves (`EC-001`), and `DISCOVERY_DAILY_TARGET_MAX` (default `30`).
- Enforces 60-day cross-source deduplication (`BR-002`) using canonical URL SHA-256 and normalized composite key (`company|title|location`), preferring official ATS (`greenhouse`, `lever`, `ashby`) on same-run tie (`EC-002`).
- Serves the Daily Feed (`API-006`) with cursor pagination (`default=30`), SQLite FTS5 search, `SM-002` triage (`Approve`, `Skip`, `Undo/Restore -> New`), and 14-day auto-archive (`BR-005`).
- Must NOT generate application packs, send outreach, or run scheduled background job fetches (`BR-003`).

## Use Cases & Contracts
- **`UC-004` (`API-004`):** `GET/POST/PATCH/DELETE /v1/sources` (`Idempotency-Key` on `POST`, max 50 sources).
- **`UC-005` (`API-005`):** `POST /v1/discovery/fetch` (`202 Accepted`) & `GET /v1/discovery/runs/{run_id}` (ephemeral `FetchRun`).
- **`UC-006` (`API-006`):** `GET /v1/jobs` & `PATCH /v1/jobs/{id}/status` + startup/daily `BR-005` auto-archive.
- **Events:** Publishes `EVT-001` (`discovery.fetch_completed.v1`), `EVT-002` (`discovery.job_approved.v1`), `EVT-006` (`system.integration_issue.v1`); consumes `EVT-007` (`workspace.data_clear_requested.v1`) on `POST /internal/events`.
- **Datastore (`DB-002`):** Isolated SQLite WAL + FTS5 (`data/discovery/service.db`) containing `job_sources`, `job_listings`, `job_listings_fts`, `outbox_events`, `processed_events`, and `source_idempotency`, managed via Alembic batch migrations.

## Configuration Keys
- `DISCOVERY_HOST` (default `127.0.0.1`)
- `DISCOVERY_PORT` / `DISCOVERY_SERVICE_PORT` (default `8002`)
- `DISCOVERY_DB_PATH` (default `data/discovery/service.db`)
- `DISCOVERY_DAILY_TARGET_MAX` (default `30`)
- `DISCOVERY_DEDUP_DAYS` (default `60`)
- `DISCOVERY_ARCHIVE_DAYS` (default `14`)
- `DISCOVERY_SOURCE_MODE` (`fake` | `live`, default `fake` — `RecordedFixtureJobSource` vs `PORT-002` adapters)
- `APIFY_API_TOKEN`, `APIFY_LINKEDIN_ACTOR_ID`, `APIFY_NAUKRI_ACTOR_ID` (`INT-002`, read via `PORT-007 SecretStore`)
- `PROFILE_SERVICE_URL` (default `http://127.0.0.1:8001`)
- `NOTIFICATION_SERVICE_URL` (default `http://127.0.0.1:8006`)
- `PACK_SERVICE_URL` (default `http://127.0.0.1:8003`)
- `JOBGERS_SESSION_SECRET`, `LOG_LEVEL` / `JOBGERS_LOG_LEVEL`, `CORS_ALLOWED_ORIGINS`

## Failure & Security Behaviour
- Source > 50 → `422 MAX_SOURCES_EXCEEDED`; duplicate URL → `409 DUPLICATE_SOURCE_URL`; invalid URL (`SEC-007`) → `422 UNREACHABLE_SOURCE_URL`.
- Concurrent fetch → `409 FETCH_ALREADY_RUNNING`; no active sources → `422 NO_ACTIVE_SOURCES`; illegal `SM-001`/`SM-002` transition → `409 INVALID_SOURCE_TRANSITION` / `409 INVALID_LISTING_TRANSITION`.
- `X-Jobgers-Session` enforced on `/v1/*` and `/internal/events` (`SEC-001`); `X-Correlation-ID` propagated; zero PII/secrets logged (`SEC-002`).
