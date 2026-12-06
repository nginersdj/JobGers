# Service Specification: `profile-service` (`SVC-001`)

- **Local Address:** `http://127.0.0.1:8001` (bind `127.0.0.1` only — `SEC-001`)
- **Authoritative Reference:** `documents/PRD-Tech/jobgers-Tech-PRD.md` (§8.2 `SVC-001`, §9.2, §11, §13, §17.3)
- **Architecture:** Hexagonal (`domain/` -> `application/` -> `ports/` <- `adapters/`, `api/`)
- **Boundary Rule:** Zero cross-service imports; communicate only via `/contracts` HTTP/events.

## Responsibility & Non-Responsibilities
- Parses, validates, and persists the user's extended master resume (`.pdf`, `.docx`, `.txt`, `.md`, or raw text, ≤10 MB with magic-byte validation) as atomic `ResumeBullet` items with stable UUIDv7 IDs (`BR-001`).
- Stores India job search preferences (`FR-001`, `NFR-005`).
- Triggers and verifies the `<5s` cascading `Clear All Personal Data` saga (`API-003`, `EVT-007`, `FR-009.AC2`, `NFR-003`).
- Must NOT fetch jobs, generate tailored resumes, or store tracker/email records.

## Use Cases & Contracts
- **`UC-001`:** Upload/parse/save master resume & India preferences (`FR-001.AC1`, `FR-001.AC2`).
- **`UC-002`:** Edit/reorder individual `ResumeBullet` points while preserving canonical UUIDv7 IDs (`BR-001`).
- **`UC-003`:** Trigger cascading workspace-wide personal data clear (`FR-009.AC2`, `NFR-003`).
- **Public APIs:** `API-001` (`GET/PUT /v1/profile`), `API-002` (`POST /v1/profile/resume/upload`), `API-003` (`POST /v1/data/clear-all`), `/healthz`, `/readyz`, `/metrics`.
- **Events:** Publishes `EVT-007` (`workspace.data_clear_requested.v1`) via synchronous `4s` HTTP fan-out to configured peer `/internal/events` targets and optional `PORT-006` `EventBus`.
- **Datastore (`DB-001`):** Isolated SQLite WAL (`data/profile/service.db`) + local blobs (`data/blobs/profile/`), managed via Alembic batch migrations.

## Configuration Keys
- `PROFILE_PORT` (default `8001`), `PROFILE_HOST` (default `127.0.0.1`)
- `PROFILE_DB_PATH` (default `./data/profile/service.db`)
- `PROFILE_BLOB_DIR` (default `./data/blobs/profile`)
- `PROFILE_MAX_UPLOAD_MB` (default `10`)
- `PEER_CLEAR_URLS` (comma-separated `service=url` or `url` targets for `EVT-007`)
- `JOBGERS_SESSION_SECRET`, `JOBGERS_LOG_LEVEL`, `CORS_ALLOWED_ORIGINS`

## Failure & Security Behaviour
- `>10 MB` resume upload → `413 FILE_TOO_LARGE` (`EC-004`, `SEC-007`); empty/corrupt/bad-magic resume → `422 INVALID_RESUME_FILE` (`FR-001.AC2`), always preserving existing saved preferences and bullets.
- `API-003` without `{confirm: true}` → `400 CONFIRMATION_REQUIRED`; unreachable peer on fan-out → `500 PARTIAL_CLEAR_ERROR` naming unreachable peers for retry.
- `X-Jobgers-Session` enforced on `/v1/*` (`SEC-001`); zero PII (`email`, `phone`, `resume_text`, `content_text`) logged (`SEC-002`).
