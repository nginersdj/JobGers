---
doc_type: tech_doc
doc_id: TECH
template_version: 2
product_name: "Jobgers"
version: 0.1
status: ready-for-next-stage
created: 2026-12-03
updated: 2026-12-03
source_of_truth: true
upstream:
  prd_file: documents/PRD-Non-Tech/jobgers-PRD.md
  prd_version: "0.1"
architecture_style: microservices
deployment_topology: "single-bundle"
runtime_model: "local-web-app"
decision_register:
  total: 30
  decided: 30
  undecided: 0
handoff:
  next_agent: planner
  blocking_questions: []
  counts:
    adrs: 8
    services: 7
    datastores: 7
    entities: 10
    state_machines: 6
    data_flows: 5
    apis: 14
    events: 7
    ports: 7
    integrations: 6
    open_questions: 0
---

> **Purpose:** after this document is approved, **no architectural decision should be left for the coding stage**. A coding agent that reads only this file (plus the one service spec it is working on) must know: what to build with, how to structure code, where data lives, how pieces talk, how to prove a piece is finished, and how to swap external providers.
> **Rules:** every decision states *why*, alternatives, and the PRD IDs it satisfies. Never decide product questions here: raise a `Q-` and send it back. Pin exact versions. Unknowns are `Q-`/`ASM-`, never silent.

---

# 0. How agents must use this document

## 0.1 Reading order
1. §2 Decision register → 2. §4 Service decomposition and deployment topology → 3. §7 Code architecture → 4. The spec of the service being worked on (§8) → 5. Its data (§9), flows (§10), interfaces (§11), ports (§12) → 6. Its completion contract (§17).

## 0.2 Operating rules for implementation agents
- Do not introduce a technology, library, datastore, service or pattern that is not in this document. If one is needed → raise `Q-T…` and stop that task.
- Do not change a contract (API/EVT/schema/port) without a new ADR and a version bump of this document.
- Stay within your service boundary: no importing another service's internals, no reading another service's datastore.
- A task is complete only when the service's **Completion Contract (§17.3)** is satisfied and evidence is recorded.
- When this document and the code disagree, this document wins; fix the code or open a change request.

## 0.3 Change control
| Change type | Allowed by | Required |
|---|---|---|
| Typo / clarification | any agent | PR / commit note |
| New library inside an approved layer | planner/architect | ADR + §6 update |
| Contract or schema change | architect agent + human approval | ADR, version bump, migration plan, impact list |
| Boundary / datastore / architecture-style change | human approval | ADR, full impact analysis |

---

# 1. Inputs and drivers

## 1.1 Product summary (≤10 lines, technical framing)
Jobgers is a strictly single-user, local-first personal desktop web workspace (`local-web-app`, `single-bundle` microservices) for an active job seeker in India. It separates a React 19 desktop SPA (`apps/web-ui`) from 6 MVP Python/FastAPI microservices (`profile-service`, `discovery-service`, `pack-service`, `tracker-service`, `email-sync-service`, `notification-service`) plus 1 Next-slice microservice (`outreach-service`). Each service owns an isolated SQLite (WAL) database file and communicates exclusively over localhost HTTP contracts and a transactional-outbox HTTP event bus. External capabilities—model-agnostic cloud/local LLMs, Apify LinkedIn/Naukri scrapers, public ATS APIs (Greenhouse/Lever/Ashby), polite career-page parsers, read-only IMAP/Gmail email readers, and Tectonic LaTeX PDF compilation—sit behind hexagonal ports with deterministic fakes and contract tests.

## 1.2 PRD gaps and how this document resolves them
| PRD gap / question | Resolution here | Decision ID | Needs PRD update? |
|---|---|---|---|
| Platform / OS targets undefined beyond "desktop" (`NFR-008`) | `local-web-app` packaged as a single local bundle (Docker Compose / local launcher) opening in modern desktop browsers on Windows 11, macOS 13+, and Linux (Ubuntu 22.04+). | DEC-002 | yes (clarify OS list & browser-opened workspace in `NFR-008`) |
| AI processing vs. privacy (`NFR-003` vs. `FR-005`/`FR-008`) | Fully model-agnostic `LLMProvider` port (`PORT-001`): user swaps between Cloud BYOK (Gemini/OpenAI/Anthropic) and local Ollama purely via `.env` config; data minimisation strips unnecessary PII before cloud calls. | DEC-012 | yes (note optional BYOK cloud vs. local AI choice in `NFR-003`) |
| Email provider(s) unspecified (`FR-008`, `DEP-002`) | `EmailReader` port (`PORT-003`) defaults to Read-Only IMAP over TLS (App Password — works with Gmail, Outlook, Yahoo, Zoho with zero OAuth expiry) plus optional `GmailOAuthAdapter`. | DEC-014 | yes (list IMAP / Gmail / Outlook support in `FR-008`) |
| LinkedIn ToS / Naukri source expansion (`FR-002`, `FR-003`, `RISK-001`) | Dual connector setup on `PORT-002`: Apify Actors for LinkedIn & Naukri + official public ATS APIs (Greenhouse/Lever/Ashby) & polite HTML/JSON-LD career-page parser + manual JD paste fallback. | DEC-013 | yes (add Naukri alongside LinkedIn/Greenhouse in `FR-002` if desired; see `ASM-T02`) |
| Backup & restore when switching machines (`NFR-003`, `FR-007`) | Versioned `.zip` workspace backup/restore of all service SQLite DBs + blobs + manifest, alongside tracker `.xlsx`/`.csv` export and `<5s` cascading full delete. | DEC-023 | no |
| Update distribution for shared personal copies (`NFR-006`, `ASM-002`) | Local-first `git pull` + `make update` (auto-backs up DBs before Alembic migrations, auto-restores on failure); hosted CI/CD deferred until external peer distribution. | DEC-021 | no |

## 1.3 Architecture drivers
| Driver | Source (PRD ID) | Value | Architectural impact |
|---|---|---|---|
| Users / scale now, 1 yr, 3 yrs | NFR-006 | 1 user/copy; 20–30 jobs/day (~900/mo), ≤500 tracked apps; 1 → 10 → 50 independent copies | Zero multi-tenancy; single-bundle local deployment; 1 SQLite WAL file per service; no external message broker container needed. |
| Latency / throughput | NFR-001 | Fetch ≤10 min; Pack generation ≤2 min; UI nav ≤3s (p95); 0% fabricated claims; ≥95% dedup | Async non-blocking background jobs inside `discovery-service` & `pack-service`; deterministic post-generation `BR-001` verifier; indexed 60-day dedup keys. |
| Privacy & compliance | NFR-003, NFR-007 | 100% single-user isolation, read-only email, immediate deletion (<5s), India DPDP alignment | Localhost-only (`127.0.0.1`) binding; read-only IMAP/OAuth; cascading delete event; local-only data storage with configurable local Ollama option. |
| Availability / offline | NFR-002 | Offline viewing of saved feed/tracker; online required only for fetch, LLM, email check | All state persisted locally in per-service SQLite + local blobs; React SPA served locally with graceful offline banners on external actions. |
| Budget / running cost ceiling | ASM-T01 | $0 hosting; ≤$10/mo optional Cloud LLM BYOK; Apify $5/mo free credit tier (or $0 with local Ollama) | Single-bundle local execution; per-call LLM token/cost logging and configurable monthly budget cap (`DEC-027`). |
| Team size & skills (humans + agents) | ASM-T03 | 1 solo developer + AI coding agents | Single backend language (Python 3.13 + FastAPI) across all services, strict static typing, hexagonal skeletons (`tools/new-service`), small service size budgets. |

## 1.4 Constraints
| ID | Constraint | Impact |
|---|---|---|
| ASM-T01 | Zero cloud hosting budget ($0/mo infrastructure); optional user-supplied LLM/Apify keys capped via local budgets | Enforces `local-web-app` + `single-bundle` on user's machine; no managed cloud DBs or hosted queues. |
| ASM-T02 | Product owner requested Naukri support via Apify alongside LinkedIn (`DEC-013`) | `PORT-002` ships an `ApifyNaukriAdapter` alongside `ApifyLinkedInAdapter`; upstream `jobgers-PRD.md` should be updated to include Naukri in `FR-002` when convenient. |
| ASM-T03 | Solo developer + coding agents maintaining all services; hosted CI/CD deferred for local MVP (`DEC-021`) | All quality gates run locally via `make check` and pre-commit hooks; every service stays ≤25 files / ≤2,500 LOC. |
| ASM-T04 | Secrets stored in local gitignored `.env` (`0600`) for MVP (`DEC-016`) | Wrapped behind `PORT-007 SecretStore` so OS keychain (`keyring`) can be swapped in with zero core changes when sharing with peers. |
| ASM-T05 | Fixed `architecture_style: microservices` | All 7 services maintain independent DBs, contracts, tests, and localhost HTTP boundaries even inside the single local bundle. |

---

# 2. Decision register (mandatory checklist: every row must be `decided` before approval)

> The architect must fill every category. `N/A` needs a reason. This is the guarantee that nothing is left for the coding stage.

| ID | Category | Decision (one line) | ADR | Status |
|---|---|---|---|---|
| DEC-001 | Service decomposition: which services exist and why (style fixed = microservices) | 6 MVP backend services (`profile`, `discovery`, `pack`, `tracker`, `email-sync`, `notification`) + 1 Next-slice (`outreach`) + separate React frontend (`apps/web-ui`). | ADR-001 | decided |
| DEC-002 | Runtime & packaging model, OS targets | `local-web-app` launched via Docker Compose / local launcher on Windows 11, macOS 13+, Linux Ubuntu 22.04+, opened in modern desktop browser (≥1280×720). | ADR-002 | decided |
| DEC-003 | Backend language + framework + version | Python `3.13.3` + FastAPI `0.165.0` + Pydantic `2.14.4` + `uv` `0.13.12`. | ADR-003 | decided |
| DEC-004 | Frontend/UI framework + version | React `19.0.0` + TypeScript `5.8.0` + Vite `8.4.0` + Tailwind CSS `4.3.0`. | ADR-003 | decided |
| DEC-005 | Primary datastore type + engine + version | SQLite `3.47.2` (WAL mode, bundled with Python 3.13) — 1 isolated DB file per service. | ADR-004 | decided |
| DEC-006 | Secondary stores (cache, search, queue, file/blob) | Local filesystem blob dir (`data/blobs/<svc>/`, 10 MB upload cap); SQLite FTS5 for search; no Redis cache needed at 1-user scale. | ADR-004 | decided |
| DEC-007 | Data modelling approach, ID strategy, migration tool | SQLAlchemy `2.1.9` + Alembic `1.20.1` (batch mode, expand→migrate→contract); UUIDv7 primary keys; deterministic normalized `BR-002` dedup key. | ADR-004 | decided |
| DEC-008 | Inter-service communication (sync/async, protocol, broker) | Local HTTP/REST (`httpx` `0.29.0`) for sync calls + Transactional Outbox with HTTP event delivery behind `PORT-006 EventBus` (no external broker container). | ADR-005 | decided |
| DEC-009 | Service/service boundaries and ownership | Split by business capability; single-writer per `DB-xxx`; zero direct cross-service imports; contract-only interaction via `/contracts`. | ADR-001 | decided |
| DEC-010 | Repo structure (mono/poly) and code layering pattern | Monorepo with Hexagonal/Clean Architecture (`domain`, `application`, `ports`, `adapters`, `api`), enforced via `import-linter` `2.11.0` & `dependency-cruiser` `18.9.0`. | ADR-003 | decided |
| DEC-011 | API style, contract language, versioning | Contract-first REST/JSON with OpenAPI `3.1.0` + JSON Schema Draft `2020-12` for events in `/contracts`; URL `/v1/...` + SemVer backward-compatible minors. | ADR-005 | decided |
| DEC-012 | AI/LLM provider abstraction + default provider(s) | Fully model-agnostic `PORT-001 LLMProvider` swapped purely via `.env` (`AI_PROVIDER`, `AI_MODEL`, per-task overrides) across Gemini/OpenAI/Anthropic cloud & local Ollama; default example `gemini` + deterministic `BR-001` verifier. | ADR-006 | decided |
| DEC-013 | Source-connector approach (job sources) + legal/ToS stance | Dual setup on `PORT-002`: Apify (`apify-client` `2.5.0`) for LinkedIn & Naukri + official public ATS JSON APIs (Greenhouse/Lever/Ashby) & polite HTML/JSON-LD parser + manual JD paste fallback. | ADR-007 | decided |
| DEC-014 | Email provider abstraction + auth approach | `PORT-003 EmailReader` defaulting to Read-Only IMAP over TLS (App Password — Gmail/Outlook/Yahoo/Zoho) + optional `GmailOAuthAdapter` (`gmail.readonly`). | ADR-007 | decided |
| DEC-015 | Authentication / authorization approach (or N/A + reason) | `N/A — strictly single-user local workspace (ASM-002, PER-001)`; services bind `127.0.0.1` only + per-launch random `X-Jobgers-Session` header for local CSRF/DNS-rebinding defense. | ADR-002 | decided |
| DEC-016 | Secrets & credential storage | Gitignored local `.env` (`0600` perms) accessed exclusively via `PORT-007 SecretStore` (swappable to OS keychain later with zero core changes); never stored in SQLite or logs. | ADR-002 | decided |
| DEC-017 | Background jobs, scheduling, concurrency model | In-process `asyncio` task runner inside each owning service; manual-trigger-only job discovery (`BR-003`); startup/daily check in `discovery-service` only for 14-day local auto-archive (`BR-005`). | ADR-005 | decided |
| DEC-018 | Error handling, retry, timeout, idempotency conventions | Typed domain errors → RFC 7807 `ProblemDetails` + PRD messages; timeouts 5s/30s/90s; 3x exponential backoff+jitter; `Idempotency-Key` & event-ID dedup; 5-failure circuit breaker per external adapter. | ADR-005 | decided |
| DEC-019 | Logging, metrics, tracing stack | `structlog` `26.1.0` structured JSON logs with `X-Correlation-ID` + PII scrubbing; local `/metrics` endpoint + business counters (`MET-001`–`MET-005`); one-click PII-free Debug Bundle `.zip`. | ADR-002 | decided |
| DEC-020 | Test frameworks, test layout, coverage gates | `pytest` `9.2.0` (≥85% domain/app coverage), `Vitest` `5.1.2`, `Playwright` `1.65.2` (+ axe-core WCAG), OpenAPI & port contract suites, `/evals` AI truthfulness & accuracy suite. | ADR-003 | decided |
| DEC-021 | CI/CD tooling and deployment/update mechanism | Hosted CI/CD `N/A — deferred for local-only MVP (ASM-T03)`; local `make check` + pre-commit quality gates; `make update` with automatic pre-migration `.zip` backup and rollback on failure. | ADR-002 | decided |
| DEC-022 | Document/PDF/file generation approach | LaTeX PDF compilation via **Tectonic `0.17.0`** (MIT) from Jinja2 `3.1.6` `.tex` templates behind `PORT-004 DocumentRenderer` + `.tex`/plain-text fallback (`FR-006.AC3`); `openpyxl` `3.1.5` for `.xlsx`/`.csv`. | ADR-008 | decided |
| DEC-023 | Backup, restore, export, data deletion approach | Versioned `.zip` workspace backup/restore (DBs + blobs + manifest); tracker `.xlsx`/`.csv` export (`FR-007`); cascading `data.clear_requested` event + verified wipe in <5s (`FR-009`, `NFR-003`). | ADR-004 | decided |
| DEC-024 | Dependency, version-pinning and licence policy | Exact pinned versions in `uv.lock` & `pnpm-lock.yaml`; SPDX allow-list (`MIT`, `Apache-2.0`, `BSD-2/3-Clause`, `ISC`, `MPL-2.0`); local `pip-audit` & `pnpm audit` gate. | ADR-003 | decided |
| DEC-025 | Lint/format/type-check rules | Python: `ruff` `0.16.0` + `pyright` `1.1.414` (strict); Frontend: `eslint` `9.20.0` + `prettier` `3.5.3` + `tsc --noEmit` (`strict: true`). | ADR-003 | decided |
| DEC-026 | Config management and environments | Single typed `pydantic-settings` `2.16.3` config object per service; precedence `defaults → .env → OS env vars`; per-service env prefix (`PROFILE_*`, `DISCOVERY_*`, etc.). | ADR-003 | decided |
| DEC-027 | Cost controls (AI usage, third-party quotas) | Per-call token/USD logging in `pack-service` & `email-sync-service`; configurable monthly soft/hard LLM cap (`AI_MONTHLY_BUDGET_USD=10.00`); Apify credit usage alert (`$5/mo` free tier). | ADR-006 | decided |
| DEC-028 | Deployment topology (single bundle vs per-service) and inter-service transport | **A. Single bundle** (`docker-compose.yml` / local process manifest); localhost HTTP/1.1 JSON on deterministic `127.0.0.1` ports (8001–8007, UI 3000). | ADR-002 | decided |
| DEC-029 | Per-service data isolation method (separate store vs separate schema) | Separate physical SQLite `.db` file and blob subfolder per service (`data/<service>/service.db`); OS/container volume mounts expose only a service's own folder. | ADR-004 | decided |
| DEC-030 | Service discovery, startup order, health checks within the chosen topology | Static `bundle-manifest.json` + `.env` base URLs (`http://127.0.0.1:8001`..`8007`); `/healthz` (liveness) & `/readyz` (DB migrated); ordered startup: core services → UI. | ADR-002 | decided |

---

# 3. Architecture decision records (ADRs)

## ADR-001: Microservices decomposition (6 MVP + 1 Next backend services + React UI)
- **Status:** accepted
- **Decision IDs:** [DEC-001, DEC-009] · **Satisfies:** [FR-001..FR-011, NFR-001, NFR-003, NFR-006]
- **Context:** Product owner fixed `architecture_style: microservices`. Jobgers has distinct workloads with different external failure modes (web scraping/Apify, LLM generation + LaTeX rendering, IMAP email scanning, notifications, and CRUD tracking).
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness (clear conventions, strong typing, good docs, small context) |
  |---|---|---|---|---|
  | A. 6 MVP backend services + 1 Next (`outreach`) + separate React UI | Isolates flaky scrapers, slow LLMs, and email auth; keeps `notification-service` extensible for future channels; each service fits 1 agent session. | 6 local processes/containers to wire via HTTP contracts. | Low–Medium | High — small bounded contexts (≤25 files/service). |
  | B. 5 MVP services (fold notifications into `tracker-service`) | 1 fewer process. | Couples cross-cutting notifications (`COM-001`–`COM-005`) to application tracking. | Low | Medium — mixed responsibilities in tracker. |
- **Decision:** Option A — 6 MVP services (`SVC-001`–`SVC-006`) + 1 Next-slice (`SVC-007`) + separate `apps/web-ui`.
- **Why:** Matches failure isolation (`RISK-001`, `DEP-002`), keeps each service within agent-workability budget, and lets `notification-service` add future channels cleanly.
- **Consequences / trade-offs:** Requires contract-first OpenAPI/JSON schemas in `/contracts` and outbox event delivery between services.
- **Revisit when:** Any service exceeds 25 files / 2,500 LOC or two services exchange >3 synchronous calls per user action.

## ADR-002: Single-bundle local web app deployment topology
- **Status:** accepted
- **Decision IDs:** [DEC-002, DEC-015, DEC-016, DEC-019, DEC-021, DEC-028, DEC-030] · **Satisfies:** [NFR-002, NFR-003, NFR-006, NFR-008, ASM-002]
- **Context:** Strictly single-user personal workspace (1 → 10 → 50 independent copies), desktop-only (`≥1280×720`), $0 hosting budget, offline viewing required.
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. Single-bundle `local-web-app` (Docker Compose / local launcher → browser) | $0 hosting, zero OS code-signing fees, trivial cross-OS (Win/Mac/Linux), true process/DB isolation per service. | User runs a local command instead of a signed `.exe`/`.dmg`. | Low | High — standard HTTP + Docker/local scripts. |
  | B. Tauri v2 desktop-installed with sidecar binaries | Native window & small RAM. | Per-OS binary compilation + annual Apple/Windows code-signing certs. | High | Medium — Rust + Python sidecar build complexity. |
  | C. Per-service cloud deployment | Independent cloud scaling. | Monthly hosting cost, multi-user auth needed, breaks local-only privacy. | High | Medium — cloud IaC overhead. |
- **Decision:** Option A — `single-bundle` `local-web-app` bound strictly to `127.0.0.1`.
- **Why:** Zero hosting/signing cost, 100% single-user data isolation (`NFR-003`), works offline for saved data (`NFR-002`), and preserves full microservices boundaries.
- **Consequences / trade-offs:** Hosted CI/CD deferred (`DEC-021`); local `make check` enforces quality gates; secrets live in gitignored `.env` behind `SecretStore` port (`ASM-T04`).
- **Revisit when:** Distribution exceeds 50 non-technical peers who require a signed double-click desktop installer.

## ADR-003: Python 3.13 + FastAPI backend and React 19 + TypeScript + Vite 8 frontend
- **Status:** accepted
- **Decision IDs:** [DEC-003, DEC-004, DEC-010, DEC-020, DEC-024, DEC-025, DEC-026] · **Satisfies:** [FR-001..FR-011, NFR-001, NFR-004, NFR-008]
- **Context:** Needs strong resume PDF/DOCX parsing, Apify/ATS scraping, LLM structured outputs, LaTeX orchestration, AND a responsive non-blocking WCAG 2.1 AA desktop UI with side-by-side editing and drawers.
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. Python 3.13/FastAPI backend + React 19/TS/Vite 8 frontend | Best Python parsing/AI/Apify ecosystem + full WCAG 2.1 AA non-blocking desktop SPA UX. | Two languages across backend & frontend. | Low–Medium | High — Pydantic v2 + strict TS + `ruff`/`pyright`. |
  | B. Python 3.13/FastAPI + Streamlit 1.67 frontend | 100% Python. | Script-rerun model clashes with non-blocking fetch (`FR-003`), live side-by-side editor (`FR-006`), notification drawers (`FR-009`), and WCAG focus order (`NFR-004`). | Low | Medium — fragile UI state in reruns. |
  | C. Node.js 22/Fastify + React 19 (all TypeScript) | Single language across repo. | Weaker native PDF/DOCX/LaTeX/Apify Python ecosystem. | Medium | High — unified TS toolchain. |
- **Decision:** Option A — Python `3.13.3` + FastAPI `0.165.0` for all backend services; React `19.0.0` + TypeScript `5.8.0` + Vite `8.4.0` + Tailwind `4.3.0` for `apps/web-ui`.
- **Why:** Delivers both best-in-class backend parsing/AI tooling and uncompromised non-blocking WCAG 2.1 AA desktop UX.
- **Consequences / trade-offs:** Repo maintains both `uv.lock` (Python) and `pnpm-lock.yaml` (Frontend) plus both `import-linter` and `dependency-cruiser`.
- **Revisit when:** Team requires native mobile apps (currently explicitly out of scope per `NFR-008`).

## ADR-004: Per-service SQLite WAL datastores + local blob storage
- **Status:** accepted
- **Decision IDs:** [DEC-005, DEC-006, DEC-007, DEC-023, DEC-029] · **Satisfies:** [NFR-002, NFR-003, NFR-006, FR-007, FR-009]
- **Context:** Each service must own its data exclusively (single-writer, zero shared datastores) at 1-user local scale with offline viewing and `<5s` full-data deletion.
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. SQLite `3.47.2` (WAL) — 1 DB file per service + local blobs | Zero DB server overhead, physical file-level isolation, instant `<5s` wipe, trivial `.zip` backup/restore, built-in FTS5. | Single-writer per file (fine for 1 user); Alembic batch mode needed for column alters. | Very low | High — zero-config local & in-memory/file test DBs. |
  | B. PostgreSQL 17 with private schema per service | Native JSONB & multi-writer concurrency. | Heavy local container, `pg_dump` backup complexity, overkill for 1 user. | Medium | Medium — requires running PG container for tests. |
- **Decision:** Option A — 1 SQLite WAL database file per service (`data/<service>/service.db`) via SQLAlchemy `2.1.9` + Alembic `1.20.1`.
- **Why:** Guarantees physical single-writer isolation with zero infrastructure bloat and meets `<5s` deletion and offline viewing effortlessly.
- **Consequences / trade-offs:** All migrations use Alembic `render_as_batch=True`.
- **Revisit when:** Product pivots to multi-user concurrent hosted SaaS (>1 writer per workspace).

## ADR-005: Local HTTP/REST + Transactional Outbox HTTP event delivery
- **Status:** accepted
- **Decision IDs:** [DEC-008, DEC-011, DEC-017, DEC-018] · **Satisfies:** [NFR-001, NFR-002, EC-001]
- **Context:** Services must communicate strictly over network contracts without direct code imports, while keeping the local bundle minimal (no extra broker container required for single-user local runs).
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. Local HTTP/REST (OpenAPI 3.1) + Transactional Outbox HTTP fan-out behind `PORT-006 EventBus` | Zero external broker container; at-least-once delivery via local outbox table; swappable to NATS/RabbitMQ later by adding 1 adapter. | Subscriber URLs listed in `bundle-manifest.json`. | Low | High — standard HTTP JSON, easy contract testing. |
  | B. NATS JetStream container | Native pub/sub & server-managed consumers. | Extra infrastructure container for a local single-user tool. | Low–Medium | Medium — extra broker dependency in dev/tests. |
- **Decision:** Option A — sync HTTP/REST (`httpx` `0.29.0`) + async Transactional Outbox over HTTP behind `PORT-006 EventBus`.
- **Why:** Zero extra broker runtime for local use while preserving durable outbox retries, idempotency, and future broker swap via port/adapter.
- **Consequences / trade-offs:** Every service includes a small `outbox_events` table and an `asyncio` outbox dispatcher loop (`1s` poll) with `Event-ID` idempotency on consumers.
- **Revisit when:** Jobgers moves to multi-host deployment or >3 services subscribe dynamically to high-throughput event streams.

## ADR-006: Model-agnostic `LLMProvider` port + deterministic `BR-001` truthfulness guard
- **Status:** accepted
- **Decision IDs:** [DEC-012, DEC-027] · **Satisfies:** [FR-005, FR-006, FR-008, FR-010, BR-001, MET-003, RISK-002]
- **Context:** User requires swapping freely between cloud LLMs (Gemini, OpenAI, Anthropic) and local Ollama purely via `.env` config, while guaranteeing 100% factual accuracy (0 invented resume claims).
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. Task-oriented `PORT-001 LLMProvider` + config-selected adapters (Gemini/OpenAI/Anthropic/Ollama) + deterministic claim-ID verifier | Zero vendor lock-in; swap cloud↔local in 2 `.env` lines; deterministic `BR-001` proof without relying on LLM self-critique. | Must maintain JSON-schema output parsing across adapters. | Low–Medium | High — deterministic fake adapter + `/evals` suite. |
  | B. Hard-coded single cloud SDK (e.g. OpenAI only) | Faster day-1 code. | Vendor lock-in, violates privacy/local-model requirement. | Low | Low — breaks provider-agnostic rule. |
- **Decision:** Option A — `PORT-001 LLMProvider` with `.env`-driven provider/model selection, per-task overrides, cost tracking, and deterministic `master_bullet_id` mapping verification.
- **Why:** Guarantees `BR-001` (0% fabricated claims) and lets the user switch cloud↔local without touching code.
- **Consequences / trade-offs:** Every generated resume bullet must reference an existing `ResumeBullet.id`; unmapped claims are rejected and retried once before failing safely.
- **Revisit when:** A new structured-output modality (e.g., direct PDF vision input) requires extending `PORT-001`.

## ADR-007: Dual job-source connectors (Apify + public ATS/HTML) and Read-Only IMAP email default
- **Status:** accepted
- **Decision IDs:** [DEC-013, DEC-014] · **Satisfies:** [FR-002, FR-003, FR-008, BR-003, BR-006, NFR-007, RISK-001, DEP-001, DEP-002]
- **Context:** LinkedIn restricts automated logged-in scraping; Greenhouse/Lever/Ashby offer public JSON APIs; Gmail `gmail.readonly` OAuth requires Google Cloud Console setup and 7-day Testing-mode re-auth (and MCP servers add an unnecessary LLM-host layer for a deterministic backend service).
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. `PORT-002`: Apify (`apify-client` `2.5.0`) for LinkedIn & Naukri + public ATS APIs & polite HTML parser; `PORT-003`: Read-Only IMAP default + optional Gmail OAuth | Avoids personal LinkedIn account ban; official ATS JSON is rock-solid; IMAP works across Gmail/Outlook/Yahoo in 2 min with zero 7-day expiry. | Apify uses $5/mo free credit tier (paid if exceeded); IMAP needs user App Password + MIME parser. | Low | High — clean port adapters with recorded fixture tests. |
  | B. Direct LinkedIn scraping + Gmail MCP server | No Apify account needed. | High LinkedIn ban risk; Gmail MCP still needs Google Cloud OAuth + adds an extra JSON-RPC host layer. | Medium | Low — brittle anti-bot & MCP lifecycle overhead. |
- **Decision:** Option A — Apify + public ATS/HTML on `PORT-002`; Read-Only IMAP default + optional Gmail OAuth on `PORT-003`.
- **Why:** Easiest reliable setup, protects user's personal LinkedIn account, avoids Google CASA/7-day token friction, and keeps all providers swappable behind ports.
- **Consequences / trade-offs:** Apify actor IDs are configurable in `.env` so broken marketplace actors can be swapped without code changes; Naukri support noted in `ASM-T02`.
- **Revisit when:** Apify pricing exceeds budget or user requires OAuth-only corporate email (enable `GmailOAuthAdapter` / add `OutlookGraphAdapter`).

## ADR-008: LaTeX PDF resume & cover letter rendering via Tectonic `0.17.0`
- **Status:** accepted
- **Decision IDs:** [DEC-022] · **Satisfies:** [FR-006, MET-002]
- **Context:** User requested LaTeX-based PDF resume generation for crisp, ATS-friendly typography without bloating local installs with a 4 GB TeX Live distribution.
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness |
  |---|---|---|---|---|
  | A. Tectonic `0.17.0` (MIT) + Jinja2 `3.1.6` `.tex` templates behind `PORT-004` | True LaTeX typography, permissive MIT licence, tiny ~120 MB Docker layer, sub-second compilation, clean `.tex` fallback (`FR-006.AC3`). | Must escape LaTeX special characters (`%`, `&`, `_`, `$`, `#`) strictly in Jinja2 filter. | Low | High — deterministic `.tex` templates + fixture golden tests. |
  | B. Full TeX Live (`pdflatex`) | Universal package coverage. | 3–4 GB image footprint; slow installs for shared personal copies. | Medium | Low — heavy local image. |
  | C. WeasyPrint `70.0` (HTML/CSS) | Familiar CSS styling. | Not LaTeX (user preferred LaTeX). | Low | High. |
- **Decision:** Option A — **Tectonic `0.17.0`** (MIT) with pre-cached TeX bundle in the `pack-service` image + strict LaTeX-escaping Jinja2 templates + `.tex`/plain-text download fallback.
- **Why:** Delivers authentic LaTeX PDF output in a tiny MIT-licensed footprint while staying swappable via `PORT-004 DocumentRenderer`.
- **Consequences / trade-offs:** Unit tests must verify LaTeX escaping against special characters (e.g., `C++`, `C#`, `₹25L`, `99.9%`, `R&D`).
- **Revisit when:** User wants visual drag-and-drop WYSIWYG template design (add `WeasyPrintAdapter` on `PORT-004`).

---

# 4. Service decomposition and deployment topology

> **Fixed by the product owner:** the system is built as **microservices**: logically independent services so that scaling and change stay local. **How they are deployed is a separate decision** (§4.5). Deploying all services together as one bundle is allowed and does not weaken the separation.

## 4.1 What "independent" means here (applies even when deployed as one bundle)
| Property | Rule |
|---|---|
| Own data | Each service owns its own SQLite `.db` file and blob subfolder (`data/<service>/`); no other service reads or writes it (`DEC-029`). |
| Own contract | Other services use it only through its published OpenAPI/JSON Schema contracts in `/contracts`, never by importing its Python modules. |
| Own tests | Passes its Completion Contract (§17.3) with every dependency replaced by a test double. |
| Own version | Has its own SemVer version in `services/<name>/pyproject.toml` and `CHANGELOG.md`; contract changes follow §11 compatibility rules. |
| Own config and failure handling | Reads only its own `<SERVICE>_*` config namespace; handles dependency timeouts, retries, and degraded behaviour independently. |
| Replaceable | Can be rewritten, scaled, or moved to its own host without changing other services (only its base URL in `.env` / `bundle-manifest.json` changes). |

## 4.2 Granularity decision (how to avoid too many or too few services)
| Factor | Value (from §1.3 / PRD) | Effect on boundaries |
|---|---|---|
| Parts of the product that change at different speeds | Job source connectors & email parsers change frequently (`RISK-001`), while profile & tracker schemas are stable | Split `discovery-service` & `email-sync-service` from `profile-service` & `tracker-service`. |
| Workloads that scale differently | Heavy LLM + LaTeX PDF rendering (`pack-service`, ≤2 min) vs. multi-site fetching (`discovery-service`, ≤10 min) vs. instant CRUD (`tracker-service`, ≤3s) | Split `pack-service`, `discovery-service`, and `tracker-service`. |
| Parts with different failure impact or external dependencies | Apify/ATS scraping (`DEP-001`), IMAP/Gmail (`DEP-002`), LLM APIs, and Next-slice contact lookup (`FR-010`) each fail independently | Isolate into `discovery-service`, `email-sync-service`, `pack-service`, and `outreach-service`. |
| Parts always changed together | Job source config (`FR-002`), deduplicated feed (`FR-003`), and feed triage/auto-archive (`FR-004`) share the same listing lifecycle | Keep together in `discovery-service`. |
| Parts with very chatty interaction | Pack generation (`FR-005`) and live editing/regeneration/PDF export (`FR-006`) mutate the same draft version tree | Keep together in `pack-service`. |
| Parallel work by multiple agents/humans | Solo dev + parallel coding agents working on independent features | One service owner per agent session; `notification-service` isolated so new channels never touch core services. |

**Granularity guard:** a service must own a coherent business capability and meaningful data. If a candidate service is only a thin wrapper, or two candidates exchange more than **3 synchronous calls** per user action, merge them. Record every merge/split in an ADR.

## 4.3 Boundary rules
1. Split by business capability (a PRD journey or noun), never by technical layer.
2. One owner per piece of data (single-writer principle); others get it via contract.
3. Every boundary is independently testable with the rest replaced by test doubles.
4. **Agent-workability budget:** a service's spec + contract + code fits in one agent session (target **≤ 25 files / ≤ 2,500 LOC** excluding tests/fixtures). Larger → split.
5. Services interact only through network-style contracts (sync HTTP API or async HTTP outbox events), **even when deployed in the same bundle**. No direct Python imports across `services/*`.
6. Shared code is limited to the allow-list in §7.6 (no business logic, no data access).
7. Every service ships its own fake/in-memory implementation of its contract (`contracts/fakes/<service>_fake.py`) for others to test against.

## 4.4 Independent-scaling and independent-deployment triggers
| Service | Scaling trigger (metric) | Threshold | Action |
|---|---|---|---|
| `SVC-001` (`profile-service`) | p95 API latency | > 500 ms sustained | Add read caching or move to dedicated host/container. |
| `SVC-002` (`discovery-service`) | Fetch run duration (`FR-003`) | > 8 min (approaching 10 min `NFR-001`) | Increase concurrent `asyncio` connector semaphore or move to separate worker host. |
| `SVC-003` (`pack-service`) | Pack generation latency / Tectonic CPU | > 90s p95 (approaching 2 min `NFR-001`) | Dedicated CPU quota / separate container host for Tectonic + LLM calls. |
| `SVC-004` (`tracker-service`) | Tracked applications count / query latency | > 5,000 rows or > 1s search | Optimize FTS5 indexes or swap `DB-004` adapter to PostgreSQL. |
| `SVC-005` (`email-sync-service`) | Email scan duration / inbox volume | > 60s per check | Narrow IMAP `SINCE` lookback window or increase batch worker concurrency. |
| `SVC-006` (`notification-service`) | Future external channels (email/webhook/desktop push) | ≥ 2 outbound delivery channels | Swap `PORT-006 EventBus` adapter to NATS JetStream and scale workers independently. |
| `SVC-007` (`outreach-service`) | Contact lookup API rate limits | > 30% throttled requests | Isolate behind dedicated rate-limited worker container. |

## 4.5 Deployment topology decision (DEC-028, ADR-002)

| Option | Description | Fits when | Ops burden | Cost | Risk |
|---|---|---|---|---|---|
| **A. Single bundle** | All services built and versioned separately but packaged and started together (one `docker-compose.yml` / local launcher), each as its own container/process | one machine/user per copy, simple operations, solo dev + agents | low | $0 | scaling is all-or-nothing until split |
| **B. Per-service deployment** | Each service deployed, scaled, released independently | real multi-user load, multiple hosts, independent release cadence | high | higher | needs orchestration and monitoring |
| **C. Hybrid** | Core bundle + selected heavy services deployed separately | a few services scale differently | medium | medium | two deployment paths |

**Decision:** **A (Single bundle)** → `ADR-002` · **Why:** Matches `NFR-006` (1 active user per personal copy, up to 50 independent copies in 3 yrs), `NFR-008` (personal desktop), `NFR-003` (100% local single-user isolation), and `ASM-T01` ($0 hosting cost).

**Rules that make bundling safe (must hold whichever option is chosen):**
- Services communicate exclusively through **local HTTP/1.1 JSON (`127.0.0.1`)** for sync APIs and outbox events, so moving a service out later changes only an address in `.env` / `bundle-manifest.json`.
- Each service starts, stops, and health-checks independently within the bundle (`/healthz`, `/readyz`); startup order and readiness are declared (`DEC-030`).
- Each service has its own process/container boundary, SQLite `.db` file (`data/<service>/service.db`), structured log stream, and `<SERVICE>_*` config namespace.
- `infra/bundle-manifest.json` lists every service and its pinned version; updating one service does not require rebuilding the others.
- Compatibility rule: a service must work with the previous minor version (`v1.(N-1)`) of every contract it consumes (so partial upgrades are safe).

**Topology details:**
- **Process/container per service:** 1 Docker container per service in `infra/docker-compose.yml` (plus local bare-metal `make dev-local` supervisor script using `uv` for fast dev without Docker).
- **Transport & deterministic `127.0.0.1` ports:**
  - `apps/web-ui` (Vite static SPA + reverse proxy to local services): `127.0.0.1:3000`
  - `SVC-001` `profile-service`: `127.0.0.1:8001`
  - `SVC-002` `discovery-service`: `127.0.0.1:8002`
  - `SVC-003` `pack-service`: `127.0.0.1:8003`
  - `SVC-004` `tracker-service`: `127.0.0.1:8004`
  - `SVC-005` `email-sync-service`: `127.0.0.1:8005`
  - `SVC-006` `notification-service`: `127.0.0.1:8006`
  - `SVC-007` `outreach-service` (Next slice, profile `next`): `127.0.0.1:8007`
- **Message broker:** None (Transactional Outbox table inside each producer's SQLite DB + `asyncio` HTTP POST delivery to subscriber `/internal/events` endpoints behind `PORT-006 EventBus`).
- **Service registry/config:** `infra/bundle-manifest.json` + `.env` base URLs (`PROFILE_SERVICE_URL=http://127.0.0.1:8001`, etc.).
- **Resource limits per service (Docker Compose):** `pack-service` 1.0 CPU / 1 GB RAM (for Tectonic); all other backend services 0.5 CPU / 256 MB RAM; `web-ui` 0.25 CPU / 128 MB RAM.
- **Local data layout per service:** `./data/<service-name>/service.db` + `./data/blobs/<service-name>/` (each container mounts ONLY its own `./data/<service-name>` directory).
- **Bundle start/stop commands:** `make up` (`docker compose -f infra/docker-compose.yml up -d` + wait for `/readyz` + open `http://127.0.0.1:3000`) and `make down`.
- **Packaging & updates:** Git-tagged release bundle (`git pull && make update` — auto-backups `./data` to `./data/backups/<timestamp>.zip`, runs Alembic migrations, restarts containers).

---

# 5. Runtime, packaging and deployment model

| Aspect | Decision |
|---|---|
| Runtime model | `local-web-app` (Docker Compose single bundle + optional `uv`/Node bare-metal dev launcher, opened in user's default desktop browser). |
| OS targets and minimum versions | Windows 11 (x64, WSL2/Docker Desktop), macOS 13+ (Apple Silicon & Intel), Linux Ubuntu 22.04+ (x64/arm64); modern Chromium/Firefox/Safari browser at ≥1280×720 (`NFR-008`). |
| Install method and who performs it | Self-installed by `PER-001` via `git clone` + `make setup` (creates `.env` from `.env.example`, validates Docker/uv, builds local images). |
| Update mechanism (how every user copy gets new versions) | User runs `make update` (pulls latest tagged release, creates automatic `.zip` backup of `./data`, applies backward-compatible Alembic migrations, restarts services). |
| Where user data lives on disk / in cloud; default paths | 100% local on user's machine under `${JOBGERS_DATA_DIR:-./data}/<service-name>/service.db` and `${JOBGERS_DATA_DIR:-./data}/blobs/<service-name>/`; zero cloud database. |
| Process model (processes, how they start/stop, ports) | 1 container/process per service (`uvicorn` single worker per service on `127.0.0.1:8001–8007`) + `web-ui` on `127.0.0.1:3000`; managed by `make up` / `make down`. |
| Offline behaviour and sync | Saved Daily Feed, Approved list, Application Packs, and Application Tracker remain 100% readable/editable offline (`NFR-002`); online actions (Fetch Jobs, Generate Pack with cloud LLM, Check Emails) detect offline state and show clear Retry banners (`EC-001`). Local Ollama works offline. |
| First-run flow (migrations, seed, config wizard) | On `make up`: each service runs Alembic migrations automatically before `/readyz` turns green; `web-ui` detects empty `MasterProfile` and opens the guided Setup Wizard (`JRN-001`). |
| Uninstall / data-removal behaviour | In-app "Clear All Personal Data" wipes all DB rows & blobs in <5s (`FR-009`, `NFR-003`); full uninstall is `make down` + deleting the project folder and `${JOBGERS_DATA_DIR}`. |
| Multi-copy isolation (separate data per install) | Each peer clones/installs into their own directory with their own `.env` and `./data` directory (`ASM-002`, `NFR-006`); zero shared state between copies. |

---

# 6. Technology stack (pin exact versions)

| Layer | Choice | Version | Licence | ADR | Why (one line) | Rejected alternatives |
|---|---|---|---|---|---|---|
| Language(s) | Python / TypeScript | `3.13.3` / `5.8.0` | PSF-2.0 / Apache-2.0 | ADR-003 | Strongest parsing/AI/Apify ecosystem + strict typed UI. | All-Node, Go, Rust |
| Backend framework | FastAPI + Uvicorn | `0.165.0` / `0.34.0` | MIT / BSD-3-Clause | ADR-003 | Native OpenAPI 3.1 + Pydantic v2 async microservices. | Django, Flask, Fastify |
| Frontend/UI | React + Vite + Tailwind CSS + `radix-ui` + `@tanstack/react-query` | `19.0.0` / `8.4.0` / `4.3.0` / `1.8.1` / `5.66.0` | MIT / MIT / MIT / MIT / MIT | ADR-003 | Responsive non-blocking WCAG 2.1 AA desktop SPA with accessible primitives & query caching. | Streamlit, Next.js, Vue |
| Datastore(s) | SQLite (WAL + FTS5) | `3.47.2` | Public Domain | ADR-004 | Zero-ops physical per-service isolation + `<5s` wipe. | PostgreSQL 17, DuckDB |
| ORM / query layer | SQLAlchemy + `aiosqlite` | `2.1.9` / `0.21.0` | MIT / MIT | ADR-004 | Typed 2.x ORM with async SQLite driver. | Tortoise ORM, raw SQL |
| Migration tool | Alembic | `1.20.1` | MIT | ADR-004 | Batch-mode SQLite schema migrations (`expand→migrate→contract`). | Flyway, yoyo |
| Messaging / queue (if any) | Local HTTP Transactional Outbox (`EventBus` port) | `1.0.0` (internal) | MIT | ADR-005 | Zero broker container for local single-bundle; swappable later. | NATS JetStream, Valkey/Redis |
| Scheduler / job runner | Python `asyncio` (stdlib) | `3.13.3` | PSF-2.0 | ADR-005 | Lightweight manual-trigger tasks + 14-day local archive check. | Celery, APScheduler, Huey |
| HTTP / scraping / browser-automation library | `httpx` + `beautifulsoup4` + `apify-client` | `0.29.0` / `4.15.0` / `2.5.0` | BSD-3-Clause / MIT / Apache-2.0 | ADR-007 | Async HTTP, polite HTML/JSON-LD parsing, and Apify LinkedIn/Naukri actors. | Scrapy, Selenium, Playwright scraping |
| PDF / document generation & parsing | Tectonic + `jinja2` + `pypdf` + `python-docx` + `openpyxl` | `0.17.0` / `3.1.6` / `7.2.0` / `1.2.0` / `3.1.5` | MIT / BSD-3-Clause / BSD-3-Clause / MIT / MIT | ADR-008 | Lightweight MIT LaTeX PDFs + resume PDF/DOCX parsing + Excel export. | Full TeX Live, WeasyPrint, Typst |
| Validation / schema library | `pydantic` + `pydantic-settings` + `zod` (UI) | `2.14.4` / `2.16.3` / `3.24.2` | MIT / MIT / MIT | ADR-003 | Strict runtime validation & JSON Schema export on both ends. | Marshmallow, Cerberus |
| Test frameworks | `pytest` + `pytest-asyncio` + `schemathesis` + `vitest` + `playwright` + `@axe-core/playwright` | `9.2.0` / `1.5.0` / `3.39.8` / `5.1.2` / `1.65.2` / `4.14.1` | MIT / Apache-2.0 / MIT / MIT / Apache-2.0 / MPL-2.0 | ADR-003 | Complete unit, async integration, OpenAPI contract, E2E, and WCAG 2.1 AA testing. | unittest, Jest, Cypress |
| Lint / format / type tools | `ruff` + `pyright` + `import-linter` + `eslint` + `prettier` + `dependency-cruiser` | `0.16.0` / `1.1.414` / `2.11.0` / `9.20.0` / `3.5.3` / `18.9.0` | MIT / MIT / BSD-2-Clause / MIT / MIT / MIT | ADR-003 | Fast formatting, strict typing, and automated hexagonal boundary checks. | black+flake8, mypy, Biome |
| Package manager + lockfile policy | `uv` + `pnpm` | `0.13.12` / `10.6.0` | Apache-2.0 / MIT | ADR-003 | Deterministic committed lockfiles (`uv.lock`, `pnpm-lock.yaml`). | pip, Poetry, npm |
| Build / bundler / packager | Docker Engine + Compose v2 + Vite | `28.0.0` / `2.34.0` / `8.4.0` | Apache-2.0 / Apache-2.0 / MIT | ADR-002 | Reproducible single-bundle local packaging across Win/Mac/Linux. | Tauri, Electron, PyInstaller |
| CI/CD | Local `make check` + `pre-commit` (`4.2.0`); hosted CI deferred (`DEC-021`) | `4.2.0` | MIT | ADR-002 | Local-only MVP; zero remote CI dependency until external sharing. | GitHub Actions (deferred) |
| Observability | `structlog` + `prometheus-client` | `26.1.0` / `0.21.1` | MIT / Apache-2.0 | ADR-002 | Structured PII-scrubbed JSON logs + local `/metrics` & debug bundle. | OpenTelemetry Collector, ELK |

**Dependency policy:** only listed libraries; adding one needs an ADR; `uv.lock` and `pnpm-lock.yaml` committed; licence allow-list: `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `MPL-2.0`, `PSF-2.0`, `Public Domain` (zero GPL/AGPL); automated vulnerability scan via `pip-audit` (`2.9.0`) and `pnpm audit` in `make check`.

---

# 7. Code architecture

## 7.1 Pattern
**Hexagonal (Ports & Adapters) / Clean Architecture** inside every microservice (`ADR-003`): domain core (`domain/`) holds pure Python entities, value objects, and business rules (`BR-001`–`BR-007`) with zero framework or I/O imports; `application/` orchestrates use cases against `ports/`; `adapters/` implements DB, HTTP, LLM, Apify, ATS, IMAP, and Tectonic integrations; `api/` exposes FastAPI routes validated against `/contracts`.

```
[ UI / API layer (FastAPI / React) ] → [ Application layer (use cases) ] → [ Domain (entities, rules BR-xxx) ]
                                                    │                                   ▲
                                                    └──► Ports (interfaces) ◄── Adapters (SQLite, LLM, Apify, ATS, IMAP, Tectonic)
```

## 7.2 Dependency rules (enforced by tooling in `make check`)
- `domain/` imports **nothing** from `application/`, `adapters/`, `api/`, FastAPI, SQLAlchemy, or `httpx`.
- `application/` imports `domain/` + `ports/` only.
- `adapters/` implements `ports/`; nothing imports `adapters/` except the service composition root (`main.py`).
- Services communicate only via their generated contract clients in `/contracts` (zero cross-service imports under `services/*`).
- **Enforced by:** `import-linter` (`2.11.0`, configured in root `pyproject.toml`) for Python services + `dependency-cruiser` (`18.9.0`, configured in `apps/web-ui/.dependency-cruiser.cjs`) for React frontend.

## 7.3 Repository layout (authoritative tree)
```
/
├─ documents/                  # PRD-Non-Tech/, PRD-Tech/ (this file lives here)
├─ contracts/                  # OpenAPI 3.1 & JSON Schema event specs + generated clients + fakes
│   ├─ openapi/                # svc-001-profile.yaml ... svc-007-outreach.yaml
│   ├─ events/                 # evt-001-job-fetched.schema.json ...
│   ├─ ports/tests/            # Reusable port contract test suites
│   └─ fakes/                  # Official in-memory test doubles per service
├─ prompts/                    # Versioned LLM prompt templates (/prompts/<task>/v1.md + schemas)
├─ evals/                      # Golden AI eval datasets, rubrics, and runner
├─ services/
│   └─ <service-name>/         # profile, discovery, pack, tracker, email-sync, notification, outreach
│       ├─ SPEC.md             # Copy of §8 spec for this service (agent context file)
│       ├─ pyproject.toml      # Service version + isolated dependencies
│       ├─ domain/
│       ├─ application/
│       ├─ ports/
│       ├─ adapters/
│       ├─ api/
│       ├─ migrations/         # Alembic env + versions/
│       └─ tests/              # {unit, integration, contract, fixtures}
├─ shared/                     # ONLY what §7.6 allows (jobgers_shared package)
├─ apps/
│   └─ web-ui/                 # React 19 + TS + Vite 8 + Tailwind desktop SPA
├─ infra/                      # docker-compose.yml, bundle-manifest.json, Dockerfiles
├─ tools/                      # new-service generator, backup/restore CLI, check scripts
├─ .env.example                # Documented config template (actual .env gitignored)
├─ Makefile                    # setup, up, down, check, test, lint, update, new-service
└─ AGENTS.md                   # Short operating rules pointing to this doc
```

## 7.4 Conventions
| Topic | Rule |
|---|---|
| Naming (files, classes, functions, DB objects, endpoints, events) | Python: `snake_case` files/functions, `PascalCase` classes; TS/React: `PascalCase` components, `camelCase` functions; DB tables/columns: plural `snake_case`; REST: `/v1/<plural-kebab-resource>`; Events: `<domain>.<past_tense_verb>.v1`. |
| Error model (typed errors, codes, mapping to API/UI messages from PRD) | Domain errors inherit `DomainError(code, message, details)` mapped centrally to RFC 7807 `ProblemDetails` JSON (`type`, `title`, `status`, `detail`, `error_code`, `correlation_id`) and PRD plain-language UI copy. |
| Result/exception policy | Domain/application layers raise typed `DomainError` subclasses for invariant violations and return explicit result objects for expected partial successes (e.g., partial job fetch `EC-001`). Never swallow exceptions silently. |
| Configuration (single typed config object, env override order, no hard-coded values) | One `pydantic-settings` `Settings` class per service; precedence: `defaults → .env → OS env vars`; prefix `<SERVICE>_*`; zero hard-coded ports, URLs, model names, or paths. |
| Logging (format, levels, correlation ID, never log PII/secrets) | `structlog` JSON to stdout (`INFO` prod, `DEBUG` local); every log carries `service`, `correlation_id`, `event`; automated processor redacts `api_key`, `password`, `token`, `email_body`, `resume_text`. |
| Time/locale (UTC storage, IST display, ISO formats, INR money type) | Store all timestamps in UTC ISO-8601 (`YYYY-MM-DDTHH:MM:SSZ`); display in IST (`Asia/Kolkata`) in `web-ui`; salaries stored as integer `inr_annual` (`int`, ₹/year, `NFR-005`). |
| Money, dates, IDs (types, precision) | IDs: `UUIDv7` stored as 36-char hyphenated string; Dates: ISO-8601 UTC; INR salaries: integer rupees (no floats). |
| Async/concurrency rules | FastAPI `async def` endpoints + `aiosqlite` + `httpx.AsyncClient`; CPU-bound Tectonic/PDF parsing offloaded via `asyncio.to_thread` / `asyncio.create_subprocess_exec` with bounded semaphores. |
| Immutability / state management | Domain value objects use `@dataclass(frozen=True)`; React UI uses TanStack Query (`5.66.0`) for server state + local React state for editor buffers with dirty-state protection (`FR-006`). |
| Dependency injection approach | Constructor injection wired exclusively in each service's `main.py` composition root (FastAPI `Depends` resolves interfaces, never concrete adapters). |
| Feature flags | Typed boolean flags in `.env` (`FEATURE_OUTREACH_ENABLED=false` for Next slice, `FEATURE_INSIGHTS_ENABLED=false` for Later slice). |
| Comments / docstrings / API docs standard | Google-style docstrings on public ports/use cases; OpenAPI 3.1 descriptions + examples in `/contracts/openapi/*.yaml`. |
| Commit and PR conventions | Conventional Commits (`feat(pack): ...`, `fix(discovery): ...`, `docs(tech): ...`) referencing PRD/Tech IDs (`FR-005`, `BR-001`). |

## 7.5 Quality gates (blocking in `make check`)
`ruff format --check`, `ruff check`, `pyright` (strict), `eslint` + `tsc --noEmit` (strict), `import-linter` + `dependency-cruiser` architecture-rule check, unit coverage **≥ 85%** on `domain/` and `application/`, contract & port contract tests green, `pip-audit` + `pnpm audit` zero high/critical vulnerabilities, SPDX licence allow-list check.

## 7.6 Shared code policy
Allowed in `shared/` (`jobgers_shared`): `DomainError` base classes, RFC 7807 error mapper, `structlog` PII-scrubbing logger setup, `X-Correlation-ID` & `X-Jobgers-Session` middleware, `UUIDv7` helper, `OutboxEvent` envelope schema, and `Clock`/`SecretStore` port protocols. **Forbidden:** business logic, domain entities, SQLAlchemy models, or datastore access.

## 7.7 Service template
Every service is generated from the same skeleton (`tools/new-service <name> <port>`) creating `SPEC.md`, `domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`, `tests/{unit,integration,contract,fixtures}`, and `pyproject.toml` so every coding agent finds the exact same structure.

---

# 8. Services catalog

> One spec per service. Each spec is also saved as `services/<name>/SPEC.md` so an agent can work with a single small context.

## 8.1 Catalog
| ID | Name | Responsibility (1 line) | Owns data | Exposes | Consumes | Satisfies | Deployment unit (bundle / own) | Size budget |
|---|---|---|---|---|---|---|---|---|
| SVC-001 | `profile-service` | Manages extended master resume points, search preferences, and full data-clear orchestration | DB-001 | API-001, API-002, API-003; EVT-007 | – | FR-001, FR-009 | bundle | ≤20 files / ≤1,800 LOC |
| SVC-002 | `discovery-service` | Manages watched job sources, manual job fetching, 60-day dedup, feed triage, and 14-day auto-archive | DB-002 | API-004, API-005, API-006; EVT-001, EVT-002, EVT-006 | API-001, EVT-007 | FR-002, FR-003, FR-004 | bundle | ≤25 files / ≤2,500 LOC |
| SVC-003 | `pack-service` | Generates truthful tailored resume/cover-letter/skills packs, manages edits/versions, renders LaTeX PDFs | DB-003 | API-007, API-008 | API-001, API-006, EVT-002, EVT-007 | FR-005, FR-006 | bundle | ≤25 files / ≤2,400 LOC |
| SVC-004 | `tracker-service` | Stores confirmed multi-role applications, timeline notes, `.xlsx`/`.csv` export, and Later-slice insights | DB-004 | API-009, API-010; EVT-005 | API-006, API-008, EVT-003, EVT-007 | FR-007, FR-011 | bundle | ≤22 files / ≤2,000 LOC |
| SVC-005 | `email-sync-service` | Connects read-only email inbox, scans & classifies replies, flags ambiguous emails for user review | DB-005 | API-011, API-012; EVT-003, EVT-004, EVT-006 | API-009, EVT-007 | FR-008 | bundle | ≤22 files / ≤2,200 LOC |
| SVC-006 | `notification-service` | Persists and serves in-product notification center (`COM-001`–`COM-005`) with frequency caps | DB-006 | API-013 | EVT-001, EVT-003, EVT-004, EVT-005, EVT-006, EVT-007 | FR-009 | bundle | ≤15 files / ≤1,200 LOC |
| SVC-007 | `outreach-service` | *(Next slice)* Discovers public hiring manager contacts and drafts manual-send cold outreach notes | DB-007 | API-014 | API-001, API-009, EVT-007 | FR-010 | bundle (opt-in profile) | ≤18 files / ≤1,500 LOC |

## 8.2 Service Specifications

### SVC-001: `profile-service`
- **Responsibility & non-responsibilities:** Parses, validates, and persists the user's extended master resume (PDF/DOCX/text ≤10 MB) as atomic `ResumeBullet` items with stable IDs, stores India job search preferences (`FR-001`), and triggers/verifies workspace-wide `Clear All Personal Data` (`FR-009`). Must NOT fetch jobs, generate tailored resumes, or store tracker/email records.
- **Why this boundary:** Single source of truth for user identity and `BR-001` factual bullet IDs; changes infrequently compared to scrapers/AI.
- **Satisfies:** [FR-001, FR-009, BR-001, NFR-003, NFR-005, EC-004]
- **Domain concepts owned:** `MasterProfile`, `ResumeBullet` (with canonical `bullet_id`), `SearchPreferences`.
- **Use cases:** `UC-001` Upload/parse/save master resume & preferences (`FR-001.AC1`, `FR-001.AC2`); `UC-002` Edit individual resume bullet points; `UC-003` Trigger cascading personal data clear (`FR-009.AC2`).
- **Public contract:** `API-001` (`GET/PUT /v1/profile`), `API-002` (`POST /v1/profile/resume/upload`), `API-003` (`POST /v1/data/clear-all`); publishes `EVT-007` (`workspace.data_clear_requested.v1`); requires `PORT-006` (`EventBus`), `PORT-007` (`Storage`, `Clock`).
- **Dependencies (allowed):** None for regular sync calls; on `API-003` data clear, delivers `EVT-007` via synchronous HTTP fan-out to `SVC-002`–`SVC-007` (`/internal/events`) and verifies all 6 `200 OK` wipe acknowledgements within 4s.
- **Data owned:** `DB-001` (`data/profile/service.db` + `data/blobs/profile/`).
- **Failure behaviour:** Corrupt/oversized (>10 MB) resume upload → reject with `422 INVALID_RESUME_FILE` without overwriting existing preferences (`FR-001.AC2`, `EC-004`).
- **Scaling profile and independent-deployment trigger:** Low CRUD load; split if p95 > 500 ms (§4.4).
- **Config keys:** `PROFILE_PORT` (`int`, `8001`), `PROFILE_DB_PATH` (`str`, `/data/profile/service.db`), `PROFILE_MAX_UPLOAD_MB` (`int`, `10`).
- **Test double provided for others:** `contracts/fakes/profile_fake.py` (`InMemoryProfileClient` with seeded 18-bullet master resume fixture).
- **Completion contract:** §17.3 (`SVC-001`).

### SVC-002: `discovery-service`
- **Responsibility & non-responsibilities:** Manages up to 50 watched company career pages + ATS boards + LinkedIn/Naukri Apify sources (`FR-002`), executes strictly manual-triggered job fetches (`FR-003`, `BR-003`), enforces 60-day cross-source deduplication (`BR-002`), manages Daily Feed triage (`Approve`/`Skip`/`Restore`, `FR-004`), and auto-archives unreviewed listings after 14 days (`BR-005`). Must NOT generate application packs or track submitted applications.
- **Why this boundary:** Isolates high-variance external scraping/Apify/ATS adapters (`RISK-001`) and owns the job listing lifecycle (`SM-001`, `SM-002`).
- **Satisfies:** [FR-002, FR-003, FR-004, BR-002, BR-003, BR-005, NFR-001, EC-001, EC-002, EC-004]
- **Domain concepts owned:** `JobSource`, `JobListing`, `DedupKey`, `FetchRun`.
- **Use cases:** `UC-004` CRUD/pause/validate job sources (`FR-002.AC1`, `FR-002.AC2`); `UC-005` Trigger manual fetch & 60-day dedup (`FR-003.AC1`–`AC3`); `UC-006` Triage approve/skip/restore + 14-day auto-archive (`FR-004.AC1`–`AC3`).
- **Public contract:** `API-004` (`GET/POST/PATCH/DELETE /v1/sources`), `API-005` (`POST /v1/discovery/fetch` + `GET /v1/discovery/runs/{id}`), `API-006` (`GET /v1/jobs`, `PATCH /v1/jobs/{id}/status`); publishes `EVT-001` (`discovery.fetch_completed.v1`), `EVT-002` (`discovery.job_approved.v1`), `EVT-006` (`system.integration_issue.v1`); requires `PORT-002` (`JobSource`), `PORT-006` (`EventBus`), `PORT-007`.
- **Dependencies (allowed):** `SVC-001` via `API-001` (reads search preferences); `INT-002`, `INT-003`, `INT-004` via `PORT-002`.
- **Data owned:** `DB-002` (`data/discovery/service.db`).
- **Failure behaviour:** Per-source timeout `30s`, 3 retries with backoff, 5-failure circuit breaker → marks failing source `NeedsAttention`, preserves results from working sources, emits `EVT-006`, shows Retry button (`EC-001`, `FR-002.AC2`).
- **Scaling profile and independent-deployment trigger:** I/O-bound fetch bursts; scale worker concurrency if fetch p95 > 8 min (§4.4).
- **Config keys:** `DISCOVERY_PORT` (`int`, `8002`), `DISCOVERY_DB_PATH` (`str`), `DISCOVERY_DAILY_TARGET_MAX` (`int`, `30`), `DISCOVERY_DEDUP_DAYS` (`int`, `60`), `DISCOVERY_ARCHIVE_DAYS` (`int`, `14`), `APIFY_LINKEDIN_ACTOR_ID` (`str`), `APIFY_NAUKRI_ACTOR_ID` (`str`).
- **Test double provided for others:** `contracts/fakes/discovery_fake.py` (`InMemoryDiscoveryClient` + recorded HTML/JSON fixtures).
- **Completion contract:** §17.3 (`SVC-002`).

### SVC-003: `pack-service`
- **Responsibility & non-responsibilities:** Generates tailored Application Packs (customized resume, cover letter, recommended skills list) strictly from `SVC-001` master resume bullets (`FR-005`, `BR-001`), enforces deterministic post-generation claim-ID verification, supports direct editing, custom-instruction regeneration, version revert, and Tectonic LaTeX PDF export + `.tex`/text fallback (`FR-006`). Must NOT fetch job boards or scan emails.
- **Why this boundary:** Isolates slow LLM calls (`≤2 min`), prompt versioning, AI cost tracking, and CPU-heavy Tectonic LaTeX rendering.
- **Satisfies:** [FR-005, FR-006, BR-001, MET-002, MET-003, NFR-001, EC-001, EC-005, RISK-002]
- **Domain concepts owned:** `ApplicationPack`, `PackVersion`, `TruthfulnessAudit`, `AiUsageRecord`.
- **Use cases:** `UC-007` Generate tailored pack with optional manual JD paste (`FR-005.AC1`, `FR-005.AC2`); `UC-008` Edit, regenerate with guidance (≤300 chars), revert, and render LaTeX PDF / `.tex` fallback (`FR-006.AC1`–`AC3`).
- **Public contract:** `API-007` (`POST /v1/packs/generate`, `POST /v1/packs/{id}/regenerate`), `API-008` (`GET/PATCH /v1/packs/{id}`, `POST /v1/packs/{id}/revert`, `POST /v1/packs/{id}/export/pdf`); consumes `EVT-002`, `EVT-007`; requires `PORT-001` (`LLMProvider`), `PORT-004` (`DocumentRenderer`), `PORT-007`.
- **Dependencies (allowed):** `SVC-001` via `API-001` (master resume bullets); `SVC-002` via `API-006` (approved job JD); `INT-001` via `PORT-001`.
- **Data owned:** `DB-003` (`data/pack/service.db` + `data/blobs/pack/`).
- **Failure behaviour:** Missing JD text → returns `422 JD_UNREADABLE` prompting manual paste (`EC-005`); LLM timeout (`90s`) or network drop → preserves approved job & prior draft with Retry (`EC-001`); `BR-001` unmapped claim → auto-retry once with strict constraint, else fail with `422 TRUTHFULNESS_CHECK_FAILED`; Tectonic compile error → returns `500 PDF_RENDER_FAILED` while serving `.tex`/plain text (`FR-006.AC3`).
- **Scaling profile and independent-deployment trigger:** CPU/LLM-bound; isolate container if generation p95 > 90s (§4.4).
- **Config keys:** `PACK_PORT` (`int`, `8003`), `PACK_DB_PATH` (`str`), `AI_PROVIDER` (`str`, `gemini`), `AI_MODEL` (`str`), `AI_MONTHLY_BUDGET_USD` (`float`, `10.0`), `LLM_TIMEOUT_SECONDS` (`int`, `90`).
- **Test double provided for others:** `contracts/fakes/pack_fake.py` (`InMemoryPackClient` + deterministic fake LLM & PDF bytes).
- **Completion contract:** §17.3 (`SVC-003`).

### SVC-004: `tracker-service`
- **Responsibility & non-responsibilities:** Stores confirmed applications (`FR-007`, `BR-004` — distinct rows for multiple roles at the same company), links exact tailored pack versions, maintains status timeline (`SM-004`), exports `.xlsx`/`.csv` spreadsheets, and computes Later-slice response insights & 14-day silent-application reminders (`FR-011`). Must NOT read email inboxes directly or auto-add unconfirmed jobs.
- **Why this boundary:** Authoritative system of record for submitted applications (`G-03`, `MET-004`), staying fast (`≤3s`) and offline-capable (`NFR-002`).
- **Satisfies:** [FR-007, FR-011, BR-004, MET-004, NFR-001, NFR-002, EC-003]
- **Domain concepts owned:** `TrackedApplication`, `TimelineEntry`, `ResponseInsights`.
- **Use cases:** `UC-009` Confirm "Applied" or log manual external application (`FR-007.AC1`, `FR-007.AC2`); `UC-010` Manual status override, notes, delete, and `.xlsx`/`.csv` export (`FR-007.AC3`); `UC-011` Response insights & 14-day silent reminders (`FR-011.AC1`, `FR-011.AC2`).
- **Public contract:** `API-009` (`GET/POST/PATCH/DELETE /v1/applications`), `API-010` (`GET /v1/applications/export`, `GET /v1/insights`); publishes `EVT-005` (`tracker.silent_followup_due.v1`); consumes `EVT-003`, `EVT-007`; requires `PORT-006`, `PORT-007`.
- **Dependencies (allowed):** `SVC-002` via `API-006` (mark job applied); `SVC-003` via `API-008` (snapshot pack metadata).
- **Data owned:** `DB-004` (`data/tracker/service.db`).
- **Failure behaviour:** Failed save keeps unsaved UI editor text and returns typed `500 SAVE_FAILED` with Retry; illegal state transition returns `409 INVALID_STATUS_TRANSITION` unless explicit user override flag is set.
- **Scaling profile and independent-deployment trigger:** Light SQLite CRUD + FTS5; revisit if >5,000 tracked rows (§4.4).
- **Config keys:** `TRACKER_PORT` (`int`, `8004`), `TRACKER_DB_PATH` (`str`), `TRACKER_SILENT_DAYS` (`int`, `14`), `FEATURE_INSIGHTS_ENABLED` (`bool`, `false`).
- **Test double provided for others:** `contracts/fakes/tracker_fake.py` (`InMemoryTrackerClient`).
- **Completion contract:** §17.3 (`SVC-004`).

### SVC-005: `email-sync-service`
- **Responsibility & non-responsibilities:** Manages strictly read-only email connection (IMAP TLS default + optional Gmail OAuth, `FR-008`), scans recent inbox headers/snippets on user trigger, classifies status updates (rules-first + optional `PORT-001 LLMProvider`), emits high-confidence updates (`EVT-003`), and holds ambiguous matches (especially multi-role same-company emails, `BR-006`, `EC-003`) in a "Needs Your Review" queue until manually linked or dismissed. Must NOT send, reply, modify, or delete any inbox email (`NFR-007`).
- **Why this boundary:** Isolates sensitive email credentials, IMAP/OAuth protocol quirks (`DEP-002`), and classification logic (`RISK-003`).
- **Satisfies:** [FR-008, BR-006, MET-004, NFR-003, NFR-007, EC-003, RISK-003, DEP-002]
- **Domain concepts owned:** `EmailConnection`, `EmailScanEvent`, `AmbiguousReviewItem`.
- **Use cases:** `UC-012` Configure/test/disconnect read-only email (`FR-008.AC3`); `UC-013` Run email check & classify high-confidence vs. ambiguous (`FR-008.AC1`, `FR-008.AC2`); `UC-014` Manually assign or dismiss flagged email (`JRN-004` step 3).
- **Public contract:** `API-011` (`GET/PUT/DELETE /v1/email/connection`, `POST /v1/email/check`), `API-012` (`GET /v1/email/ambiguous`, `POST /v1/email/ambiguous/{id}/resolve`); publishes `EVT-003` (`email.status_detected.v1`), `EVT-004` (`email.ambiguous_flagged.v1`), `EVT-006` (`system.integration_issue.v1`); consumes `EVT-007`; requires `PORT-003` (`EmailReader`), `PORT-001` (`LLMProvider`, optional), `PORT-006`, `PORT-007`.
- **Dependencies (allowed):** `SVC-004` via `API-009` (fetches active tracked company/role list for matching); `INT-005` via `PORT-003`.
- **Data owned:** `DB-005` (`data/email-sync/service.db`).
- **Failure behaviour:** Auth expired / IMAP login failed → leaves tracker records untouched, marks connection `Expired`, emits `EVT-006` prompting reconnect (`FR-008.AC3`); multi-role ambiguity → never emits `EVT-003`, routes to `NeedsReview` + `EVT-004` (`BR-006`).
- **Scaling profile and independent-deployment trigger:** On-demand inbox scan; tune `EMAIL_LOOKBACK_DAYS` if scan > 60s (§4.4).
- **Config keys:** `EMAIL_SYNC_PORT` (`int`, `8005`), `EMAIL_SYNC_DB_PATH` (`str`), `EMAIL_ADAPTER` (`str`, `imap`), `EMAIL_LOOKBACK_DAYS` (`int`, `30`), `EMAIL_CONFIDENCE_THRESHOLD` (`float`, `0.85`).
- **Test double provided for others:** `contracts/fakes/email_sync_fake.py` (`InMemoryEmailSyncClient` + fake inbox fixtures).
- **Completion contract:** §17.3 (`SVC-005`).

### SVC-006: `notification-service`
- **Responsibility & non-responsibilities:** Consumes domain events (`EVT-001`, `EVT-003`, `EVT-004`, `EVT-005`, `EVT-006`), enforces PRD frequency limits (`COM-001`–`COM-005`), and serves the in-product notification center (`FR-009`). Must NOT send external emails, SMS, or push alerts (`FR-009` out-of-scope).
- **Why this boundary:** Keeps cross-cutting alert storage/deduplication decoupled from business services and ready for future opt-in channels.
- **Satisfies:** [FR-009, COM-001..COM-005]
- **Domain concepts owned:** `Notification`, `NotificationDedupWindow`.
- **Use cases:** `UC-015` Record & throttle in-product notifications (`FR-009.AC1`); `UC-016` List, mark read, and dismiss notifications.
- **Public contract:** `API-013` (`GET /v1/notifications`, `PATCH /v1/notifications/{id}/dismiss`, `POST /v1/notifications/read-all`); consumes `EVT-001`, `EVT-003`, `EVT-004`, `EVT-005`, `EVT-006`, `EVT-007`; requires `PORT-007`.
- **Dependencies (allowed):** None (pure event consumer + UI read API).
- **Data owned:** `DB-006` (`data/notification/service.db`).
- **Failure behaviour:** Duplicate event delivery (`Event-ID`) ignored idempotently; if `notification-service` is temporarily unavailable, producers retain events in their outbox and retry.
- **Scaling profile and independent-deployment trigger:** Tiny CRUD volume; split broker if external outbound channels are added (§4.4).
- **Config keys:** `NOTIFICATION_PORT` (`int`, `8006`), `NOTIFICATION_DB_PATH` (`str`), `NOTIFICATION_RETENTION_DAYS` (`int`, `90`).
- **Test double provided for others:** `contracts/fakes/notification_fake.py`.
- **Completion contract:** §17.3 (`SVC-006`).

### SVC-007: `outreach-service` *(Next Slice — Feature-Flagged)*
- **Responsibility & non-responsibilities:** For a tracked application, looks up up to 5 publicly listed hiring manager contacts (`PORT-005 ContactFinder`) and drafts a truthful, editable cold outreach message (`FR-010`, `BR-001`, `BR-007`) for strictly manual copying/sending. Must NEVER send messages or emails automatically (`BR-007`).
- **Why this boundary:** Isolated Next-slice capability (`FEATURE_OUTREACH_ENABLED`) with distinct external contact-search dependencies (`INT-006`).
- **Satisfies:** [FR-010, BR-001, BR-007, MET-005]
- **Domain concepts owned:** `HiringManagerContact`, `OutreachDraft`.
- **Use cases:** `UC-017` Find hiring manager contacts & draft truthful outreach note (`FR-010.AC1`, `FR-010.AC2`); `UC-018` Edit draft, mark manually sent, or discard.
- **Public contract:** `API-014` (`POST /v1/outreach/discover`, `GET/PATCH/DELETE /v1/outreach/{id}`); consumes `EVT-007`; requires `PORT-001` (`LLMProvider`), `PORT-005` (`ContactFinder`), `PORT-007`.
- **Dependencies (allowed):** `SVC-001` via `API-001` (real career points for `BR-001`); `SVC-004` via `API-009` (tracked application context); `INT-006` via `PORT-005`.
- **Data owned:** `DB-007` (`data/outreach/service.db`).
- **Failure behaviour:** No confident contact found or lookup unavailable → returns `200` with `contacts: []` and still generates an editable role-tailored template (`FR-010.AC2`).
- **Scaling profile and independent-deployment trigger:** Opt-in Next slice; isolate if contact API throttling >30% (§4.4).
- **Config keys:** `OUTREACH_PORT` (`int`, `8007`), `OUTREACH_DB_PATH` (`str`), `FEATURE_OUTREACH_ENABLED` (`bool`, `false`).
- **Test double provided for others:** `contracts/fakes/outreach_fake.py`.
- **Completion contract:** §17.3 (`SVC-007`).

## 8.3 Interaction matrix
| Caller ↓ / Callee → | SVC-001 | SVC-002 | SVC-003 | SVC-004 | SVC-005 | SVC-006 | SVC-007 |
|---|---|---|---|---|---|---|---|
| `apps/web-ui` | sync API-001..003 | sync API-004..006 | sync API-007..008 | sync API-009..010 | sync API-011..012 | sync API-013 | sync API-014 |
| `SVC-001` | – | async EVT-007 | async EVT-007 | async EVT-007 | async EVT-007 | async EVT-007 | async EVT-007 |
| `SVC-002` | sync API-001 | – | async EVT-002 | – | – | async EVT-001, EVT-006 | – |
| `SVC-003` | sync API-001 | sync API-006 | – | – | – | – | – |
| `SVC-004` | – | sync API-006 | sync API-008 | – | – | async EVT-005 | – |
| `SVC-005` | – | – | – | sync API-009, async EVT-003 | – | async EVT-003, EVT-004, EVT-006 | – |
| `SVC-006` | – | – | – | – | – | – | – |
| `SVC-007` | sync API-001 | – | – | sync API-009 | – | – | – |

---

# 9. Data design

## 9.1 Datastore choice
| ID | Store | Type & engine (version) | Owned by | Why this type for this data | Alternatives rejected | ADR |
|---|---|---|---|---|---|---|
| DB-001 | `data/profile/service.db` | Relational — SQLite `3.47.2` (WAL) | SVC-001 | Structured master resume bullets & preferences; instant `<5s` wipe. | PostgreSQL, JSON file | ADR-004 |
| DB-002 | `data/discovery/service.db` | Relational + FTS5 — SQLite `3.47.2` (WAL) | SVC-002 | Indexed 60-day dedup keys, source configs, and searchable archive. | PostgreSQL, DuckDB | ADR-004 |
| DB-003 | `data/pack/service.db` | Relational — SQLite `3.47.2` (WAL) | SVC-003 | Versioned pack drafts, `BR-001` claim audit logs, AI cost ledger. | PostgreSQL, MongoDB | ADR-004 |
| DB-004 | `data/tracker/service.db` | Relational + FTS5 — SQLite `3.47.2` (WAL) | SVC-004 | Multi-role application records, timelines, fast offline search/export. | PostgreSQL | ADR-004 |
| DB-005 | `data/email-sync/service.db` | Relational — SQLite `3.47.2` (WAL) | SVC-005 | Email scan cursors, idempotent message IDs, ambiguous review queue. | PostgreSQL | ADR-004 |
| DB-006 | `data/notification/service.db` | Relational — SQLite `3.47.2` (WAL) | SVC-006 | Chronological in-product alerts + frequency-cap dedup windows. | Redis, PostgreSQL | ADR-004 |
| DB-007 | `data/outreach/service.db` | Relational — SQLite `3.47.2` (WAL) | SVC-007 | Next-slice hiring manager contacts & editable cold outreach drafts. | PostgreSQL | ADR-004 |

## 9.2 Data dictionary (field level, authoritative)

### Entity: `MasterProfile` (DB-001, owner SVC-001) — satisfies [FR-001, NFR-005]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-001 | no | Singleton row per personal copy |
| `full_name` | `TEXT` | no | – | 1–120 chars | FR-001, FR-006 | yes | Used in resume/cover-letter header |
| `email` | `TEXT` | no | – | valid email | FR-001, FR-006 | yes | Resume contact header |
| `phone` | `TEXT` | yes | `NULL` | ≤20 chars | FR-001, FR-006 | yes | Optional resume contact |
| `target_titles_json` | `TEXT` (JSON array) | no | `[]` | 1–10 non-empty strings | FR-001 | no | India target titles |
| `preferred_locations_json` | `TEXT` (JSON array) | no | `[]` | India cities + `remote_india` bool | FR-001, NFR-005 | no | Location filter |
| `experience_level` | `TEXT` | no | – | enum `Entry\|Mid\|Senior\|Lead` | FR-001 | no | Matching filter |
| `min_salary_inr` | `INTEGER` | yes | `NULL` | `>= 0` (annual INR) | FR-001, NFR-005 | no | Optional salary floor |
| `exclusions_json` | `TEXT` (JSON array) | no | `[]` | ≤50 keywords/companies | FR-001 | no | Exclusion list |
| `source_blob_path` | `TEXT` | yes | `NULL` | relative path under `blobs/profile/` | FR-001 | yes | Original uploaded file (≤10 MB) |
| `updated_at` | `TEXT` (ISO UTC) | no | now | UTC timestamp | FR-001 | no | Last profile save |

- **Relationships:** `1—N` with `ResumeBullet` (`ON DELETE CASCADE`).
- **Indexes & uniqueness:** Singleton PK.
- **Derived/computed values:** `bullet_count` computed via `COUNT(*)`.
- **Retention & deletion:** Retained until user deletes or runs `Clear All Personal Data` (`FR-009`, `NFR-003`).
- **Volume estimate:** 1 row (<10 KB) at 1 yr / 3 yrs.

### Entity: `ResumeBullet` (DB-001, owner SVC-001) — satisfies [FR-001, FR-005, BR-001]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | BR-001 | no | Canonical claim ID for truthfulness guard |
| `profile_id` | `TEXT` | no | – | FK → `MasterProfile.id` | FR-001 | no | Owner profile |
| `section_type` | `TEXT` | no | – | enum `experience\|project\|education\|skill\|cert` | FR-001 | no | Resume section |
| `org_or_title` | `TEXT` | no | – | 1–200 chars | FR-001 | yes | Employer / institution / project name |
| `date_range` | `TEXT` | yes | `NULL` | ≤60 chars | FR-001 | no | e.g. `2022–2025` |
| `content_text` | `TEXT` | no | – | 5–1000 chars | FR-001, BR-001 | yes | Factual bullet text |
| `skills_tags_json` | `TEXT` (JSON array) | no | `[]` | normalized lowercase tags | FR-005 | no | Verified skills only |
| `sort_order` | `INTEGER` | no | `0` | `>= 0` | FR-001 | no | Display order |

- **Relationships:** `N—1` to `MasterProfile` (`ON DELETE CASCADE`).
- **Indexes & uniqueness:** Index on `(profile_id, section_type, sort_order)`.
- **Derived/computed values:** None.
- **Retention & deletion:** Cascading delete with `MasterProfile`.
- **Volume estimate:** 30–150 rows (<200 KB) at 1 yr / 3 yrs.

### Entity: `JobSource` (DB-002, owner SVC-002) — satisfies [FR-002, BR-003]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-002 | no | Source ID |
| `source_type` | `TEXT` | no | – | enum `apify_linkedin\|apify_naukri\|greenhouse\|lever\|ashby\|career_page` | FR-002, DEC-013 | no | Adapter selector |
| `company_name` | `TEXT` | no | – | 1–120 chars | FR-002 | no | Display label |
| `source_url` | `TEXT` | no | – | valid HTTP/HTTPS URL, UNIQUE | FR-002 | no | Career page / ATS board URL |
| `status` | `TEXT` | no | `Active` | `SM-001` enum | FR-002 | no | `Active\|Paused\|NeedsAttention` |
| `consecutive_failures` | `INTEGER` | no | `0` | `>= 0` (circuit breaker at 5) | DEC-018 | no | Resets to 0 on success |
| `last_error` | `TEXT` | yes | `NULL` | ≤500 chars | FR-002.AC2 | no | Plain-language error reason |
| `last_checked_at` | `TEXT` (ISO UTC) | yes | `NULL` | UTC timestamp | FR-002 | no | Last fetch time |

- **Relationships:** `1—N` with `JobListing` (`ON DELETE SET NULL` on `source_id` so historical jobs stay intact).
- **Indexes & uniqueness:** `UNIQUE(source_url)`; app enforces max 50 watched company career/ATS sources (`FR-002`).
- **Derived/computed values:** None.
- **Retention & deletion:** User-deleted or wiped on `EVT-007`.
- **Volume estimate:** ≤55 rows (<50 KB) at 1 yr / 3 yrs.

### Entity: `JobListing` (DB-002, owner SVC-002) — satisfies [FR-003, FR-004, BR-002, BR-005]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-003 | no | Listing ID |
| `source_id` | `TEXT` | yes | `NULL` | FK → `JobSource.id` | FR-003 | no | Source reference |
| `dedup_url_hash` | `TEXT` | no | – | SHA-256 of canonical URL | BR-002 | no | Exact-link dedup |
| `dedup_composite_key` | `TEXT` | no | – | `norm(company)\|norm(title)\|norm(loc)` | BR-002 | no | Cross-source 60-day dedup |
| `title` | `TEXT` | no | – | 1–200 chars | FR-003 | no | Role title |
| `company` | `TEXT` | no | – | 1–150 chars | FR-003 | no | Company name |
| `location_india` | `TEXT` | no | – | city or `Remote (India)` | FR-003, NFR-005 | no | Normalized location |
| `salary_inr_min` | `INTEGER` | yes | `NULL` | `>= 0` | FR-003 | no | Optional INR salary |
| `salary_inr_max` | `INTEGER` | yes | `NULL` | `>= salary_inr_min` | FR-003 | no | Optional INR salary |
| `job_url` | `TEXT` | no | – | valid HTTP/HTTPS URL | FR-003 | no | Direct external link |
| `description_text` | `TEXT` | yes | `NULL` | ≤50,000 chars | FR-005, EC-005 | no | Fetched or manually pasted JD |
| `status` | `TEXT` | no | `New` | `SM-002` enum | FR-004 | no | Feed lifecycle state |
| `first_seen_at` | `TEXT` (ISO UTC) | no | now | UTC timestamp | BR-002, BR-005 | no | Drives 60-day dedup & 14-day archive |
| `archived_at` | `TEXT` (ISO UTC) | yes | `NULL` | UTC timestamp | BR-005 | no | Set on auto-archive |

- **Relationships:** `N—1` to `JobSource`.
- **Indexes & uniqueness:** Indexes on `(dedup_url_hash, first_seen_at)`, `(dedup_composite_key, first_seen_at)`, `(status, first_seen_at)`; FTS5 virtual table on `(title, company, location_india)`.
- **Derived/computed values:** `age_days` computed from `first_seen_at`.
- **Retention & deletion:** Retained for 60-day dedup & archive; wiped immediately on `EVT-007`.
- **Volume estimate:** ~10,000 rows (~25 MB) at 1 yr; ~30,000 rows (~75 MB) at 3 yrs. *(Note: `FetchRun` queried by `API-005` is an ephemeral in-memory run-progress tracker inside `SVC-002`, not a persisted database table.)*

### Entity: `ApplicationPack` (DB-003, owner SVC-003) — satisfies [FR-005, FR-006, BR-001]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-005 | no | Pack ID |
| `job_listing_id` | `TEXT` | no | – | UUIDv7 ref to `SVC-002` | FR-005 | no | Soft ref (cross-service) |
| `version_num` | `INTEGER` | no | `1` | `>= 1` | FR-006 | no | Supports revert to prior version |
| `status` | `TEXT` | no | `Drafting` | `SM-003` enum | FR-005, FR-006 | no | Pack lifecycle |
| `selected_bullet_ids_json` | `TEXT` (JSON array) | no | `[]` | Every ID verified in `SVC-001` | BR-001 | no | Truthfulness proof |
| `resume_tex_source` | `TEXT` | no | – | Rendered LaTeX `.tex` source | FR-006, DEC-022 | yes | Editable & fallback download |
| `cover_letter_text` | `TEXT` | no | – | Plain/markdown text | FR-005, FR-006 | yes | Editable cover letter |
| `recommended_skills_json` | `TEXT` (JSON array) | no | `[]` | Subset of master resume skills | FR-005, BR-001 | no | One-click copy list |
| `guidance_prompt` | `TEXT` | yes | `NULL` | ≤300 chars | FR-006 | no | Regeneration instruction |
| `pdf_blob_path` | `TEXT` | yes | `NULL` | relative path under `blobs/pack/` | FR-006 | yes | Compiled PDF |
| `llm_provider_used` | `TEXT` | no | – | e.g. `gemini:gemini-2.5-flash` | DEC-012, DEC-027 | no | Cost & eval audit |
| `token_cost_usd` | `REAL` | no | `0.0` | `>= 0.0` | DEC-027 | no | Budget tracking |
| `created_at` | `TEXT` (ISO UTC) | no | now | UTC timestamp | FR-005 | no | Version timestamp |

- **Relationships:** Self-referencing version series keyed by `(job_listing_id, version_num)`.
- **Indexes & uniqueness:** `UNIQUE(job_listing_id, version_num)`.
- **Derived/computed values:** `monthly_spend_usd` via `SUM(token_cost_usd)`.
- **Retention & deletion:** Retained while linked to tracker or until user deletes / `EVT-007`.
- **Volume estimate:** ~1,500 rows + ~150 MB PDFs at 1 yr; ~4,500 rows + ~450 MB at 3 yrs.

### Entity: `TrackedApplication` (DB-004, owner SVC-004) — satisfies [FR-007, FR-011, BR-004]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-007 | no | Independent row per applied role (`BR-004`) |
| `job_listing_id` | `TEXT` | yes | `NULL` | UUIDv7 ref to `SVC-002` | FR-007, BR-004 | no | Null if manually logged external job |
| `application_pack_id` | `TEXT` | yes | `NULL` | UUIDv7 ref to `SVC-003` | FR-007 | no | Exact tailored pack snapshot |
| `company` | `TEXT` | no | – | 1–150 chars | FR-007 | no | Company name |
| `role_title` | `TEXT` | no | – | 1–200 chars | FR-007 | no | Role title (disambiguates same-company roles) |
| `job_url` | `TEXT` | yes | `NULL` | valid URL | FR-007 | no | Original job link |
| `applied_at` | `TEXT` (ISO UTC) | no | now | UTC date/time | FR-007 | no | Editable if applied earlier |
| `status` | `TEXT` | no | `Applied` | `SM-004` enum | FR-007 | no | Current application status |
| `notes` | `TEXT` | yes | `NULL` | ≤5,000 chars | FR-007 | yes | Personal notes |
| `timeline_json` | `TEXT` (JSON array) | no | `[]` | Timestamped status/email/outreach events | FR-007, FR-008 | yes | Audit timeline |
| `last_status_change_at` | `TEXT` (ISO UTC) | no | now | UTC timestamp | FR-011 | no | Drives 14-day silent reminder |

- **Relationships:** Soft refs to `SVC-002` and `SVC-003` (zero cross-DB FKs).
- **Indexes & uniqueness:** Indexes on `(company, role_title)`, `(status, last_status_change_at)`; FTS5 on `(company, role_title, notes)`.
- **Derived/computed values:** `days_since_update` for `FR-011`.
- **Retention & deletion:** Deleted individually (`FR-009.AC2`) or wiped via `EVT-007`.
- **Volume estimate:** ≤500 rows (~2 MB) per search; ≤1,500 rows (~6 MB) at 3 yrs.

### Entity: `EmailConnection` (DB-005, owner SVC-005) — satisfies [FR-008, NFR-007]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-008 | no | Singleton per user copy |
| `adapter_type` | `TEXT` | no | `imap` | enum `imap\|gmail_oauth` | DEC-014 | no | Selected adapter |
| `email_address` | `TEXT` | no | – | valid email | FR-008 | yes | Connected mailbox |
| `imap_host` | `TEXT` | yes | `NULL` | hostname (TLS port 993) | DEC-014 | no | Used when `adapter_type=imap` |
| `status` | `TEXT` | no | `Connected` | `SM-006` enum (`Connected\|Expired\|Disconnected`) | FR-008.AC3 | no | Connection health |
| `last_checked_at` | `TEXT` (ISO UTC) | yes | `NULL` | UTC timestamp | FR-008 | no | Incremental scan cursor |

- **Relationships:** None (credentials live strictly in `.env` via `PORT-007 SecretStore`, never in SQLite).
- **Indexes & uniqueness:** Singleton PK.
- **Retention & deletion:** Wiped on disconnect or `EVT-007`.
- **Volume estimate:** 1 row (<2 KB).

### Entity: `EmailScanEvent` (DB-005, owner SVC-005) — satisfies [FR-008, BR-006, EC-003]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-008 | no | Scan record ID |
| `provider_message_id` | `TEXT` | no | – | UNIQUE (RFC 822 Message-ID) | FR-008 | no | Idempotency key |
| `sender` | `TEXT` | no | – | ≤255 chars | COM-003 | yes | Sender address |
| `subject` | `TEXT` | no | – | ≤500 chars | FR-008 | yes | Email subject |
| `received_at` | `TEXT` (ISO UTC) | no | – | UTC timestamp | FR-008 | no | Email date |
| `snippet` | `TEXT` | no | – | ≤400 chars (minimized) | NFR-003 | yes | Brief summary only (no full body stored) |
| `detected_status` | `TEXT` | yes | `NULL` | `UnderReview\|Interview\|Offer\|Rejected` | FR-008 | no | Classified status |
| `confidence_score` | `REAL` | no | `0.0` | `0.0–1.0` | BR-006 | no | Auto-update only if `>= 0.85` & 1 candidate role |
| `match_status` | `TEXT` | no | – | `SM-005` enum | BR-006, EC-003 | no | Resolution state |
| `matched_application_id` | `TEXT` | yes | `NULL` | UUIDv7 ref to `SVC-004` | FR-008 | no | Assigned application |

- **Relationships:** Soft ref to `SVC-004`.
- **Indexes & uniqueness:** `UNIQUE(provider_message_id)`; index on `(match_status, received_at)`.
- **Retention & deletion:** Wiped on `EVT-007`.
- **Volume estimate:** ~2,000 rows (~2 MB) at 1 yr; ~6,000 rows (~6 MB) at 3 yrs.

### Entity: `Notification` (DB-006, owner SVC-006) — satisfies [FR-009, COM-001..COM-005]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-009 | no | Notification ID |
| `source_event_id` | `TEXT` | no | – | UNIQUE | DEC-018 | no | Idempotency key |
| `com_type` | `TEXT` | no | – | enum `COM-001\|COM-002\|COM-003\|COM-004\|COM-005` | §7 PRD | no | PRD communication ID |
| `title` | `TEXT` | no | – | ≤160 chars | FR-009 | no | Banner title |
| `body` | `TEXT` | no | – | ≤500 chars | FR-009 | no | Plain-language summary |
| `target_route` | `TEXT` | no | – | UI deep link (e.g. `/tracker/abc`) | FR-009.AC1 | no | Direct navigation link |
| `is_read` | `INTEGER` (bool) | no | `0` | `0\|1` | FR-009 | no | Unread badge count |
| `is_dismissed` | `INTEGER` (bool) | no | `0` | `0\|1` | FR-009 | no | Dismissed flag |
| `created_at` | `TEXT` (ISO UTC) | no | now | UTC timestamp | FR-009 | no | Chronological order |

- **Relationships:** None.
- **Indexes & uniqueness:** `UNIQUE(source_event_id)`; index on `(is_dismissed, is_read, created_at)`.
- **Retention & deletion:** Pruned after 90 days or immediately on `EVT-007`.
- **Volume estimate:** ~1,000 rows (<1 MB) at 1 yr.

### Entity: `OutreachDraft` (DB-007, owner SVC-007 — Next Slice) — satisfies [FR-010, BR-007]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| `id` | `TEXT` (UUIDv7) | no | generated | PK | FR-010 | no | Outreach draft ID |
| `tracked_application_id` | `TEXT` | no | – | UUIDv7 ref to `SVC-004` | FR-010 | no | Linked application |
| `contacts_json` | `TEXT` (JSON array) | no | `[]` | ≤5 `{name, title, profile_url}` | FR-010 | yes | Public hiring manager contacts |
| `draft_message` | `TEXT` | no | – | 10–2,000 chars | FR-010, BR-001 | yes | Editable cold message |
| `sent_manually_at` | `TEXT` (ISO UTC) | yes | `NULL` | UTC timestamp | FR-010, BR-007 | no | User-marked manual send date |
| `created_at` | `TEXT` (ISO UTC) | no | now | UTC timestamp | FR-010 | no | Creation timestamp |

- **Relationships:** Soft ref to `SVC-004`.
- **Indexes & uniqueness:** Index on `(tracked_application_id)`.
- **Retention & deletion:** Wiped on discard or `EVT-007`.
- **Volume estimate:** ~500 rows (<1 MB) at 1 yr.

## 9.3 State machines (for every status-bearing entity)

### SM-001: `JobSource.status` (`SVC-002`)
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
| `Active` | User clicks Pause | `Paused` | None | Excluded from future fetches | PER-001 |
| `Active` | Fetch fails ≥5x or invalid URL | `NeedsAttention` | `consecutive_failures >= 5` or HTTP 4xx/DNS fail | Emit `EVT-006` (`COM-004`) | System (`SVC-002`) |
| `NeedsAttention` | User fixes URL or clicks Retry & succeeds | `Active` | URL validation passes | Reset `consecutive_failures = 0` | PER-001 |
| `NeedsAttention` | User clicks Pause | `Paused` | None | Suppresses further alerts (`COM-004`) | PER-001 |
| `Paused` | User clicks Resume | `Active` | URL valid | Included in next manual fetch | PER-001 |
States: `Active`, `Paused`, `NeedsAttention` · Terminal: none (hard delete removes row) · Illegal transitions → `409 INVALID_SOURCE_TRANSITION`.

### SM-002: `JobListing.status` (`SVC-002`)
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
| `New` | User clicks Approve | `Approved` | None | Emit `EVT-002` | PER-001 |
| `New` | User clicks Skip | `Skipped` | None | Show Undo toast (`FR-004.AC3`) | PER-001 |
| `New` | Age > 14 days unreviewed | `Archived` | `age_days >= 14` (`BR-005`) | Set `archived_at` | System (`SVC-002`) |
| `Skipped` / `Archived` | User clicks Restore / Undo | `New` | None | Returns to Daily Feed (`FR-004.AC3`) | PER-001 |
| `Approved` | User confirms Applied in `SVC-004` | `Applied` | `TrackedApplication` created | Synced via `API-006` | System (`SVC-004`) |
| `Approved` | User clicks Withdraw/Skip or JD closed | `Skipped` / `Expired` | None | Excluded from tracker (`JRN-003` step 3, `EC-005`) | PER-001 |
States: `New`, `Approved`, `Skipped`, `Archived`, `Applied`, `Expired` · Terminal: `Applied` · Illegal transitions → `409 INVALID_LISTING_TRANSITION`.

### SM-003: `ApplicationPack.status` (`SVC-003`)
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
| `Drafting` | LLM + `BR-001` verifier pass | `Ready` | 100% claims mapped to `ResumeBullet.id` | Log AI cost (`DEC-027`) | System (`SVC-003`) |
| `Drafting` | JD unreadable / LLM fail / `BR-001` fail | `Failed` | Retries exhausted | Preserve job & show Retry/Manual JD | System (`SVC-003`) |
| `Ready` / `Exported` | User edits text or regenerates | `Edited` | New `version_num` saved (prior kept for revert) | Save draft immediately (`FR-006`) | PER-001 |
| `Ready` / `Edited` | User exports PDF via Tectonic | `Exported` | Tectonic exits 0 | Store PDF blob (`FR-006.AC2`) | PER-001 |
| `Failed` | User retries or pastes JD | `Drafting` | Non-empty JD text | Start new generation run | PER-001 |
States: `Drafting`, `Ready`, `Edited`, `Exported`, `Failed` · Terminal: none · Illegal transitions → `409 INVALID_PACK_TRANSITION`.

### SM-004: `TrackedApplication.status` (`SVC-004`)
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
| `Applied` | High-confidence email (`EVT-003`) or manual edit | `UnderReview` | `confidence >= 0.85` & unique role (`BR-006`) | Append timeline entry, update `last_status_change_at` | PER-001, System (`SVC-005`) |
| `Applied` / `UnderReview` | High-confidence email or manual edit | `Interview` | Forward progression (or manual override) | Append timeline entry | PER-001, System (`SVC-005`) |
| `Applied` / `UnderReview` / `Interview` | High-confidence email or manual edit | `Offer` / `Rejected` | Forward progression (or manual override) | Append timeline entry | PER-001, System (`SVC-005`) |
| Any non-terminal | User marks Withdrawn | `Withdrawn` | Manual user action only | Append timeline entry | PER-001 |
| Any state | User manual status override (`BR-006` exception) | Any valid state | `manual_override = true` | Append override note to timeline | PER-001 |
States: `Applied`, `UnderReview`, `Interview`, `Offer`, `Rejected`, `Withdrawn` · Terminal (for auto-updates): `Offer`, `Rejected`, `Withdrawn` (out-of-order older emails never regress an advanced state automatically; they append a timeline note only). Illegal automated transitions → ignored & logged (`409 INVALID_STATUS_TRANSITION` on invalid API calls).

### SM-005: `EmailScanEvent.match_status` (`SVC-005`)
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
| *(new)* | Promotional / unrelated email | `Ignored` | Not linked to any tracked company | Stored by `provider_message_id` only | System (`SVC-005`) |
| *(new)* | High-confidence match to 1 tracked role | `AutoMatched` | `confidence >= 0.85` & `candidate_count == 1` (`BR-006`) | Emit `EVT-003` | System (`SVC-005`) |
| *(new)* | Ambiguous company match (≥2 roles or `<0.85`) | `NeedsReview` | `BR-006`, `EC-003` | Emit `EVT-004` (`COM-003`) | System (`SVC-005`) |
| `NeedsReview` | User links email to specific application | `ManuallyAssigned` | Valid `tracked_application_id` | Emit `EVT-003` with `manual=true` | PER-001 |
| `NeedsReview` | User clicks Dismiss | `Dismissed` | None | Remove from review drawer | PER-001 |
States: `Ignored`, `AutoMatched`, `NeedsReview`, `ManuallyAssigned`, `Dismissed` · Terminal: `AutoMatched`, `ManuallyAssigned`, `Dismissed`, `Ignored` · Illegal transitions → `409 INVALID_EMAIL_REVIEW_TRANSITION`.

### SM-006: `EmailConnection.status` (`SVC-005`)
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
| *(new)* / `Disconnected` | User saves & passes `test_connection()` | `Connected` | Read-only login succeeds (`SEC-004`) | Store non-secret connection config | PER-001 |
| `Connected` | Auth error / token expired during check | `Expired` | `401`/IMAP auth failure (`FR-008.AC3`) | Emit `EVT-006` (`COM-004`); leave tracker untouched | System (`SVC-005`) |
| `Expired` | User updates App Password / re-authorizes | `Connected` | `test_connection()` passes | Clear error banner | PER-001 |
| `Connected` / `Expired` | User clicks Disconnect or `EVT-007` clear | `Disconnected` | None | Delete connection row (`DB-005`); manual tracking continues | PER-001, System |
States: `Connected`, `Expired`, `Disconnected` · Terminal: none · Illegal transitions → `409 INVALID_CONNECTION_TRANSITION`.

## 9.4 Identity, keys and deduplication
- **Primary keys:** Time-ordered `UUIDv7` (generated in `shared/ids.py`) across all 7 services.
- **60-day cross-source deduplication (`BR-002`):** `discovery-service` computes two keys for every fetched listing:
  1. `dedup_url_hash = sha256(canonical_url)` (strips tracking query params `utm_*`, `refId`, `trk`, trailing slashes, lowercases host).
  2. `dedup_composite_key = f"{norm(company)}|{norm(title)}|{norm(location)}"` where `norm()` lowercases, strips punctuation/legal suffixes (`Pvt Ltd`, `India`, `Inc`), collapses whitespace, and maps city aliases (`Bangalore` → `bengaluru`, `Gurgaon` → `gurugram`, `Bombay` → `mumbai`).
  - A listing is dropped as duplicate if either key matches any row in `JobListing` with `first_seen_at >= now - 60 days`. Tie-break when both LinkedIn & Greenhouse return the same job in one run (`EC-002`): prefer the official ATS (`greenhouse`/`lever`/`ashby`) record because its description text is cleaner.

## 9.5 Consistency and transactions
- **Single-service consistency:** Strong ACID consistency inside each service's SQLite WAL transaction (`BEGIN IMMEDIATE`).
- **Cross-service consistency:** Eventual consistency via **Transactional Outbox** (`outbox_events` table written in the same SQLite transaction as the domain mutation). Background `asyncio` dispatcher delivers events with `Event-ID` headers; consumers record processed `Event-ID`s in `processed_events` for strict idempotency.
- **Full data-clear saga (`FR-009.AC2`, `NFR-003`):** `SVC-001` wipes `DB-001` + `blobs/profile/`, emits `EVT-007` synchronously/outbox to `SVC-002`–`SVC-007`, and verifies all 6 peer acknowledgements within `<5s` (returning partial-error details if any service is unreachable so the user can retry cleanly).

## 9.6 Migrations, seed and fixtures
- **Tool:** Alembic `1.20.1` per service (`services/<name>/migrations/`), naming `YYYYMMDD_HHMM_<slug>.py`, `render_as_batch=True` for SQLite.
- **Policy:** `expand → migrate → contract` (new columns nullable/defaulted first; old columns dropped only in a subsequent minor release).
- **Seed & fixtures:** `tools/seed_dev.py` populates a synthetic Indian software-engineer master resume (18 bullets), 3 ATS boards, 25 sample listings, and 4 tracked apps (including 2 roles at the same company for `EC-003`). Anonymised JSON/HTML/EML fixtures live in `services/*/tests/fixtures/`.

## 9.7 Backup, restore, export, deletion
- **Backup & Restore:** `tools/backup.py` (invoked via `make backup` and automatically before `make update`) uses SQLite's online `.backup()` API to snapshot `DB-001`–`DB-007` + `data/blobs/` + `bundle-manifest.json` into `data/backups/jobgers-backup-YYYYMMDD-HHMMSS.zip`. `make restore FILE=...` stops services, verifies manifest checksums, restores files, and runs `/readyz` checks.
- **Tracker Export (`FR-007.AC3`):** `SVC-004` (`API-010`) streams `.xlsx` (via `openpyxl` `3.1.5`) or `.csv` containing all tracked applications, statuses, dates, links, and notes.
- **Full Deletion (`FR-009.AC2`, `NFR-003`):** `API-003` triggers `EVT-007` across all services, executes `DELETE` + `VACUUM` on all SQLite files, unlinks all blob files, and verifies zero remaining rows in `<5s`.

## 9.8 File / blob data
- **Locations:** `data/blobs/profile/` (uploaded master resumes, max **10 MB**, allowed `.pdf`, `.docx`, `.txt`, `.md`, validated by magic bytes + size limit `EC-004`) and `data/blobs/pack/` (generated `.tex` and `.pdf` files named `Resume-{Company}-{Role}-v{version}.pdf` and `CoverLetter-{Company}-{Role}-v{version}.pdf`).
- **Cleanup:** Deleting a `TrackedApplication` or `ApplicationPack` unlinks orphaned PDFs; `EVT-007` wipes all blob directories.

---

# 10. Data flow between services

## 10.1 Rules
| Rule | Decision |
|---|---|
| When to use sync call vs async event | **Sync HTTP (`API-xxx`):** UI reads/writes and immediate prerequisite lookups (e.g., `pack-service` reading master bullets from `profile-service`). **Async Event (`EVT-xxx`):** notifications, post-fetch summaries, email status propagation, and cascading data clear. |
| Who may write which data (single writer principle) | Only the owning `SVC-xxx` writes to its `DB-xxx`. Consumers never mutate another service's store directly. |
| How read-only copies are kept in sync | No duplicated mutable tables; services query live via sync `API-xxx` (fast localhost <10 ms) or store immutable snapshot metadata (e.g., `company`, `role_title` on `TrackedApplication`). |
| Failure propagation (timeout, retry, circuit breaker, dead-letter) | Timeouts: `5s` internal, `30s` external connectors, `90s` LLM. 3 retries with exponential backoff+jitter. Outbox events failing >10 attempts move to `outbox_dead_letter` and log an alert. |
| Ordering and idempotency guarantees | At-least-once delivery; consumers deduplicate via `Event-ID` (`processed_events` table); `SM-004` ignores out-of-order older email timestamps. |
| Correlation ID propagation | `apps/web-ui` generates `X-Correlation-ID` (UUIDv4) per user action; every sync HTTP call and async outbox envelope forwards it into `structlog`. |
| Service-to-service transport inside the bundle (never direct imports) | Localhost HTTP/1.1 JSON (`127.0.0.1:8001–8007`) with `X-Jobgers-Session` header; zero Python cross-service imports. |
| Contract compatibility rule for partial upgrades | Additive JSON fields only within `/v1`; consumers ignore unknown fields and support `v1.(N-1)` payloads. |

## 10.2 Flow per PRD journey (one per JRN)

### FLW-001: First-time personal workspace setup (`JRN-001`)
```mermaid
sequenceDiagram
  actor U as User (PER-001)
  participant UI as apps/web-ui
  participant S1 as SVC-001 (profile)
  participant S2 as SVC-002 (discovery)
  participant S5 as SVC-005 (email-sync)
  participant P3 as PORT-003 (EmailReader)
  U->>UI: Upload master resume & preferences
  UI->>S1: API-002 / API-001
  S1-->>UI: Profile Ready + parsed bullets
  U->>UI: Add LinkedIn/Naukri, ATS & career pages
  UI->>S2: API-004 (save & validate URLs)
  S2-->>UI: Active sources list
  U->>UI: Configure read-only IMAP / Gmail
  UI->>S5: API-011 (test & save connection)
  S5->>P3: Verify read-only login
  P3-->>S5: OK
  S5-->>UI: Email Tracking Connected
```
| Step | From → To | Mechanism (API/EVT/PORT) | Payload (contract ID) | Failure handling | PRD step/FR |
|---|---|---|---|---|---|
| 1 | UI → SVC-001 | Sync HTTP `API-002`, `API-001` | `ResumeUploadRequest`, `ProfileUpdate` | `422` keeps entered preferences, shows file fix message (`EC-004`) | JRN-001.1 / FR-001 |
| 2 | UI → SVC-002 | Sync HTTP `API-004` | `JobSourceCreate` | Unreachable URL marks that source `NeedsAttention`, keeps others active | JRN-001.2 / FR-002 |
| 3 | UI → SVC-005 → PORT-003 | Sync HTTP `API-011` + Port | `EmailConnectionConfig` | Auth fail shows manual-only fallback notice without blocking setup | JRN-001.3 / FR-008 |

### FLW-002: On-demand daily job discovery and approval (`JRN-002`)
```mermaid
sequenceDiagram
  actor U as User (PER-001)
  participant UI as apps/web-ui
  participant S2 as SVC-002 (discovery)
  participant S1 as SVC-001 (profile)
  participant P2 as PORT-002 (JobSource)
  participant S6 as SVC-006 (notification)
  participant S3 as SVC-003 (pack)
  U->>UI: Click "Fetch New Jobs"
  UI->>S2: API-005 (POST /v1/discovery/fetch)
  S2->>S1: API-001 (GET preferences)
  S1-->>S2: SearchPreferences
  S2->>P2: search(prefs) across active sources
  P2-->>S2: RawJobs (or partial source error)
  S2->>S6: EVT-001 (fetch_completed) / EVT-006 (if source failed)
  S2-->>UI: 20–30 deduplicated new listings (BR-002)
  U->>UI: Click Approve or Skip
  UI->>S2: API-006 (PATCH status)
  S2->>S3: EVT-002 (job_approved, async)
  S2-->>UI: Updated feed + Undo toast
```
| Step | From → To | Mechanism (API/EVT/PORT) | Payload (contract ID) | Failure handling | PRD step/FR |
|---|---|---|---|---|---|
| 1 | UI → SVC-002 → SVC-001 & PORT-002 | Sync `API-005`, `API-001` + Port | `FetchRunStart`, `SearchPreferences` | Mid-fetch drop preserves collected listings + shows Retry (`EC-001`) | JRN-002.1 / FR-003 |
| 2 | SVC-002 → SVC-006 | Async `EVT-001`, `EVT-006` | `FetchCompletedEvent`, `IntegrationIssueEvent` | Outbox retries if `SVC-006` busy; partial-source warning shown | JRN-002.2 / FR-009 |
| 3 | UI → SVC-002 → SVC-003 | Sync `API-006` + Async `EVT-002` | `JobStatusPatch`, `JobApprovedEvent` | Save failure keeps card in place + Retry; Skip supports Undo/Restore | JRN-002.3 / FR-004 |

### FLW-003: Prepare tailored application pack, apply, and confirm (`JRN-003`)
```mermaid
sequenceDiagram
  actor U as User (PER-001)
  participant UI as apps/web-ui
  participant S3 as SVC-003 (pack)
  participant S1 as SVC-001 (profile)
  participant S2 as SVC-002 (discovery)
  participant P1 as PORT-001 (LLMProvider)
  participant P4 as PORT-004 (Tectonic)
  participant S4 as SVC-004 (tracker)
  U->>UI: Click "Generate Application Pack"
  UI->>S3: API-007 (POST /v1/packs/generate)
  S3->>S1: API-001 (GET master bullets)
  S3->>S2: API-006 (GET job description)
  S3->>P1: generate_structured(tailor_pack)
  P1-->>S3: Structured pack + bullet IDs (BR-001 verified)
  S3-->>UI: Tailored resume, cover letter, skills
  U->>UI: Edit / Regenerate / Download PDF
  UI->>S3: API-008 (PATCH / export PDF)
  S3->>P4: render_pdf(.tex)
  P4-->>S3: PDF bytes
  S3-->>UI: Downloadable PDF (or .tex fallback)
  U->>UI: Apply externally, click "Mark as Applied"
  UI->>S4: API-009 (POST /v1/applications)
  S4->>S3: API-008 (GET pack metadata snapshot)
  S4->>S2: API-006 (PATCH status=Applied)
  S4-->>UI: Application Tracker entry created
```
| Step | From → To | Mechanism (API/EVT/PORT) | Payload (contract ID) | Failure handling | PRD step/FR |
|---|---|---|---|---|---|
| 1 | UI → SVC-003 → SVC-001/002/PORT-001 | Sync `API-007`, `API-001`, `API-006` + Port | `PackGenerateRequest` | Unreadable JD → prompt manual paste (`EC-005`); `BR-001` violation → auto-retry once else fail safely | JRN-003.1 / FR-005 |
| 2 | UI → SVC-003 → PORT-004 | Sync `API-008` + Port | `PackEditRequest`, `PdfExportResponse` | Tectonic error returns `.tex`/plain-text fallback (`FR-006.AC3`); prior version kept for revert | JRN-003.2 / FR-006 |
| 3 | UI → SVC-004 → SVC-003 & SVC-002 | Sync `API-009`, `API-008`, `API-006` | `ApplicationCreateRequest` | Withdraw/Skip does not create tracker row (`BR-004`); save error preserves UI state | JRN-003.3 / FR-007 |

### FLW-004: Track application progress from email updates (`JRN-004`)
```mermaid
sequenceDiagram
  actor U as User (PER-001)
  participant UI as apps/web-ui
  participant S5 as SVC-005 (email-sync)
  participant S4 as SVC-004 (tracker)
  participant P3 as PORT-003 (EmailReader)
  participant S6 as SVC-006 (notification)
  U->>UI: Click "Check Emails"
  UI->>S5: API-011 (POST /v1/email/check)
  S5->>S4: API-009 (GET active tracked apps)
  S5->>P3: list_messages(since) (read-only)
  P3-->>S5: Recent message headers & snippets
  S5->>S4: EVT-003 (high-confidence status update)
  S5->>S6: EVT-003 / EVT-004 (ambiguous) / EVT-006 (auth expired)
  S5-->>UI: Scan summary + ambiguous count
  U->>UI: Resolve ambiguous email or export tracker
  UI->>S5: API-012 (POST resolve/dismiss)
  UI->>S4: API-010 (GET export .xlsx/.csv)
  S4-->>UI: Updated tracker / spreadsheet file
```
| Step | From → To | Mechanism (API/EVT/PORT) | Payload (contract ID) | Failure handling | PRD step/FR |
|---|---|---|---|---|---|
| 1 | UI → SVC-005 → SVC-004 & PORT-003 | Sync `API-011`, `API-009` + Port | `EmailCheckResponse` | Expired auth leaves tracker untouched + emits `EVT-006` Reconnect banner (`FR-008.AC3`) | JRN-004.1 / FR-008 |
| 2 | SVC-005 → SVC-004 & SVC-006 | Async `EVT-003`, `EVT-004` | `EmailStatusDetectedEvent`, `AmbiguousEmailEvent` | Multi-role same-company email never auto-overwrites; flagged `NeedsReview` (`EC-003`, `BR-006`) | JRN-004.2 / FR-008, FR-009 |
| 3 | UI → SVC-005 / SVC-004 | Sync `API-012`, `API-009`, `API-010` | `AmbiguousResolveRequest`, `TrackerExport` | Confirmation prompt before delete; manual override always available | JRN-004.3 / FR-007, FR-008 |

### FLW-005: Hiring manager cold outreach and response review (`JRN-005` — Next / Later)
```mermaid
sequenceDiagram
  actor U as User (PER-001)
  participant UI as apps/web-ui
  participant S7 as SVC-007 (outreach)
  participant S4 as SVC-004 (tracker)
  participant S1 as SVC-001 (profile)
  participant P5 as PORT-005 (ContactFinder)
  participant P1 as PORT-001 (LLMProvider)
  U->>UI: Click "Find Hiring Manager & Draft Message"
  UI->>S7: API-014 (POST /v1/outreach/discover)
  S7->>S4: API-009 (GET application details)
  S7->>S1: API-001 (GET master bullets)
  S7->>P5: find_contacts(company, role)
  P5-->>S7: Public contacts (or empty)
  S7->>P1: generate_structured(draft_outreach)
  P1-->>S7: Truthful draft (BR-001)
  S7-->>UI: Contacts + editable draft (manual copy/send only)
  U->>UI: Copy, send manually, mark "Outreach Sent"
  UI->>S7: API-014 (PATCH mark_sent_manually=true)
  S7->>S4: API-009 (PATCH log outreach sent on timeline)
  U->>UI: Open "Insights & Follow-Ups" (Later)
  UI->>S4: API-010 (GET /v1/insights)
  S4-->>UI: Response rates + 14-day silent reminders
```
| Step | From → To | Mechanism (API/EVT/PORT) | Payload (contract ID) | Failure handling | PRD step/FR |
|---|---|---|---|---|---|
| 1 | UI → SVC-007 → SVC-004/001/PORT-005/001 | Sync `API-014` + Ports | `OutreachDiscoverRequest` | No contact found still returns editable role template (`FR-010.AC2`); zero auto-sending (`BR-007`) | JRN-005.1 / FR-010 |
| 2 | UI → SVC-007 → SVC-004 | Sync `API-014`, `API-009` | `OutreachUpdateRequest` | Discard has zero effect on `TrackedApplication` | JRN-005.2 / FR-010 |
| 3 | UI → SVC-004 | Sync `API-010` (`GET /v1/insights`) | `InsightsResponse` | <5 tracked apps shows friendly empty-state while still listing 14-day silent apps (`FR-011.AC2`) | JRN-005.3 / FR-011 |

## 10.3 Data ownership & movement matrix
| Data | Source of truth | Copies held by | Sync method | Max staleness | PII / sensitive? |
|---|---|---|---|---|---|
| Master profile & `ResumeBullet` | `DB-001` (`SVC-001`) | None (read live via `API-001`) | Sync HTTP | 0s (live) | Yes (PII) |
| Job sources & listings | `DB-002` (`SVC-002`) | Immutable `company`/`role`/`url` snapshot in `DB-004` | On confirm (`API-009`) | Immutable snapshot | No |
| Application packs & PDFs | `DB-003` (`SVC-003`) | `application_pack_id` ref in `DB-004` | Sync HTTP | 0s (live) | Yes (PII) |
| Tracked applications | `DB-004` (`SVC-004`) | None (read live by `SVC-005`/`SVC-007`) | Sync HTTP | 0s (live) | Yes (notes/timeline) |
| Email connection & scan snippets | `DB-005` (`SVC-005`) | Timeline summary appended to `DB-004` on match | Async `EVT-003` | <5s (outbox) | Yes (PII/credentials in `.env`) |
| Notifications | `DB-006` (`SVC-006`) | None | Async `EVT-001/003/004/005/006` | <5s (outbox) | Low (company/role names) |
| Outreach drafts | `DB-007` (`SVC-007`) | Sent date summary logged in `DB-004` timeline | Sync HTTP | 0s | Yes (contacts/draft) |

---

# 11. Interfaces and contracts (contract-first)

**Contract location:** `/contracts/openapi/*.yaml` (OpenAPI `3.1.0`) and `/contracts/events/*.schema.json` (JSON Schema Draft `2020-12`). Pydantic models and TypeScript UI clients are generated/validated from these files. **Versioning:** `/v1/...` + SemVer (`1.x.y`); additive changes only in `v1`; breaking changes require `/v2` + ADR + 1 minor overlap window.

### API-001: `GET / PUT /v1/profile`
- **Owner:** `SVC-001` · **Satisfies:** [FR-001.AC1]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `ProfileUpdate` (≥1 target title, ≤10 titles, India location/remote, ≤50 exclusions, optional `min_salary_inr >= 0`).
- **Success response:** `200 OK` (`MasterProfile` + `bullets[]`).
- **Errors:** `422 VALIDATION_ERROR` (missing title/location) · `500 STORAGE_ERROR`.
- **Idempotency / rate limit / pagination:** `PUT` idempotent; local single-user (no rate limit).

### API-002: `POST /v1/profile/resume/upload`
- **Owner:** `SVC-001` · **Satisfies:** [FR-001.AC1, FR-001.AC2, EC-004]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `multipart/form-data` (`.pdf`/`.docx`/`.txt`/`.md`, ≤10 MB, magic-byte check) or JSON `{raw_text}`.
- **Success response:** `200 OK` (parsed `ResumeBullet[]` with stable UUIDv7 IDs).
- **Errors:** `413 FILE_TOO_LARGE` (>10 MB, `EC-004`) · `422 INVALID_RESUME_FILE` (empty/corrupt, `FR-001.AC2`).
- **Idempotency / rate limit / pagination:** `Idempotency-Key` supported; preserves existing preferences on error.

### API-003: `POST /v1/data/clear-all`
- **Owner:** `SVC-001` · **Satisfies:** [FR-009.AC2, NFR-003]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `{confirm: true}`.
- **Success response:** `200 OK` (`{cleared_services: [SVC-001..SVC-007], elapsed_ms: <5000}`).
- **Errors:** `400 CONFIRMATION_REQUIRED` · `500 PARTIAL_CLEAR_ERROR` (names unreachable service for retry).
- **Idempotency / rate limit / pagination:** Idempotent.

### API-004: `GET / POST / PATCH / DELETE /v1/sources`
- **Owner:** `SVC-002` · **Satisfies:** [FR-002.AC1, FR-002.AC2, EC-004]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `JobSourceCreate` (valid URL, max 50 watched companies).
- **Success response:** `200/201` (`JobSource` with status `Active|Paused|NeedsAttention`).
- **Errors:** `409 DUPLICATE_SOURCE_URL` · `422 MAX_SOURCES_EXCEEDED` (>50) · `422 UNREACHABLE_SOURCE_URL` (`FR-002.AC2`).
- **Idempotency / rate limit / pagination:** `Idempotency-Key` on `POST`; paginated (`limit=100`).

### API-005: `POST /v1/discovery/fetch` & `GET /v1/discovery/runs/{run_id}`
- **Owner:** `SVC-002` · **Satisfies:** [FR-003.AC1, FR-003.AC2, FR-003.AC3, BR-002, BR-003]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `{}` (strictly manual trigger, `BR-003`; rejects if a run is already in progress).
- **Success response:** `202 Accepted` (`{run_id}`) + `GET` returns live per-source progress, `new_unique_count`, `partial_errors[]`.
- **Errors:** `409 FETCH_ALREADY_RUNNING` · `422 NO_ACTIVE_SOURCES`.
- **Idempotency / rate limit / pagination:** Single active run mutex; partial listings saved immediately (`EC-001`).

### API-006: `GET /v1/jobs` & `PATCH /v1/jobs/{id}/status`
- **Owner:** `SVC-002` · **Satisfies:** [FR-003, FR-004.AC1..AC3, BR-005]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** Query filters (`status`, `company`, `source`, `q`, `limit`, `cursor`); `PATCH` `{status, description_text?}` validated by `SM-002`.
- **Success response:** `200 OK` (`JobListing` or paginated list).
- **Errors:** `404 JOB_NOT_FOUND` · `409 INVALID_LISTING_TRANSITION`.
- **Idempotency / rate limit / pagination:** Cursor pagination (`default=30`).

### API-007: `POST /v1/packs/generate` & `POST /v1/packs/{id}/regenerate`
- **Owner:** `SVC-003` · **Satisfies:** [FR-005.AC1, FR-005.AC2, FR-006.AC1, BR-001, EC-005]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `{job_listing_id, manual_jd_text?}` / `{guidance: <=300 chars}`.
- **Success response:** `201 Created` (`ApplicationPack` with `selected_bullet_ids[]` verified against `SVC-001`).
- **Errors:** `422 JD_UNREADABLE` (`EC-005`, prompts manual paste) · `422 TRUTHFULNESS_CHECK_FAILED` (`BR-001`) · `429 BUDGET_CAP_REACHED` (`DEC-027`) · `503 LLM_UNAVAILABLE` (`EC-001`).
- **Idempotency / rate limit / pagination:** `Idempotency-Key` supported.

### API-008: `GET / PATCH /v1/packs/{id}`, `POST /v1/packs/{id}/revert`, `POST /v1/packs/{id}/export/pdf`
- **Owner:** `SVC-003` · **Satisfies:** [FR-006.AC1, FR-006.AC2, FR-006.AC3]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `PATCH` `{resume_tex_source, cover_letter_text, recommended_skills}`.
- **Success response:** `200 OK` (`ApplicationPack` or `application/pdf` stream with clean filename).
- **Errors:** `404 PACK_NOT_FOUND` · `409 NO_PRIOR_VERSION` · `500 PDF_RENDER_FAILED` (includes `.tex` fallback link, `FR-006.AC3`).
- **Idempotency / rate limit / pagination:** `PATCH` & `export/pdf` idempotent.

### API-009: `GET / POST / PATCH / DELETE /v1/applications`
- **Owner:** `SVC-004` · **Satisfies:** [FR-007.AC1, FR-007.AC2, BR-004]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `ApplicationCreate` (allows multiple distinct rows per company, `FR-007.AC2`); `PATCH` supports `manual_override=true` (`SM-004`).
- **Success response:** `200/201` (`TrackedApplication` + timeline).
- **Errors:** `404 APPLICATION_NOT_FOUND` · `409 INVALID_STATUS_TRANSITION`.
- **Idempotency / rate limit / pagination:** `Idempotency-Key` on `POST`; cursor pagination (`default=50`).

### API-010: `GET /v1/applications/export` & `GET /v1/insights`
- **Owner:** `SVC-004` · **Satisfies:** [FR-007.AC3, FR-011.AC1, FR-011.AC2]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `format=xlsx|csv`; optional `from_date`, `to_date`.
- **Success response:** `200 OK` (binary `.xlsx`/`.csv` stream or `InsightsResponse` with `min_threshold_met` flag for `<5` apps).
- **Errors:** `400 UNSUPPORTED_FORMAT` · `500 EXPORT_FAILED`.
- **Idempotency / rate limit / pagination:** Read-only idempotent.

### API-011: `GET / PUT / DELETE /v1/email/connection` & `POST /v1/email/check`
- **Owner:** `SVC-005` · **Satisfies:** [FR-008.AC1, FR-008.AC2, FR-008.AC3]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `{adapter_type: imap|gmail_oauth, email_address, imap_host?}`.
- **Success response:** `200 OK` (connection status or scan summary `{auto_updated, ambiguous_flagged, ignored}`).
- **Errors:** `401 EMAIL_AUTH_EXPIRED` (`FR-008.AC3`, leaves tracker untouched) · `503 EMAIL_PROVIDER_UNREACHABLE`.
- **Idempotency / rate limit / pagination:** `POST /check` deduplicates by RFC 822 `Message-ID`.

### API-012: `GET /v1/email/ambiguous` & `POST /v1/email/ambiguous/{id}/resolve`
- **Owner:** `SVC-005` · **Satisfies:** [FR-008.AC2, BR-006, EC-003]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `{action: assign|dismiss, tracked_application_id?}`.
- **Success response:** `200 OK` (`EmailScanEvent` updated to `ManuallyAssigned` or `Dismissed`).
- **Errors:** `404 EMAIL_EVENT_NOT_FOUND` · `422 APPLICATION_ID_REQUIRED`.
- **Idempotency / rate limit / pagination:** Idempotent; paginated (`default=25`).

### API-013: `GET /v1/notifications`, `PATCH /v1/notifications/{id}/dismiss`, `POST /v1/notifications/read-all`
- **Owner:** `SVC-006` · **Satisfies:** [FR-009.AC1, COM-001..COM-005]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** Query `unread_only=true|false`.
- **Success response:** `200 OK` (`{unread_count, items[]}`).
- **Errors:** `404 NOTIFICATION_NOT_FOUND`.
- **Idempotency / rate limit / pagination:** Idempotent; cursor pagination (`default=30`).

### API-014: `POST /v1/outreach/discover` & `GET / PATCH / DELETE /v1/outreach/{id}` *(Next Slice)*
- **Owner:** `SVC-007` · **Satisfies:** [FR-010.AC1, FR-010.AC2, BR-001, BR-007]
- **Auth / role:** `X-Jobgers-Session` (`PER-001`)
- **Request schema / validation (BR links):** `{tracked_application_id}`; `PATCH` `{draft_message?, mark_sent_manually?: bool}`.
- **Success response:** `200/201` (`OutreachDraft` with `contacts[]` and editable message).
- **Errors:** `404 APPLICATION_NOT_FOUND` · `503 FEATURE_DISABLED` (when `FEATURE_OUTREACH_ENABLED=false`).
- **Idempotency / rate limit / pagination:** `Idempotency-Key` supported.

### EVT-001: `discovery.fetch_completed.v1`
- **Producer / consumers:** `SVC-002` → `SVC-006` · **Trigger:** Manual job fetch finishes (`FR-003`, `COM-001`)
- **Payload schema:** `{event_id, correlation_id, run_id, new_unique_count, below_target_20: bool, failed_sources[]}` · **Delivery:** At-least-once HTTP outbox, idempotent by `event_id`
- **Retry / dead-letter:** 10 retries w/ backoff → `outbox_dead_letter` · **Schema version policy:** Additive in `v1`

### EVT-002: `discovery.job_approved.v1`
- **Producer / consumers:** `SVC-002` → `SVC-003` · **Trigger:** User approves a job listing (`FR-004.AC1`)
- **Payload schema:** `{event_id, correlation_id, job_listing_id, company, title}` · **Delivery:** At-least-once HTTP outbox, idempotent
- **Retry / dead-letter:** 10 retries → `outbox_dead_letter` · **Schema version policy:** Additive in `v1`

### EVT-003: `email.status_detected.v1`
- **Producer / consumers:** `SVC-005` → `SVC-004`, `SVC-006` · **Trigger:** High-confidence email match or manual assignment (`FR-008.AC1`, `COM-002`)
- **Payload schema:** `{event_id, correlation_id, tracked_application_id, new_status, email_date, subject, snippet, manual: bool}` · **Delivery:** At-least-once HTTP outbox, ordered by `email_date`, idempotent
- **Retry / dead-letter:** 10 retries → `outbox_dead_letter` · **Schema version policy:** Additive in `v1`

### EVT-004: `email.ambiguous_flagged.v1`
- **Producer / consumers:** `SVC-005` → `SVC-006` · **Trigger:** Ambiguous company email detected (`FR-008.AC2`, `COM-003`)
- **Payload schema:** `{event_id, correlation_id, email_event_id, sender, subject, candidate_company, candidate_app_ids[]}` · **Delivery:** At-least-once HTTP outbox, idempotent
- **Retry / dead-letter:** 10 retries → `outbox_dead_letter` · **Schema version policy:** Additive in `v1`

### EVT-005: `tracker.silent_followup_due.v1` *(Later Slice)*
- **Producer / consumers:** `SVC-004` → `SVC-006` · **Trigger:** Tracked app stays `Applied` ≥14 days (`FR-011`, `COM-005`)
- **Payload schema:** `{event_id, correlation_id, tracked_application_id, company, role_title, days_silent}` · **Delivery:** At-least-once HTTP outbox, throttled 1/14 days in `SVC-006`
- **Retry / dead-letter:** 10 retries → `outbox_dead_letter` · **Schema version policy:** Additive in `v1`

### EVT-006: `system.integration_issue.v1`
- **Producer / consumers:** `SVC-002`, `SVC-005` → `SVC-006` · **Trigger:** Job source marked `NeedsAttention` or email auth expires (`COM-004`)
- **Payload schema:** `{event_id, correlation_id, component, target_name, reason, action_route}` · **Delivery:** At-least-once HTTP outbox, deduped once per failed run
- **Retry / dead-letter:** 10 retries → `outbox_dead_letter` · **Schema version policy:** Additive in `v1`

### EVT-007: `workspace.data_clear_requested.v1`
- **Producer / consumers:** `SVC-001` → `SVC-002`, `SVC-003`, `SVC-004`, `SVC-005`, `SVC-006`, `SVC-007` · **Trigger:** User confirms "Clear All Personal Data" (`FR-009.AC2`, `NFR-003`)
- **Payload schema:** `{event_id, correlation_id, requested_at}` · **Delivery:** Synchronous HTTP fan-out with 4s timeout + outbox fallback, idempotent wipe
- **Retry / dead-letter:** Immediate retry on failure; surfaces incomplete wipe in `API-003` · **Schema version policy:** Additive in `v1`

---

# 12. Integrations and provider-agnostic design

> Principle: **the core never imports a vendor SDK.** Every external capability sits behind a **port** (an interface the core owns). Providers are **adapters** selected by configuration. Swapping a provider = new adapter + config change, zero core changes.

## 12.1 Port catalog
| ID | Port (capability) | Used by | Methods (signature summary) | Adapters planned | Default | Test double |
|---|---|---|---|---|---|---|
| PORT-001 | `LLMProvider` | SVC-003, SVC-005, SVC-007 | `generate_structured(task, schema, input, model_override?) → StructuredResult` | `GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`, `OllamaLocalAdapter` | Config-driven (`AI_PROVIDER`, example `gemini`) | `DeterministicFakeLLM` |
| PORT-002 | `JobSource` | SVC-002 | `validate(config) → bool`, `search(prefs) → list[RawJob]`, `read_description(url) → str` | `ApifyLinkedInAdapter`, `ApifyNaukriAdapter`, `GreenhouseApiAdapter`, `LeverApiAdapter`, `AshbyApiAdapter`, `CareerPageHtmlAdapter` | Active configured sources | `RecordedFixtureJobSource` |
| PORT-003 | `EmailReader` | SVC-005 | `test_connection() → bool`, `list_messages(since) → list[EmailHeader]`, `get_snippet(msg_id) → EmailSnippet` (read-only) | `ImapReadOnlyAdapter`, `GmailOAuthAdapter` | `ImapReadOnlyAdapter` | `FakeReadOnlyInbox` |
| PORT-004 | `DocumentRenderer` | SVC-003 | `render_pdf(tex_source: str) → bytes`, `render_tex(template, ctx) → str` | `TectonicLatexAdapter` | `TectonicLatexAdapter` | `FakePdfRenderer` |
| PORT-005 | `ContactFinder` *(Next slice)* | SVC-007 | `find_hiring_managers(company, role, location) → list[PublicContact]` | `PublicSearchContactAdapter`, `ApifyProfileAdapter` | `PublicSearchContactAdapter` | `FakeContactFinder` |
| PORT-006 | `EventBus` | SVC-001..SVC-006 | `publish(event: OutboxEvent) → None`, `dispatch_pending() → int` | `LocalHttpOutboxAdapter` (future: `NatsJetStreamAdapter`) | `LocalHttpOutboxAdapter` | `InMemoryEventBus` |
| PORT-007 | `Clock`, `Storage`, `SecretStore` | all | `now_utc()`, `save_blob()/delete_all()`, `get_secret(key)` | `SystemClock`, `LocalFsStorage`, `DotEnvSecretStore` (future: `KeyringSecretStore`) | Local adapters | `FrozenClock`, `TempStorage`, `DictSecretStore` |

## 12.2 AI/LLM abstraction (model-agnostic requirements)
| Aspect | Decision |
|---|---|
| Interface | Task-oriented methods (`tailor_resume`, `draft_cover_letter`, `extract_skills`, `classify_email`, `draft_outreach`) over `PORT-001 LLMProvider`; never "call Gemini/GPT" in domain/application layers. |
| Capability declaration | Each adapter declares `ProviderCapabilities(max_context_tokens, supports_json_schema, cost_per_1k_input_usd, cost_per_1k_output_usd, requests_per_minute)`. |
| Provider/model selection | 100% `.env`-driven (`AI_PROVIDER=gemini|openai|anthropic|ollama`, `AI_MODEL=...`, optional per-task overrides `AI_TASK_CLASSIFY_EMAIL_PROVIDER=ollama`); zero model names in code. |
| Prompt management | Prompts versioned in `/prompts/<task>/v1.md` alongside `input.schema.json` and `output.schema.json`; rendered with `jinja2` `3.1.6`. |
| Output contract | Strict Pydantic `2.14.4` JSON-schema validation; schema mismatch → 1 corrective retry with validation error → typed `LLM_OUTPUT_INVALID` error. |
| **Truthfulness guard (BR-001)** | **Deterministic post-generation verifier** in `SVC-003` (`domain/truthfulness.py`): every generated resume bullet, role, degree, and skill MUST carry a `source_bullet_id` present in `SVC-001`'s `ResumeBullet` set, and numeric metrics in the output are checked against the source bullet's numbers. Any unmapped claim or invented number is rejected before display (zero LLM-as-judge reliance). |
| Fallback chain | Primary configured provider (`AI_PROVIDER`) → optional secondary fallback (`AI_FALLBACK_PROVIDER`, e.g., `ollama`) → clear PRD error banner with Retry (`EC-001`). |
| Cost & usage tracking | Every call logs `provider`, `model`, `prompt_tokens`, `completion_tokens`, `cost_usd` in `DB-003`; enforces `AI_MONTHLY_BUDGET_USD` (`DEC-027`, default `$10.00`) with 80% warning and 100% hard stop (local `ollama` costs `$0.00`). |
| Data minimisation | Before cloud LLM calls, strip phone number, street address, and unrelated email headers; send only structured bullet points + JD text (or subject + ≤400-char snippet for email). Local `ollama` keeps 100% of text on-device. |
| Determinism for tests | `DeterministicFakeLLM` for unit/integration tests; **`/evals` suite** (20 golden Indian JDs + 18-bullet master resume + 25 test emails) runs on prompt/model changes. |
| Swap procedure | Implement `PORT-001` adapter → pass `contracts/ports/tests/test_llm_provider_contract.py` → pass `/evals` thresholds → register adapter key in `.env` config factory. |

## 12.3 Port contract tests
Every port (`PORT-001`–`PORT-007`) ships a reusable pytest contract suite in `contracts/ports/tests/test_<port>_contract.py`; every concrete adapter and every fake test double must pass the exact same suite identically.

## 12.4 Third-party integration records

### INT-001: Cloud LLM Providers (Gemini / OpenAI / Anthropic) & Local Ollama
- **Purpose · Satisfies:** Application pack tailoring, optional email classification, Next-slice outreach drafting · `FR-005`, `FR-006`, `FR-008`, `FR-010`
- **Port & adapter:** `PORT-001` / `GeminiAdapter`, `OpenAIAdapter`, `AnthropicAdapter`, `OllamaLocalAdapter`
- **Access method:** Direct `httpx` `0.29.0` HTTPS REST calls to official provider endpoints (cloud) / `http://127.0.0.1:11434` (Ollama) — zero third-party vendor SDKs required · **Auth:** BYOK API key in `.env` (none for Ollama)
- **Legal / ToS stance and risk:** Standard API terms; user supplies own key (`ASM-T01`); cloud APIs generally do not train on paid API traffic; local Ollama eliminates outbound data transfer entirely.
- **Limits & politeness:** Respects `429 Retry-After`; `90s` timeout; 3x exponential backoff.
- **Failure handling:** Fallback to `AI_FALLBACK_PROVIDER`, else preserves draft & displays Retry (`EC-001`).
- **Cost:** $0 (Ollama) or ~$2–$5/mo BYOK (capped by `DEC-027`) · **Sandbox / fixtures for tests:** `DeterministicFakeLLM` + `/evals` golden set.
- **Replacement plan:** Swap `AI_PROVIDER` in `.env` (zero code changes).

### INT-002: Apify Platform (LinkedIn & Naukri Job Actors)
- **Purpose · Satisfies:** On-demand job discovery from LinkedIn (and Naukri per `ASM-T02`) without risking user's personal LinkedIn account · `FR-002`, `FR-003`, `RISK-001`
- **Port & adapter:** `PORT-002` / `ApifyLinkedInAdapter`, `ApifyNaukriAdapter`
- **Access method:** Official Apify REST API via `apify-client` `2.5.0` (Apache-2.0) · **Auth:** `APIFY_API_TOKEN` in `.env`
- **Legal / ToS stance and risk:** Avoids automated login with user's personal LinkedIn credentials (LinkedIn §8.2 ban risk); strictly manual-triggered low-volume runs (`BR-003`, 20–30 jobs/day). Actor availability risk mitigated by configurable `APIFY_*_ACTOR_ID` in `.env`.
- **Limits & politeness:** Max 30 results/run; `30s` poll timeout per step, `180s` max actor wait; manual-only (`BR-003`).
- **Failure handling:** Actor timeout/quota error marks source `NeedsAttention`, preserves ATS/career-page results, emits `EVT-006` (`EC-001`).
- **Cost:** Free tier `$5/mo` credits (covers ~500–1,000+ jobs/mo); alert at 80% credit use · **Sandbox / fixtures for tests:** Recorded Apify dataset JSON fixtures.
- **Replacement plan:** Swap Actor ID in `.env`, or disable and rely on `INT-003` + `INT-004` + manual JD paste.

### INT-003: Public ATS Job Board APIs (Greenhouse, Lever, Ashby)
- **Purpose · Satisfies:** Reliable structured job listings from watched companies · `FR-002`, `FR-003`, `DEP-001`
- **Port & adapter:** `PORT-002` / `GreenhouseApiAdapter`, `LeverApiAdapter`, `AshbyApiAdapter`
- **Access method:** Official unauthenticated public JSON endpoints (e.g. `https://boards-api.greenhouse.io/v1/boards/{token}/jobs?content=true`) · **Auth:** None (public)
- **Legal / ToS stance and risk:** Minimal risk — endpoints are intentionally public for candidate consumption; zero login bypass.
- **Limits & politeness:** Max 2 concurrent requests, `1 req / 1s` per host, descriptive `User-Agent: Jobgers-Personal/0.1`.
- **Failure handling:** 404/5xx increments `consecutive_failures` → `NeedsAttention` at 5 failures; working sources unaffected.
- **Cost:** Free ($0) · **Sandbox / fixtures for tests:** Recorded Greenhouse/Lever/Ashby JSON snapshots.
- **Replacement plan:** Fallback to `INT-004` (`CareerPageHtmlAdapter`) or manual JD paste (`EC-005`).

### INT-004: Generic Company Career Pages
- **Purpose · Satisfies:** Monitor up to 50 custom company career pages · `FR-002`, `FR-003`, `RISK-001`
- **Port & adapter:** `PORT-002` / `CareerPageHtmlAdapter`
- **Access method:** Polite public HTTP GET (`httpx` `0.29.0`) + Schema.org `JobPosting` JSON-LD / `beautifulsoup4` `4.15.0` parsing · **Auth:** None (never bypasses logins/CAPTCHAs)
- **Legal / ToS stance and risk:** Checks `robots.txt` before fetching; skips disallowed/login-walled pages cleanly (`FR-002` out-of-scope).
- **Limits & politeness:** `1 req / 2s` per domain, `30s` timeout, manual-trigger only (`BR-003`).
- **Failure handling:** Layout change or block marks source `NeedsAttention` (`COM-004`) + manual JD paste fallback (`EC-005`).
- **Cost:** Free ($0) · **Sandbox / fixtures for tests:** Saved HTML/JSON-LD fixture pages.
- **Replacement plan:** Switch company to its ATS board (`INT-003`) or pause source.

### INT-005: Read-Only Email Providers (IMAP TLS Default + Optional Gmail API)
- **Purpose · Satisfies:** Automatic application status tracking & ambiguous email flagging · `FR-008`, `NFR-007`, `DEP-002`
- **Port & adapter:** `PORT-003` / `ImapReadOnlyAdapter` (default), `GmailOAuthAdapter` (optional)
- **Access method:** Python stdlib `imaplib.IMAP4_SSL` (`SELECT ... readonly=True`) or direct `httpx` `0.29.0` REST calls to Gmail API (`gmail.readonly` scope; zero vendor SDKs required) · **Auth:** App Password (IMAP) or OAuth PKCE token in `.env`
- **Legal / ToS stance and risk:** Strictly read-only (`readonly=True` / `gmail.readonly`), zero send/delete/modify capability (`NFR-007`). Local-only IMAP/OAuth processing avoids remote-server CASA audit triggers.
- **Limits & politeness:** Manual-trigger scan (`POST /v1/email/check`), 30-day lookback window, fetches headers + ≤400-char snippets only.
- **Failure handling:** Auth error leaves tracker untouched, marks connection `Expired`, emits `EVT-006` Reconnect banner (`FR-008.AC3`).
- **Cost:** Free ($0) · **Sandbox / fixtures for tests:** `FakeReadOnlyInbox` with multi-role `.eml` fixtures (`EC-003`).
- **Replacement plan:** Switch `EMAIL_ADAPTER=imap|gmail_oauth` in `.env`.

### INT-006: Public Hiring Manager Contact Lookup *(Next Slice)*
- **Purpose · Satisfies:** Surface up to 5 public hiring manager contacts per applied role · `FR-010`, `BR-007`
- **Port & adapter:** `PORT-005` / `PublicSearchContactAdapter`
- **Access method:** Public company team pages / search APIs (zero automated messaging) · **Auth:** Optional API key in `.env`
- **Legal / ToS stance and risk:** Stores only public name, role title, and public profile URL for personal manual outreach; never bulk-harvests or auto-messages (`BR-007`, `NFR-007`).
- **Limits & politeness:** On-demand per tracked application only; max 5 results.
- **Failure handling:** Lookup failure or empty result still generates an editable role-tailored template (`FR-010.AC2`).
- **Cost:** $0–$5/mo optional · **Sandbox / fixtures for tests:** `FakeContactFinder`.
- **Replacement plan:** Swap `PORT-005` adapter or enter contact manually.

---

# 13. Security and privacy

| ID | Control | Mechanism | Satisfies | Verified by |
|---|---|---|---|---|
| SEC-001 | Authn/authz (documented N/A + local hardening) | Single-user local workspace (`ASM-002`); all services bind `127.0.0.1` only (never `0.0.0.0`), strict CORS (`http://127.0.0.1:3000`), and per-launch random `X-Jobgers-Session` header preventing local CSRF/DNS rebinding. | NFR-003, ASM-002 | Integration & security test suite |
| SEC-002 | Secrets & credential storage | All API keys & IMAP/OAuth credentials live in gitignored `.env` (`chmod 0600`) read via `PORT-007 SecretStore`; never stored in SQLite, never committed, never returned to frontend. | NFR-003, DEC-016 | Pre-commit secret scan + unit test |
| SEC-003 | Encryption at rest / in transit | All external calls (Apify, ATS, Cloud LLM, IMAP TLS 993) enforce TLS 1.2+; local data protected by OS user-account disk permissions (BitLocker/FileVault). | NFR-003 | Integration & config test |
| SEC-004 | Read-only email scope enforcement | `ImapReadOnlyAdapter` opens folders exclusively with `readonly=True` and exposes zero write/delete/send methods; `GmailOAuthAdapter` requests only `gmail.readonly`. | NFR-007, FR-008 | `PORT-003` contract test |
| SEC-005 | Personal data deletion & export | `API-003` cascades `EVT-007` across all 7 services (`DELETE` + `VACUUM` + blob unlink) verified in `<5s`; `API-010` exports full tracker; `make backup` exports full workspace. | FR-009, FR-007, NFR-003, NFR-007 | E2E deletion & verification test |
| SEC-006 | Outbound data policy (what may leave the machine) | Only explicit user-triggered calls leave localhost: job-source URLs, minimized resume/JD text (when cloud LLM selected; zero outbound if `AI_PROVIDER=ollama`), and read-only email fetches. Zero telemetry or analytics. | NFR-003, NFR-007 | Network-mock unit test |
| SEC-007 | Input validation, file-upload limits (10 MB), safe parsing | Strict Pydantic schemas; 10 MB upload cap + magic-byte validation (`EC-004`); strict LaTeX special-character escaping (`\`, `%`, `$`, `&`, `#`, `_`, `{`, `}`, `~`, `^`) preventing TeX command injection in Tectonic. | EC-004, FR-001, FR-006 | Unit & fuzz tests in `SVC-001` & `SVC-003` |
| SEC-008 | Supply-chain (pinned deps, scans) | Committed `uv.lock` & `pnpm-lock.yaml`, SPDX licence allow-list, `pip-audit` + `pnpm audit` blocking zero high/critical CVEs in `make check`. | DEC-024 | `make check` security gate |

---

# 14. Non-functional design

| PRD ID | Expectation | Design response | Budget / numbers | Verified by |
|---|---|---|---|---|
| NFR-001 | Accuracy & Speed | Deterministic `BR-001` bullet-ID verifier; normalized 60-day dedup (`BR-002`); async parallel source fetch (`SVC-002`); Tectonic <1s PDF compile; indexed SQLite queries. | 0% invented claims; ≥95% dedup; fetch ≤10 min; pack ≤2 min; UI nav ≤3s (p95) | `/evals`, `tests/perf`, unit tests |
| NFR-002 | Availability & offline | 100% local SQLite + blobs + local static React SPA; offline detection banner disables only external actions while keeping feed & tracker readable/editable. | ≥99% local availability; 100% offline read/edit of saved records | E2E offline-mode test |
| NFR-003 | Privacy & data | Per-service local SQLite isolation, `127.0.0.1` binding, PII-scrubbed logs, read-only email, cascading `EVT-007` wipe. | 100% single-user isolation; full deletion <5s | Security & E2E tests |
| NFR-004 | Accessibility | React 19 + Tailwind + accessible Radix UI primitives (keyboard focus traps on drawers, ARIA labels, ≥4.5:1 contrast). | WCAG 2.1 Level AA pass on core flows | Playwright + `@axe-core/playwright` |
| NFR-005 | Languages / regions / currencies | English UI copy; India city normalization + `Remote (India)` filter; integer INR (`₹`) formatting (`en-IN` locale). | 1 language (EN), 1 region (India), 1 currency (INR) | Unit & E2E tests |
| NFR-006 | Expected scale | Single-bundle SQLite WAL + FTS5 sized cleanly for 1 user/copy (up to 50 independent copies). | 30 jobs/day (~900/mo), 500 tracked apps, <500 MB RAM steady state | `tests/perf` seed benchmark |
| NFR-007 | Compliance / legal | Read-only email adapters, zero auto-apply/auto-send (`BR-007`), Apify/public ATS ToS compliance, DPDP-aligned export & `<5s` deletion. | 0 automated submissions; 100% user-authorized read-only email | Port contract & security tests |
| NFR-008 | Supported devices | Desktop-first responsive layout optimized for ≥1280×720 across modern desktop browsers (Win 11, macOS 13+, Ubuntu 22.04+). | Min viewport 1280×720 verified | Playwright viewport E2E |

---

# 15. Infrastructure and environments

| Environment | Purpose | Data | Deployed/installed from | Differences from production |
|---|---|---|---|---|
| `local` | Day-to-day dev & testing | Seeded synthetic fixtures (`tools/seed_dev.py`) | Local `uv` + Vite dev server (`make dev-local`) or Docker Compose | Uses fake ports by default (`AI_PROVIDER=fake`, `EMAIL_ADAPTER=fake`) unless `.env` overrides |
| `check` (local CI gate) | Automated quality gates (`make check`) | Ephemeral temp SQLite DBs | Local `pytest`, `vitest`, `playwright`, `import-linter`, `pip-audit` | All external integrations mocked/faked; zero network calls |
| `staging / pre-release` | Pre-update validation | Anonymised copy of backup `.zip` | `infra/docker-compose.yml` (`JOBGERS_DATA_DIR=./data-staging`) | Identical Docker images to user copy, isolated data folder |
| `production / user machine` | Daily personal job search (`PER-001`) | Real personal SQLite DBs & blobs in `${JOBGERS_DATA_DIR}` | Tagged release via `make up` / `make update` | Real `.env` credentials (Apify, IMAP/Gmail, Cloud LLM or local Ollama) |

**Config & feature flags:** `.env` (loaded via `pydantic-settings` `2.16.3`); feature flags `FEATURE_OUTREACH_ENABLED=false` (`SVC-007`), `FEATURE_INSIGHTS_ENABLED=false` (`FR-011`). · **Infra components:** `INF-001` Local Docker Engine + Compose v2 (`infra/docker-compose.yml`), `INF-002` Local data volume (`./data`), `INF-003` Optional local Ollama runtime (`127.0.0.1:11434`).

---

# 16. Observability and operations

- **Structured logging:** `structlog` `26.1.0` JSON logs to stdout/rotating local files (`data/logs/<service>.jsonl`, max 10 MB × 3 files) with `service`, `level`, `correlation_id`, `event`, and automated PII/secret redaction (`SEC-002`).
- **Metrics:** Each service exposes `/metrics` (Prometheus text format via `prometheus-client` `0.21.1`) tracking request latency, error rates, outbox queue depth, LLM token/USD spend, and PRD business metrics (`MET-001` daily unique jobs found, `MET-002` pack prep time, `MET-003` `BR-001` truthfulness pass rate, `MET-004` email auto-match vs. ambiguous rate, `MET-005` outreach contact hit rate).
- **Tracing:** Lightweight `X-Correlation-ID` propagation across UI → sync HTTP → outbox events → logs (no external Jaeger/OTel collector needed locally).
- **In-product health indicators:** Top-bar health indicator polling `/readyz` across `SVC-001`–`SVC-006`, plus source `NeedsAttention` and email `Expired` banners (`COM-004`).
- **Diagnostics export (PII-free):** One-click **"Export Debug Bundle"** (`tools/debug_bundle.py`) packages scrubbed logs, `/healthz` + `/readyz` snapshots, `bundle-manifest.json`, and anonymized metrics into `debug-bundle-<timestamp>.zip` (explicitly excluding `.env`, SQLite DBs, and blobs).
- **Runbooks (`docs/runbooks/`):** (1) Source stuck in `NeedsAttention` (check URL / swap Apify Actor ID), (2) Email auth failed (regenerate IMAP App Password / reconnect), (3) Failed migration rollback (`make restore`), (4) Tectonic compile error (inspect `.tex` log, use plain-text fallback).

---

# 17. Test architecture and completion contracts

## 17.1 Strategy by layer
| Layer | Scope | Tools | Where (path) | Runs | Gate |
|---|---|---|---|---|---|
| Unit | Domain rules (`BR-001`–`BR-007`), state machines (`SM-001`–`SM-006`), LaTeX escaping, dedup | `pytest` `9.2.0`, `vitest` `5.1.2` | `services/*/tests/unit`, `apps/web-ui/src/**/*.test.ts` | Every commit / `make check` | **≥ 85%** coverage on `domain/` & `application/`, 100% pass |
| Integration | Service + real SQLite WAL DB + Alembic migrations | `pytest` + `pytest-asyncio` | `services/*/tests/integration` | Every `make check` | 100% pass (empty & previous-version migration) |
| Contract (API/EVT) | OpenAPI 3.1 schemas & event JSON Schemas | `pytest` + `schemathesis` `3.39.8` | `services/*/tests/contract` | Every `make check` | 100% schema & `v1.(N-1)` compatibility pass |
| Port contract | Every real adapter & fake vs. shared port suite | `pytest` | `contracts/ports/tests` | Every `make check` | 100% pass across fakes & fixture adapters |
| AI eval | Resume truthfulness (`BR-001`), JSON schema validity, email classification accuracy | `pytest` + `/evals/run_evals.py` | `evals/` | On prompt/model change & pre-release | **100%** `BR-001` truthfulness, **≥95%** schema valid, **≥90%** email accuracy (**0%** false auto-update on ambiguous) |
| End-to-end | Full PRD journeys (`JRN-001`–`JRN-005`) + WCAG 2.1 AA | `playwright` `1.65.2` + `@axe-core/playwright` | `tests/e2e` | Pre-release / `make e2e` | 100% pass, 0 critical WCAG violations |
| Non-functional | Feed dedup ≥95%, UI nav ≤3s, full delete <5s, 500-app tracker load | `pytest` + `playwright` | `tests/perf` | Pre-release | All `NFR-001`–`NFR-008` budgets met |
| Security | `SEC-001`–`SEC-008`, PII log scan, `pip-audit`, `pnpm audit` | `pip-audit` `2.9.0`, `pnpm audit`, `pytest` | `tests/security` + `make check` | Every `make check` | 0 high/critical findings, 0 PII leaks |

## 17.2 Test conventions
- **Naming:** `test_<PRD_ID>_<behaviour>` (e.g., `test_FR005_AC1_tailor_pack_maps_all_claims_to_master_bullets`, `test_BR002_dedup_60_day_window`).
- **Builders & fixtures:** Factory builders per entity; recorded HTTP/Apify/ATS/EML fixtures for external integrations (zero live internet calls in `make check`).
- **Time & randomness:** Inject `PORT-007 FrozenClock` and deterministic seeded UUIDs in unit tests (essential for testing 14-day archive `BR-005` and 60-day dedup `BR-002`).
- **Flaky-test policy:** Zero flaky tests allowed in `make check`; any flaky E2E test is quarantined with an issue ID for **≤ 3 days** and fixed before release.

## 17.3 Service Completion Contract (instantiated per service)
A service is **COMPLETE** only when every box is true and evidence is attached:

### Completion contract: SVC-001 (`profile-service`)
- [ ] All use cases (`UC-001`–`UC-003`) implemented; `FR-001.AC1`, `FR-001.AC2`, `FR-009.AC2` mapped to passing automated tests
- [ ] Business rule `BR-001` (master bullet ID integrity) has unit tests including the PRD worked example
- [ ] Public contracts (`API-001`–`API-003`, `EVT-007`) match `/contracts` exactly; contract tests green
- [ ] Runs and passes tests with all dependencies replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8001` with own `DB-001`, own `PROFILE_*` config; zero cross-service imports
- [ ] Works with previous minor version of every contract it consumes (`v1.(N-1)`)
- [ ] Integration tests pass against real SQLite WAL `DB-001` with Alembic migrations from empty and from previous version
- [ ] Failure scenarios (`EC-004` corrupt/empty/>10 MB file, partial clear retry) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics`, error codes documented
- [ ] No PII/secrets in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; no hard-coded values
- [ ] Performance budget met: profile save <500 ms, `API-003` full clear <5s (`NFR-003`)
- [ ] `services/profile/SPEC.md` and `contracts/fakes/profile_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, local `make check` commit hash

### Completion contract: SVC-002 (`discovery-service`)
- [ ] All use cases (`UC-004`–`UC-006`) implemented; `FR-002.AC1`–`AC2`, `FR-003.AC1`–`AC3`, `FR-004.AC1`–`AC3` mapped to passing automated tests
- [ ] Business rules `BR-002`, `BR-003`, `BR-005` each have unit tests including the PRD worked examples (60-day dedup, manual-only, 14-day archive)
- [ ] Public contracts (`API-004`–`API-006`, `EVT-001`, `EVT-002`, `EVT-006`, `PORT-002`) match `/contracts` exactly; contract & port tests green
- [ ] Runs and passes tests with `SVC-001` and `PORT-002` replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8002` with own `DB-002`, own `DISCOVERY_*` config; zero cross-service imports
- [ ] Works with previous minor version of `API-001` and `EVT-007`
- [ ] Integration tests pass against real SQLite WAL + FTS5 `DB-002` with Alembic migrations from empty and previous version
- [ ] Failure scenarios (`EC-001` mid-fetch drop, `EC-002` cross-source duplicate, `EC-004` broken link, 5-failure circuit breaker) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics` (`MET-001`), error codes documented
- [ ] No PII/secrets in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; no hard-coded values
- [ ] Performance budget met: fetch ≤10 min, feed query ≤3s (`NFR-001`), ≥95% dedup
- [ ] `services/discovery/SPEC.md` and `contracts/fakes/discovery_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, local `make check` commit hash

### Completion contract: SVC-003 (`pack-service`)
- [ ] All use cases (`UC-007`–`UC-008`) implemented; `FR-005.AC1`–`AC2`, `FR-006.AC1`–`AC3` mapped to passing automated tests
- [ ] Business rule `BR-001` (deterministic truthfulness verifier + LaTeX escaping) has unit tests including the PRD 18-bullet worked example
- [ ] Public contracts (`API-007`–`API-008`, `PORT-001`, `PORT-004`) match `/contracts` exactly; contract, port & `/evals` tests green (100% truthfulness)
- [ ] Runs and passes tests with `SVC-001`, `SVC-002`, `PORT-001`, `PORT-004` replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8003` with own `DB-003`, own `PACK_*`/`AI_*` config; zero cross-service imports
- [ ] Works with previous minor version of `API-001`, `API-006`, `EVT-002`, `EVT-007`
- [ ] Integration tests pass against real SQLite WAL `DB-003` + real Tectonic `0.17.0` PDF compile with Alembic migrations
- [ ] Failure scenarios (`EC-001` LLM timeout, `EC-005` missing JD manual paste, `FR-006.AC3` PDF error → `.tex` fallback, budget cap) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics` (`MET-002`, `MET-003`, token cost), error codes documented
- [ ] No PII/secrets/resume text in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; zero model names hard-coded
- [ ] Performance budget met: pack generation ≤2 min (`NFR-001`), Tectonic compile <3s
- [ ] `services/pack/SPEC.md` and `contracts/fakes/pack_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, `/evals` report, local `make check` commit hash

### Completion contract: SVC-004 (`tracker-service`)
- [ ] All use cases (`UC-009`–`UC-011`) implemented; `FR-007.AC1`–`AC3`, `FR-011.AC1`–`AC2` mapped to passing automated tests
- [ ] Business rule `BR-004` (explicit applied confirmation + multi-role same-company independence) has unit tests including the Swiggy worked example
- [ ] Public contracts (`API-009`–`API-010`, `EVT-005`) match `/contracts` exactly; contract tests green
- [ ] Runs and passes tests with `SVC-002`, `SVC-003`, `SVC-005` replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8004` with own `DB-004`, own `TRACKER_*` config; zero cross-service imports
- [ ] Works with previous minor version of `API-006`, `API-008`, `EVT-003`, `EVT-007`
- [ ] Integration tests pass against real SQLite WAL + FTS5 `DB-004` + `.xlsx`/`.csv` export with Alembic migrations
- [ ] Failure scenarios (out-of-order email timestamp ignored, invalid transition, save error retry, `<5` apps empty insights) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics` (`MET-004`), error codes documented
- [ ] No PII/secrets in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; no hard-coded values
- [ ] Performance budget met: 500-row tracker search & nav ≤3s (`NFR-001`, `NFR-006`)
- [ ] `services/tracker/SPEC.md` and `contracts/fakes/tracker_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, local `make check` commit hash

### Completion contract: SVC-005 (`email-sync-service`)
- [ ] All use cases (`UC-012`–`UC-014`) implemented; `FR-008.AC1`–`AC3` mapped to passing automated tests
- [ ] Business rule `BR-006` (high-confidence auto-update vs. multi-role ambiguity flag) has unit tests including the Zepto worked example
- [ ] Public contracts (`API-011`–`API-012`, `EVT-003`, `EVT-004`, `EVT-006`, `PORT-003`) match `/contracts` exactly; contract, port & `/evals` email tests green (0% false auto-update)
- [ ] Runs and passes tests with `SVC-004` and `PORT-003` replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8005` with own `DB-005`, own `EMAIL_*` config; zero cross-service imports
- [ ] Works with previous minor version of `API-009` and `EVT-007`
- [ ] Integration tests pass against real SQLite WAL `DB-005` with Alembic migrations from empty and previous version
- [ ] Failure scenarios (`EC-003` multi-role ambiguity, `FR-008.AC3` expired auth leaves tracker untouched, duplicate `Message-ID`) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics` (`MET-004`), error codes documented
- [ ] No PII/secrets/email bodies in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; read-only scope verified (`SEC-004`)
- [ ] Performance budget met: 30-day inbox scan <30s for 200 recent messages
- [ ] `services/email-sync/SPEC.md` and `contracts/fakes/email_sync_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, `/evals` report, local `make check` commit hash

### Completion contract: SVC-006 (`notification-service`)
- [ ] All use cases (`UC-015`–`UC-016`) implemented; `FR-009.AC1` mapped to passing automated tests (zero external emails/SMS)
- [ ] Communication frequency limits (`COM-001`–`COM-005`) each have unit tests
- [ ] Public contracts (`API-013`) match `/contracts` exactly; contract tests green
- [ ] Runs and passes tests with all event producers replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8006` with own `DB-006`, own `NOTIFICATION_*` config; zero cross-service imports
- [ ] Works with previous minor version of `EVT-001`, `EVT-003`–`EVT-007`
- [ ] Integration tests pass against real SQLite WAL `DB-006` with Alembic migrations from empty and previous version
- [ ] Failure scenarios (duplicate `Event-ID` idempotency, empty state, dismiss error) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics`, error codes documented
- [ ] No PII/secrets in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; no hard-coded values
- [ ] Performance budget met: list/dismiss <200 ms (`NFR-001`)
- [ ] `services/notification/SPEC.md` and `contracts/fakes/notification_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, local `make check` commit hash

### Completion contract: SVC-007 (`outreach-service` — Next Slice)
- [ ] All use cases (`UC-017`–`UC-018`) implemented; `FR-010.AC1`, `FR-010.AC2` mapped to passing automated tests
- [ ] Business rules `BR-001` (truthful background points) and `BR-007` (strictly manual copy/send, zero auto-send) have unit tests including the PhonePe worked example
- [ ] Public contracts (`API-014`, `PORT-005`) match `/contracts` exactly; contract & port tests green
- [ ] Runs and passes tests with `SVC-001`, `SVC-004`, `PORT-001`, `PORT-005` replaced by test doubles (isolation proof)
- [ ] Starts, stops, and reports `/healthz` & `/readyz` on `127.0.0.1:8007` with own `DB-007`, own `OUTREACH_*` config; zero cross-service imports
- [ ] Works with previous minor version of `API-001`, `API-009`, `EVT-007`
- [ ] Integration tests pass against real SQLite WAL `DB-007` with Alembic migrations from empty and previous version
- [ ] Failure scenarios (zero contacts found returns template `FR-010.AC2`, contact provider timeout, feature flag disabled) covered
- [ ] `import-linter`, `ruff`, `pyright` strict pass; unit coverage ≥ 85%
- [ ] Observability in place: `structlog` with `X-Correlation-ID`, `/metrics` (`MET-005`), error codes documented
- [ ] No PII/secrets in logs (automated scan)
- [ ] Config documented in `.env.example` with defaults; no hard-coded values
- [ ] Performance budget met: contact lookup + draft <30s
- [ ] `services/outreach/SPEC.md` and `contracts/fakes/outreach_fake.py` updated
- [ ] **Evidence recorded:** test report path, coverage report, local `make check` commit hash

## 17.4 Cross-service completion gates
1. Individual service completion contracts (§17.3) green → 2. Multi-service integration tests across `FLW-001`–`FLW-005` → 3. Full Playwright E2E + axe-core WCAG 2.1 AA tests across `JRN-001`–`JRN-005` → 4. `/evals` AI quality gate → 5. `tests/perf` & `tests/security` → 6. Release tag & `make update` rollback drill (§18.2).

---

# 18. CI/CD, release and deployment

## 18.1 Pipeline (Local-First Gate via `make check` & `pre-commit`, `DEC-021`)
`ruff format/check + pyright + eslint + tsc → unit tests (≥85%) → import-linter + dependency-cruiser → integration tests → contract + port contract tests → pip-audit + pnpm audit + licence check → docker compose build → AI evals (on prompt/model change) → playwright e2e → git tag release`

*(Hosted CI/CD such as GitHub Actions is intentionally deferred for local-only MVP per `DEC-021`; every stage above executes deterministically via `make check` and `make release-check`.)*

## 18.2 Release and update strategy
- **Method:** Local Git-tagged release bundle (`git pull && make update`, `DEC-021`). `infra/bundle-manifest.json` pins every service version.
- **Data-migration policy:** Backward-compatible Alembic migrations (`expand → migrate → contract`); `make update` automatically snapshots `./data` to `data/backups/jobgers-backup-<timestamp>.zip` BEFORE running migrations; failed migration automatically restores the backup zip and aborts startup.
- **Rollback:** Trigger: failed `/readyz`, migration error, or user regression. Steps: `make down && git checkout <prev-tag> && make restore FILE=<pre-update-zip> && make up`. Time: <2 minutes; 100% of user DBs and blobs preserved.
- **Versioning & changelog:** SemVer (`MAJOR.MINOR.PATCH`) at bundle level + per-service `CHANGELOG.md`.

---

# 19. Developer and agent workflow

| Topic | Decision |
|---|---|
| One-command setup (`make setup`, etc.) | `make setup` (installs `uv` & `pnpm` locked deps, copies `.env.example` → `.env`, installs `pre-commit` hooks, builds Docker images). |
| Standard commands (`test`, `lint`, `run`, `build`, `new-service`) | `make up`, `make down`, `make dev-local`, `make check`, `make test`, `make lint`, `make e2e`, `make evals`, `make backup`, `make restore`, `make update`, `make new-service NAME=<svc> PORT=<p>`. |
| Branch / PR rules and review checklist | Feature branches `feat/<svc>-<slug>` or `fix/<svc>-<slug>`; `make check` must pass 100% before merging to `main`; contract changes require ADR + version bump (§0.3). |
| How an agent picks up a task (from phase file) and what it must read first | Agent reads `AGENTS.md` → this Tech PRD (§2, §4, §7) → target `services/<name>/SPEC.md` → `/contracts` schemas → implements task → satisfies §17.3 Completion Contract. |
| Definition of Done (task) | Completion Contract in §17.3 satisfied + `make check` green + `SPEC.md` / contract docs updated + evidence recorded. |
| How an agent requests a decision change | Open `Q-T…` in §21 (or `Q-…` if product-level), stop that task immediately, do not improvise or introduce unlisted libraries. |
| Context files provided to agents (`AGENTS.md`, per-service `SPEC.md`) | Root `AGENTS.md` (operating rules + reading order pointing to `documents/PRD-Tech/jobgers-Tech-PRD.md`) + `services/<name>/SPEC.md` (small single-service context for `SVC-001`–`SVC-007`). |

---

# 20. Traceability matrix (no gaps for `must`/`should`)

| PRD ID | Priority | DEC/ADR | SVC | DB/Entity | API/EVT/PORT/INT | SM | SEC | Verified by (test layer + ID pattern) |
|---|---|---|---|---|---|---|---|---|
| FR-001 | must | DEC-003, DEC-005, DEC-006 / ADR-003, ADR-004 | SVC-001 | DB-001 (`MasterProfile`, `ResumeBullet`) | API-001, API-002, PORT-007 | – | SEC-002, SEC-007 | Unit/Int/E2E (`test_FR001_*`) |
| FR-002 | must | DEC-013 / ADR-007 | SVC-002 | DB-002 (`JobSource`) | API-004, EVT-006, PORT-002, INT-002..004 | SM-001 | SEC-007 | Unit/Int/Port (`test_FR002_*`) |
| FR-003 | must | DEC-007, DEC-013, DEC-017 / ADR-004, ADR-007 | SVC-002 | DB-002 (`JobListing`) | API-005, API-006, EVT-001, PORT-002, INT-002..004 | SM-002 | SEC-006 | Unit/Int/E2E (`test_FR003_*`) |
| FR-004 | must | DEC-007, DEC-017 / ADR-004 | SVC-002 | DB-002 (`JobListing`) | API-006, EVT-002 | SM-002 | SEC-001 | Unit/Int/E2E (`test_FR004_*`) |
| FR-005 | must | DEC-012, DEC-027 / ADR-006 | SVC-003 | DB-003 (`ApplicationPack`) | API-007, PORT-001, INT-001 | SM-003 | SEC-002, SEC-006 | Unit/Eval/E2E (`test_FR005_*`) |
| FR-006 | must | DEC-012, DEC-022 / ADR-006, ADR-008 | SVC-003 | DB-003 (`ApplicationPack`) | API-007, API-008, PORT-004 | SM-003 | SEC-007 | Unit/Int/E2E (`test_FR006_*`) |
| FR-007 | must | DEC-005, DEC-022, DEC-023 / ADR-004 | SVC-004 | DB-004 (`TrackedApplication`) | API-009, API-010 | SM-004 | SEC-005 | Unit/Int/E2E (`test_FR007_*`) |
| FR-008 | must | DEC-014, DEC-016 / ADR-007 | SVC-005 | DB-005 (`EmailConnection`, `EmailScanEvent`) | API-011, API-012, EVT-003, EVT-004, EVT-006, PORT-003, INT-005 | SM-005, SM-006 | SEC-002, SEC-004 | Unit/Port/Eval/E2E (`test_FR008_*`) |
| FR-009 | should | DEC-001, DEC-008, DEC-023 / ADR-001, ADR-005 | SVC-001, SVC-006 | DB-006 (`Notification`), all DBs | API-003, API-013, EVT-001..007 | – | SEC-005 | Unit/Int/E2E (`test_FR009_*`) |
| FR-010 | should | DEC-001, DEC-012 / ADR-001, ADR-006 | SVC-007 | DB-007 (`OutreachDraft`) | API-014, PORT-001, PORT-005, INT-006 | – | SEC-006 | Unit/Port/E2E (`test_FR010_*`) |
| FR-011 | could | DEC-005, DEC-026 / ADR-004 | SVC-004 | DB-004 (`TrackedApplication`) | API-010, EVT-005 | SM-004 | SEC-001 | Unit/Int (`test_FR011_*`) |
| BR-001 | must | DEC-012 / ADR-006 | SVC-001, SVC-003, SVC-007 | DB-001 (`ResumeBullet`), DB-003 | API-007, PORT-001 | SM-003 | SEC-006 | Unit/Eval (`test_BR001_*`) |
| BR-002 | must | DEC-007 / ADR-004 | SVC-002 | DB-002 (`JobListing`) | API-005 | SM-002 | – | Unit/Int (`test_BR002_*`) |
| BR-003 | must | DEC-017 / ADR-005 | SVC-002 | DB-002 (`JobSource`) | API-005 | SM-001 | – | Unit/Int (`test_BR003_*`) |
| BR-004 | must | DEC-005 / ADR-004 | SVC-004 | DB-004 (`TrackedApplication`) | API-009 | SM-004 | – | Unit/Int (`test_BR004_*`) |
| BR-005 | must | DEC-017 / ADR-004 | SVC-002 | DB-002 (`JobListing`) | API-006 | SM-002 | – | Unit/Int (`test_BR005_*`) |
| BR-006 | must | DEC-014 / ADR-007 | SVC-005 | DB-005 (`EmailScanEvent`) | API-011, API-012, EVT-003, EVT-004 | SM-005 | SEC-004 | Unit/Eval (`test_BR006_*`) |
| BR-007 | must | DEC-001 / ADR-001 | SVC-007 | DB-007 (`OutreachDraft`) | API-014, PORT-005 | – | SEC-006 | Unit/Contract (`test_BR007_*`) |
| NFR-001 | must | DEC-003, DEC-005, DEC-012, DEC-022 / ADR-003..008 | All | DB-001..006 | All | All | – | Perf/Eval (`test_NFR001_*`) |
| NFR-002 | should | DEC-002, DEC-005, DEC-028 / ADR-002, ADR-004 | All | DB-001..006 | Local SPA + SQLite | – | – | E2E Offline (`test_NFR002_*`) |
| NFR-003 | must | DEC-005, DEC-015, DEC-016, DEC-023 / ADR-002, ADR-004 | All | DB-001..007 | API-003, EVT-007, PORT-007 | – | SEC-001..006 | Security/E2E (`test_NFR003_*`) |
| NFR-004 | should | DEC-004, DEC-020 / ADR-003 | `apps/web-ui` | – | React + Radix UI | – | – | Playwright axe-core (`test_NFR004_*`) |
| NFR-005 | must | DEC-007 / ADR-004 | SVC-001, SVC-002, `web-ui` | DB-001, DB-002 | API-001, API-006 | – | – | Unit/E2E (`test_NFR005_*`) |
| NFR-006 | must | DEC-002, DEC-005, DEC-028 / ADR-002, ADR-004 | All | DB-001..007 | Single-bundle Docker | – | SEC-001 | Perf (`test_NFR006_*`) |
| NFR-007 | must | DEC-013, DEC-014, DEC-023 / ADR-007 | SVC-002, SVC-005, SVC-007 | DB-005, all DBs | API-003, PORT-002, PORT-003 | – | SEC-004..006 | Security/Port (`test_NFR007_*`) |
| NFR-008 | must | DEC-002, DEC-004 / ADR-002, ADR-003 | `apps/web-ui` | – | Browser ≥1280×720 | – | – | Playwright E2E (`test_NFR008_*`) |

**Uncovered PRD items:** None.

---

# 21. Risks and open questions

| ID | Type | Description | Impact | Mitigation / owner |
|---|---|---|---|---|
| RISK-T01 | risk | Apify LinkedIn/Naukri community actors change output schema or get deprecated | LinkedIn/Naukri fetch fails until updated | Make Actor IDs configurable in `.env`, isolate behind `PORT-002` adapters, keep ATS/career pages & manual JD paste working (`Owner: Developer`) |
| RISK-T02 | risk | Unescaped LaTeX characters in user resume text break Tectonic PDF compilation | PDF download fails for certain resumes | Strict Jinja2 LaTeX-escaping filter + fuzz tests + `.tex`/plain-text fallback download (`FR-006.AC3`) (`Owner: Developer`) |
| RISK-T03 | risk | Local `.env` secrets accidentally committed to Git | Exposed API keys or IMAP App Password | `.env` in `.gitignore`, `pre-commit` secret scanner, `PORT-007 SecretStore` ready to swap to OS keychain (`Owner: Developer`) |
| RISK-T04 | risk | Local Ollama model produces invalid JSON schema or slower >2 min generation on weak laptops | Degraded pack quality or timeout | Per-task provider config in `.env` + schema retry + cloud BYOK option (`DEC-012`) (`Owner: Developer`) |
| RISK-T05 | risk | IMAP providers vary in MIME encoding / folder naming (`[Gmail]/All Mail` vs `INBOX`) | Missed status emails | Configurable `IMAP_FOLDER` in `.env` + `PORT-003` contract tests against real `.eml` fixtures + optional `GmailOAuthAdapter` (`Owner: Developer`) |

| ID | Question | Blocks | Owner | Status | Answer |
|---|---|---|---|---|---|
| Q-T01 | Should `jobgers-PRD.md` (`FR-002`, `NFR-003`, `NFR-008`) be updated to explicitly list Naukri, OS targets, and BYOK cloud vs. local AI? | None (non-blocking doc sync; Tech PRD resolves via `DEC-002`, `DEC-012`, `DEC-013`, `ASM-T02`) | human | answered | Non-blocking for Planner; sync upstream Non-Tech PRD at next minor revision. |

---

# 22. Build-order hints for the Planner

- **Foundations:** Monorepo skeleton (`Makefile`, `AGENTS.md`, `tools/new-service`, `shared/jobgers_shared`, `/contracts/openapi`, `/contracts/events`, `/contracts/ports/tests`, `infra/docker-compose.yml`, `infra/bundle-manifest.json`, `.env.example`, `make check` with `ruff`/`pyright`/`import-linter`/`dependency-cruiser`).
- **Dependency edges:**
  - `SVC-001` (`profile`) → no upstream service deps (build first).
  - `SVC-006` (`notification`) → no sync deps; receives events from `SVC-002`, `SVC-004`, `SVC-005` (build early).
  - `SVC-002` (`discovery`) → depends on `SVC-001` (`API-001`) + `PORT-002`.
  - `SVC-003` (`pack`) → depends on `SVC-001` (`API-001`) + `SVC-002` (`API-006`) + `PORT-001` + `PORT-004` (Tectonic).
  - `SVC-004` (`tracker`) → depends on `SVC-002` (`API-006`) + `SVC-003` (`API-008`).
  - `SVC-005` (`email-sync`) → depends on `SVC-004` (`API-009`) + `PORT-003` + optional `PORT-001`.
  - `SVC-007` (`outreach`, Next slice) → depends on `SVC-001` + `SVC-004` + `PORT-001` + `PORT-005`.
- **De-risk first:** (1) `SVC-003` `PORT-001` (`LLMProvider`) + deterministic `BR-001` truthfulness verifier + Tectonic `0.17.0` LaTeX escaping/PDF compile; (2) `SVC-002` `PORT-002` Apify + Greenhouse adapters; (3) `SVC-005` `PORT-003` Read-Only IMAP + multi-role ambiguity classifier (`EC-003`).
- **Vertical slices by journey:**
  - Slice 1 (`JRN-001`): `SVC-001` + `SVC-002` (`API-004`) + `SVC-005` (`API-011`) + Setup UI.
  - Slice 2 (`JRN-002`): `SVC-002` (`API-005`, `API-006`, `BR-002`, `BR-005`) + `SVC-006` + Daily Feed UI.
  - Slice 3 (`JRN-003`): `SVC-003` (`API-007`, `API-008`, `BR-001`, Tectonic) + `SVC-004` (`API-009`) + Pack Editor & Tracker UI.
  - Slice 4 (`JRN-004`): `SVC-005` (`API-011`, `API-012`, `BR-006`) + `SVC-004` (`API-010` export) + `SVC-006` + Ambiguous Review Drawer.
  - Slice 5 (`JRN-005` — Next/Later): `SVC-007` (`FR-010`) + `SVC-004` insights (`FR-011`).
- **Parallelisable work for multiple agents (non-overlapping services):** Once Foundations + `/contracts` + `/contracts/fakes` are merged, agents can build in parallel without file collisions: Agent A (`SVC-001` + `SVC-006`), Agent B (`SVC-002`), Agent C (`SVC-003` + `/evals`), Agent D (`SVC-004`), Agent E (`SVC-005`), Agent F (`apps/web-ui` against `/contracts/fakes`).

---

# 23. Validation checklist (all must pass before `ready-for-next-stage`)

**Completeness**
- [x] Decision register (§2) has every category decided; `undecided = 0`
- [x] Every PRD gap from the PRD review is resolved in §1.2 or sent back as a `Q-`
- [x] Every `must`/`should` FR, NFR, BR is traced in §20 to design items and a test layer

**Architecture**
- [x] §4 shows granularity analysis, boundary rules, independent-scaling triggers, and a justified deployment topology (ADR-002)
- [x] Bundle-safety rules in §4.5 are satisfied (own process, own data, own config, contract-only communication)
- [x] Every service has a spec with boundary rationale, owned data, contracts, failure behaviour, size budget
- [x] No shared datastores; single writer for every piece of data

**Data**
- [x] Datastore type justified; field-level dictionary for every entity; state machines for every status field
- [x] ID/dedup strategy, consistency model, migrations, backup/restore, export and delete defined

**Flow**
- [x] A sequence flow exists for every journey; sync/async rule and failure propagation defined

**Code**
- [x] Repo tree, layering pattern, dependency rules (tool-enforced), conventions, quality gates and shared-code policy defined
- [x] All versions pinned; dependency policy stated

**Integrations**
- [x] Every external capability has a port, ≥1 adapter, a fake, and contract tests
- [x] AI abstraction covers selection by config, prompt versioning, schema validation, truthfulness guard, fallback, cost, swap procedure, evals

**Testing**
- [x] Layered strategy with paths and gates; completion contract defined for every service
- [x] AI-output evals defined with thresholds

**Operations**
- [x] Runtime/packaging/update model, environments, CI/CD, rollback, observability defined
- [x] Agent workflow and change control defined; `AGENTS.md` and per-service `SPEC.md` listed

**Hygiene**
- [x] No unresolved decision hidden in prose; all are `Q-`/`ASM-`
- [x] `handoff.counts` and `decision_register` counts match the document
