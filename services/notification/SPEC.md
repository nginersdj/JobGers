# Service Specification: `notification-service` (`SVC-006`)

- **Local Address:** `http://127.0.0.1:8006` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-006`, §9.2 `Notification`, §11 `API-013` & `EVT-001`/`003`..`007`, §17.3 `SVC-006`)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; pure event consumer and UI read API with zero outbound HTTP, email, SMS, or push calls (`FR-009.AC1`).

## Responsibility & Non-Responsibilities
- Consumes domain events (`EVT-001`, `EVT-003`, `EVT-004`, `EVT-005`, `EVT-006`, `EVT-007`) via `POST /internal/events` with strict `event_id` idempotency.
- Enforces PRD communication frequency caps (`COM-001`–`COM-005`) and builds plain-language notification copy with in-app `target_route` deep links (`FR-009.AC1`).
- Serves the in-product notification center (`API-013`: list with unread count and cursor pagination, dismiss, mark all read) within `<200 ms` (`NFR-001`).
- Prunes notifications older than `NOTIFICATION_RETENTION_DAYS` (default `90`) and wipes all tables + `VACUUM` immediately on `EVT-007` (`SEC-005`).
- Must NOT send external emails, SMS, push notifications, or call other services.

## Use Cases & Contracts
- **`UC-015`:** Record, deduplicate, batch, and throttle in-product notifications (`FR-009.AC1`, `COM-001`–`COM-005`, `EVT-007`).
- **`UC-016`:** List active notifications with unread count and cursor pagination (`default=30`), dismiss individual notifications, and mark all active notifications read.
- **Public API (`API-013`):**
  - `GET /v1/notifications?unread_only=false&limit=30&cursor=...`
  - `PATCH /v1/notifications/{id}/dismiss`
  - `POST /v1/notifications/read-all`
  - `POST /internal/events` (accepts `OutboxEvent` envelope and flat `EVT-007` fan-out payload)
  - `GET /healthz`, `GET /readyz`, `GET /metrics`
- **Datastore (`DB-006`):** Isolated SQLite WAL (`data/notification/service.db`) containing `notifications`, `dedup_windows`, and `processed_events`, managed via Alembic batch migrations.

## Configuration Keys
- `NOTIFICATION_HOST` (default `127.0.0.1`)
- `NOTIFICATION_PORT` / `NOTIFICATION_SERVICE_PORT` (default `8006`)
- `NOTIFICATION_DB_PATH` (default `data/notification/service.db`)
- `NOTIFICATION_RETENTION_DAYS` (default `90`)
- `JOBGERS_SESSION_SECRET` (default `dev-local-session`)
- `LOG_LEVEL` / `JOBGERS_LOG_LEVEL` (default `INFO`)
- `CORS_ALLOWED_ORIGINS` (default `http://127.0.0.1:3000`)

## Failure & Security Behaviour
- Duplicate `event_id` or `source_event_id` returns `200 OK` idempotently without inserting duplicate rows.
- Missing notification on dismiss returns `404 NOTIFICATION_NOT_FOUND` (`application/problem+json`).
- Invalid pagination cursor returns `400 INVALID_CURSOR` (`application/problem+json`).
- `X-Jobgers-Session` enforced on `/v1/*` and `/internal/events` (`SEC-001`); `X-Correlation-ID` propagated in responses and structured logs; zero PII/secrets logged (`SEC-002`).
