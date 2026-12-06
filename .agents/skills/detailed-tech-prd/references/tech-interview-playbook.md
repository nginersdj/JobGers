# Tech PRD Interview Playbook, Tradeoff Research & Impasse Protocol

Use this playbook during `tech-prd-researcher` + `tech-prd-interviewer` rounds to finalize all 30 categories of the Decision Register (`DEC-001`–`DEC-030`) in `documents/PRD-Tech/PRD-Tech-template.md` without overwhelming the user.

## Rules of Engagement
- **Batch size:** 3 to 5 technical decisions per turn.
- **Research first, then ask:** Use `search_web` before each round whenever candidate tools, latest stable/LTS versions, licences, pricing tiers, OS packaging options, or third-party API/ToS rules need verification.
- **Always present options + tradeoffs + recommendation:** Show 2–3 viable options per decision with a short tradeoff summary and a **Recommended** pick tied to the upstream Non-Tech PRD's drivers (`NFR-`, `FR-`, `RISK-`, scale, budget, agent-friendliness).
- **Keep exploratory research out of the final PRD:** Rich option research is for the conversation so the user can make informed choices. The final Tech PRD only stores the decided choice, pinned versions, and concise ADR tables.
- **Bundle low-controversy defaults:** For standard engineering hygiene (`DEC-024`, `DEC-025`, `DEC-026`, `DEC-018`, `DEC-019`), propose a cohesive recommended bundle so the user can approve in one line or tweak only what they care about.
- **Never silently decide product questions:** If a tech tradeoff exposes an unanswered product question, flag it as `Q-xxx` to send back to the Non-Tech PRD.

## When to Trigger Web Search (`search_web`)
Always run web validation for:
1. **Exact stable/LTS versions & licences** for every language, framework, database, ORM, migration tool, bundler, and test framework selected for §6.
2. **Third-party API & ToS stance** (e.g., LinkedIn, Gmail/Outlook OAuth scopes & verification requirements, Greenhouse/Lever public APIs, payment gateways) for `DEC-013`, `DEC-014`, and §12.4 `INT-xxx`.
3. **AI/LLM provider capabilities, structured output, data retention/privacy policy, and pricing** for `DEC-012`, `DEC-027`, and §12.2.
4. **Packaging & auto-update frameworks** for desktop/local apps (e.g., Tauri v2 vs. Electron vs. PyInstaller/uv/Docker) against the OS targets in `NFR-008`.
5. **Architecture boundary enforcement tools** (`dependency-cruiser`, `import-linter`, `ArchUnit`, etc.) for §7.2.

---

## 5-Round Technical Decision Bank (Mapped to `DEC-001`–`DEC-030`)

### Round 1 — Runtime, Deployment Topology & Service Decomposition
*Decisions:* `DEC-001`, `DEC-002`, `DEC-009`, `DEC-028`, `DEC-030`
1. **Runtime, packaging & OS targets (`DEC-002`):** Confirm `runtime_model` (`desktop-installed | local-web-app | server-hosted | hybrid`), exact OS minimum versions, install method, and update mechanism—presenting 2–3 researched packaging options.
2. **Deployment topology (`DEC-028` / `ADR-002`):** Present **Single bundle** vs. **Per-service** vs. **Hybrid** with ops burden, cost, and bundle-safety rules (own process, own data, contract-only transport).
3. **Service decomposition & ownership (`DEC-001`, `DEC-009`):** Propose the candidate microservices (`SVC-001`..`SVC-00N`) derived from the Non-Tech PRD's business capabilities & journeys, showing data ownership and granularity rationale (ask if any service should be merged or split).
4. **Service discovery, startup order & health checks (`DEC-030`):** Propose the topology-appropriate mechanism (e.g., supervisor/manifest + localhost ports & `/healthz` for single-bundle vs. DNS/service mesh for per-service).

### Round 2 — Core Stack, Repo & Code Architecture
*Decisions:* `DEC-003`, `DEC-004`, `DEC-010`, `DEC-011`, `DEC-024`, `DEC-025`, `DEC-026`
1. **Backend language & framework (`DEC-003`):** Present 2–3 researched options (e.g., TypeScript/Fastify, Python/FastAPI, Go/Chi) comparing typing, ecosystem fit for PRD capabilities, pinned versions, and agent-friendliness.
2. **Frontend/UI framework (`DEC-004`):** Present 2–3 researched options (e.g., React+Vite+TypeScript, SvelteKit, Next.js, or `N/A` if CLI/headless) with desktop shell pairing if applicable.
3. **Repo layout, layering & contract style (`DEC-010`, `DEC-011`):** Recommend monorepo + Hexagonal/Clean Architecture + CI dependency-rule linter (`dependency-cruiser` / `import-linter`), and contract-first schema language (`OpenAPI 3.1`, `JSON Schema`, or `Protobuf`) with semver compatibility rules.
4. **Hygiene defaults bundle (`DEC-024`, `DEC-025`, `DEC-026`):** Propose lockfile/licence allow-list policy, strict lint/format/type-check stack, and typed config + env override order for quick confirmation.

### Round 3 — Data Architecture, Isolation & Inter-Service Flows
*Decisions:* `DEC-005`, `DEC-006`, `DEC-007`, `DEC-008`, `DEC-017`, `DEC-023`, `DEC-029`
1. **Primary datastore & per-service isolation (`DEC-005`, `DEC-029`):** Present 2–3 researched datastore engines (e.g., SQLite per service vs. PostgreSQL with private schemas vs. embedded DuckDB/SQLite) enforcing single-writer ownership and zero shared tables.
2. **Secondary stores & file/blob storage (`DEC-006`):** Cache, full-text search, queue, local filesystem vs. object storage (or `N/A — <reason>`).
3. **Data modelling, IDs & migrations (`DEC-007`):** ORM/query builder choice, ID strategy (`UUIDv7` / `ULID`), deduplication/normalisation approach, and migration tool (`expand → migrate → contract`).
4. **Inter-service communication & background jobs (`DEC-008`, `DEC-017`):** Sync (`local HTTP/JSON` or `gRPC`) vs. async events (in-bundle broker/transactional outbox vs. Redis/NATS/RabbitMQ), plus scheduler & concurrency model.
5. **Backup, restore, export & full deletion (`DEC-023`):** Concrete backup/restore format, export format, and verifiable full-delete procedure tied to the PRD's `FR-` / `NFR-003`.

### Round 4 — Integrations, AI/LLM, Security & Cost Controls
*Decisions:* `DEC-012`, `DEC-013`, `DEC-014`, `DEC-015`, `DEC-016`, `DEC-022`, `DEC-027`
*(Mark any unused category as `N/A — <reason>` for 1-line user confirmation.)*
1. **AI/LLM abstraction, providers & cost caps (`DEC-012`, `DEC-027`):** Present cloud vs. local/hybrid LLM options (web-verified pricing, structured-output support, privacy policies), task-oriented `LLMProvider` port, fallback chain, truthfulness verifier, and monthly/daily budget caps.
2. **External source connectors & legal/ToS stance (`DEC-013`):** Present web-verified access options (official APIs, RSS/ATS feeds, public page parsing) with legal/ToS risk tradeoffs and politeness/rate-limit rules.
3. **Email / third-party provider abstraction & auth (`DEC-014`):** Official API + read-only OAuth scopes vs. IMAP/app-password tradeoffs (web-verified OAuth verification requirements).
4. **Authn/Authz, Secrets & Document generation (`DEC-015`, `DEC-016`, `DEC-022`):** Auth model (or documented `N/A` for strictly single-user local app), OS keychain / encrypted secret store, and PDF/document rendering engine (e.g., Playwright/Chromium, WeasyPrint, Typst, ReportLab, or `N/A`).

### Round 5 — Resilience, Observability, Testing & CI/CD
*Decisions:* `DEC-018`, `DEC-019`, `DEC-020`, `DEC-021`
1. **Error handling, retries, timeouts & idempotency (`DEC-018`):** Propose typed error taxonomy, default timeouts, exponential backoff, circuit-breaker thresholds, and idempotency key rules.
2. **Observability & diagnostics (`DEC-019`):** Structured JSON logging with correlation IDs + PII scrubbing, metrics (technical + PRD `MET-xxx`), tracing, and PII-safe debug bundle export.
3. **Test frameworks, coverage gates & AI evals (`DEC-020`):** Unit/integration/contract/port-contract/e2e/perf tools, minimum coverage gate (e.g., ≥ 80% domain/unit), and AI eval golden-dataset rubric & pass thresholds.
4. **CI/CD pipeline & release/rollback mechanism (`DEC-021`):** CI provider (e.g., GitHub Actions), build/package/sign flow, pre-migration auto-backup, and rollback trigger/procedure.

---

## Impasse Detection & Resolution Protocol

### Trigger Conditions (Any 1 triggers impasse)
1. **Explicit user signal:** User says "I don't know", "skip", "decide later", "we're stuck", "finalize as-is", or "stop asking".
2. **Retry cap reached:** The same blocking technical decision remains unanswered after **2 consecutive follow-up rounds**.
3. **External approval needed:** Requires security/legal/budget/infra sign-off unavailable in this session.

### Required Handling on Impasse
- **Reversible default accepted by user:** Lock the recommended option, record `ASM-Txx` in §1.4 / §21 (with impact & revisit trigger), and mark `DEC-xxx` as `decided`.
- **Unresolved blocker:** Leave `DEC-xxx` as `undecided`, log `Q-Txx` (or `Q-xxx` if product-level) in §21 (`Status: open`, `Owner: human`, explicit `Blocks`), AND add its ID to frontmatter `handoff.blocking_questions`.
- **Never hide unknowns in prose** (no `TBD`, `TODO`, `???`, or silent guesses).
- **Document status:** Set frontmatter `status: needs-input` (never `ready-for-next-stage` while `decision_register.undecided > 0`, `blocking_questions` is non-empty, or any §23 item fails).
