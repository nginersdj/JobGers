# Service Specification: `tracker-service` (`SVC-004`)

- **Local Address:** `http://127.0.0.1:8004` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-004`, §9.2 `TrackedApplication`, §9.3 `SM-004`, §11 `API-009`–`API-010`, `EVT-003`/`EVT-005`/`EVT-007`, §17.3 `SVC-004`)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; marks jobs `Applied` on `SVC-002` (`API-006` via `DiscoveryClient`) and snapshots pack metadata from `SVC-003` (`API-008` via `PackClient`); consumes `EVT-003` and `EVT-007` on `POST /internal/events`; publishes `EVT-005` via `PORT-006 EventBus`.

## Responsibility & Non-Responsibilities
- Stores confirmed applications (`FR-007`, `BR-004`) as independent rows per applied role even when multiple roles belong to the same company (e.g., Swiggy Data Engineer + Swiggy Analytics Engineer).
- Supports manually logged external applications (`job_listing_id=None`, `application_pack_id=None`).
- Enforces `SM-004` status progression (`Applied -> UnderReview -> Interview -> Offer/Rejected`, plus `Withdrawn`), protecting against out-of-order older `EVT-003` email regressions (appending a timeline note only) while permitting explicit `manual_override=true` edits.
- Exports complete or date-filtered tracker data as `.xlsx` (`openpyxl 3.1.5`) or `.csv` (`FR-007.AC3`, `DEC-022`).
- Computes response-rate insights and 14-day silent `Applied` follow-up reminders (`FR-011.AC1`–`AC2`), always serving `200 OK` on `GET /v1/insights` with `min_threshold_met=false` when `<5` tracked apps exist, and emitting `EVT-005` (`tracker.silent_followup_due.v1`).
- Must NOT read email inboxes directly or auto-insert unconfirmed jobs (`BR-004`).

## Use Cases & Contracts
- **`UC-009` (`API-009`):** `POST /v1/applications` (`Idempotency-Key` supported, snapshots `API-008` pack metadata, syncs `API-006` status=`Applied`).
- **`UC-010` (`API-009` & `API-010`):** `GET /v1/applications` (status filter, FTS5 `q` search, cursor pagination default 50), `PATCH /v1/applications/{id}` (`manual_override` supported), `DELETE /v1/applications/{id}`, `GET /v1/applications/export?format=xlsx|csv`.
- **`UC-011` (`API-010`):** `GET /v1/insights` (always `200 OK`, returns `min_threshold_met`, `by_status`, `response_rate_pct`, `silent_applications`, and emits `EVT-005`).
- **Events:** Consumes `EVT-003` (`email.status_detected.v1`) and `EVT-007` (`workspace.data_clear_requested.v1` -> `DELETE` + `VACUUM`) idempotently via `processed_events` on `POST /internal/events`. Publishes `EVT-005` (`tracker.silent_followup_due.v1`) via `outbox_events` and `PORT-006 EventBus`.
- **Datastore (`DB-004`):** Isolated SQLite WAL + FTS5 (`data/tracker/service.db`) containing `tracked_applications`, `tracked_applications_fts` (AI/AD/AU triggers on `company, role_title, notes`), `outbox_events`, `processed_events`, and `application_idempotency`, managed via Alembic batch migrations.

## Configuration Keys
- `TRACKER_HOST` (default `127.0.0.1`), `TRACKER_PORT` / `TRACKER_SERVICE_PORT` (default `8004`)
- `TRACKER_DB_PATH` (default `data/tracker/service.db`), `TRACKER_SILENT_DAYS` (default `14`)
- `FEATURE_INSIGHTS_ENABLED` (default `false`)
- `DISCOVERY_SERVICE_URL` (default `http://127.0.0.1:8002`), `PACK_SERVICE_URL` (default `http://127.0.0.1:8003`), `NOTIFICATION_SERVICE_URL` (default `http://127.0.0.1:8006`)
- `JOBGERS_SESSION_SECRET`, `LOG_LEVEL` / `JOBGERS_LOG_LEVEL`, `CORS_ORIGINS` / `CORS_ALLOWED_ORIGINS`

## Failure & Security Behaviour
- Missing application → `404 APPLICATION_NOT_FOUND`; illegal `SM-004` transition without `manual_override=true` → `409 INVALID_STATUS_TRANSITION`; invalid export format → `400 UNSUPPORTED_FORMAT`; export failure → `500 EXPORT_FAILED`.
- `X-Jobgers-Session` enforced on `/v1/*` and `/internal/events` (`SEC-001`); `X-Correlation-ID` propagated; `notes`, email subjects/snippets, and secrets are never logged (`SEC-002`); `EVT-007` performs full wipe + `VACUUM` (`SEC-005`).
