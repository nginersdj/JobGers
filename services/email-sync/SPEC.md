# Service Specification: `email-sync-service` (`SVC-005`)

- **Local Address:** `http://127.0.0.1:8005` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-005`, §9.2 `EmailConnection` & `EmailScanEvent`, §9.3 `SM-005` & `SM-006`, §11 `API-011`–`API-012`, `EVT-003`/`004`/`006`/`007`, §12.1 `PORT-003`, §12.4 `INT-005`, §13 `SEC-004`, §17.3 `SVC-005`, `RISK-T05`)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; reads active tracked applications from `SVC-004` (`API-009` via `TrackerClient`), reads mailboxes exclusively via read-only `PORT-003 EmailReader`, publishes `EVT-003`/`004`/`006` via `PORT-006 EventBus`, and consumes `EVT-007` on `POST /internal/events`.

## Responsibility & Non-Responsibilities
- Manages strictly read-only email connection metadata (`ImapReadOnlyAdapter` using `imaplib.IMAP4_SSL` `readonly=True` + `BODY.PEEK`, `GmailOAuthAdapter` using `httpx` with `gmail.readonly` scope only, and `FakeReadOnlyInbox` for deterministic tests).
- Scans recent inbox headers and minimized snippets (`<=400` chars, `NFR-003`) within the configured lookback window (`EMAIL_LOOKBACK_DAYS=30`), deduplicated by RFC 822 `Message-ID` (`UNIQUE(provider_message_id)`).
- Classifies messages using rules-first company/role matching + optional `PORT-001` classifier while enforcing `BR-006` and `EC-003`: `AutoMatched` ONLY when `confidence >= 0.85` AND `candidate_count == 1` (or unambiguous role match) AND `detected_status is not None`; multi-role same-company ambiguity or low confidence ALWAYS routes to `NeedsReview` (`EVT-004`).
- Must NOT send, reply, modify, delete, or mutate flags (`\Seen`) on any email (`SEC-004`, `NFR-007`), and must NEVER store passwords or OAuth tokens in `DB-005` (`SEC-002`).

## Use Cases & Contracts
- **`UC-012` (`API-011`):** `GET/PUT/DELETE /v1/email/connection` (verifies read-only login via `PORT-003.test_connection()`, persists non-secret metadata, wipes row on disconnect and returns `Disconnected`).
- **`UC-013` (`API-011`):** `POST /v1/email/check` returning `{auto_updated, ambiguous_flagged, ignored}`. On `EmailAuthExpiredError`, transitions `SM-006 -> Expired`, emits `EVT-006` (`COM-004`), returns `401 EMAIL_AUTH_EXPIRED`, and leaves tracker untouched (`FR-008.AC3`).
- **`UC-014` (`API-012`):** `GET /v1/email/ambiguous` (cursor pagination, default 25) and `POST /v1/email/ambiguous/{id}/resolve` (`action=assign|dismiss` enforcing `SM-005`; `assign` emits `EVT-003` with `manual=true`).
- **Events:** Publishes `EVT-003` (`email.status_detected.v1`) to `SVC-004` + `SVC-006`, `EVT-004` (`email.ambiguous_flagged.v1`) to `SVC-006`, `EVT-006` (`system.integration_issue.v1`) to `SVC-006`; consumes `EVT-007` (`workspace.data_clear_requested.v1` -> `DELETE` + `VACUUM`) idempotently via `processed_events`.
- **Datastore (`DB-005`):** Isolated SQLite WAL (`data/email-sync/service.db`) containing `email_connections`, `email_scan_events`, `outbox_events`, and `processed_events`, managed via Alembic batch migrations.

## Configuration Keys
- `EMAIL_SYNC_HOST` / `EMAIL_SERVICE_HOST` (default `127.0.0.1`), `EMAIL_SYNC_PORT` / `EMAIL_SERVICE_PORT` (default `8005`)
- `EMAIL_SYNC_DB_PATH` / `EMAIL_DB_PATH` (default `data/email-sync/service.db`)
- `EMAIL_ADAPTER` (`imap` | `gmail_oauth` | `fake`), `IMAP_FOLDER` (default `INBOX`), `EMAIL_IMAP_HOST`, `EMAIL_IMAP_PORT` (default `993`), `EMAIL_IMAP_USERNAME`
- `EMAIL_LOOKBACK_DAYS` (default `30`), `EMAIL_CONFIDENCE_THRESHOLD` (default `0.85`)
- `TRACKER_SERVICE_URL` (default `http://127.0.0.1:8004`), `NOTIFICATION_SERVICE_URL` (default `http://127.0.0.1:8006`)
- `JOBGERS_SESSION_SECRET`, `LOG_LEVEL` / `JOBGERS_LOG_LEVEL`, `CORS_ORIGINS` / `CORS_ALLOWED_ORIGINS`

## Failure & Security Behaviour
- Auth expired/failed → `401 EMAIL_AUTH_EXPIRED` (`SM-006 -> Expired`, `EVT-006`, tracker untouched); provider unreachable → `503 EMAIL_PROVIDER_UNREACHABLE`; missing scan event → `404 EMAIL_EVENT_NOT_FOUND`; invalid `SM-005` transition → `409 INVALID_EMAIL_REVIEW_TRANSITION`; invalid `SM-006` transition → `409 INVALID_CONNECTION_TRANSITION`; missing `tracked_application_id` on `assign` → `422 APPLICATION_ID_REQUIRED`.
- `X-Jobgers-Session` enforced on `/v1/*` and `/internal/events` (`SEC-001`); `X-Correlation-ID` propagated; email bodies, snippets, subjects, email addresses, passwords, and tokens are never logged (`SEC-002`); `EVT-007` performs full wipe + `VACUUM` (`SEC-005`).
