---
doc_type: tech_doc
doc_id: TECH
template_version: 2
product_name: "<name>"
version: 0.1
status: draft                 # draft | needs-input | ready-for-next-stage | approved
created: YYYY-MM-DD
updated: YYYY-MM-DD
source_of_truth: true         # all implementation agents must treat this file as authoritative
upstream:
  prd_file: 01-PRD.md
  prd_version: "1.0"          # exact approved PRD version this was derived from
architecture_style: microservices   # FIXED by product owner: logically independent services (own data, own contract, own tests)
deployment_topology: "<single-bundle | per-service | hybrid>"   # separate decision, justified in §4.5 + ADR-002
runtime_model: "<desktop-installed | local-web-app | server-hosted | hybrid>"    # justified in §5
decision_register:
  total: 0
  decided: 0
  undecided: 0                # must be 0 for ready-for-next-stage
handoff:
  next_agent: planner         # reads this file to produce 03-plan/
  blocking_questions: []
  counts:
    adrs: 0
    services: 0
    datastores: 0
    entities: 0
    state_machines: 0
    data_flows: 0
    apis: 0
    events: 0
    ports: 0
    integrations: 0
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
| Typo / clarification | any agent | PR note |
| New library inside an approved layer | planner/architect | ADR + §6 update |
| Contract or schema change | architect agent + human approval | ADR, version bump, migration plan, impact list |
| Boundary / datastore / architecture-style change | human approval | ADR, full impact analysis |
 
---
 
# 1. Inputs and drivers
 
## 1.1 Product summary (≤10 lines, technical framing)
<…>
 
## 1.2 PRD gaps and how this document resolves them
| PRD gap / question | Resolution here | Decision ID | Needs PRD update? |
|---|---|---|---|
| Platform / OS undefined | <…> | DEC-xxx | yes/no |
| AI processing & privacy | <…> | DEC-xxx | … |
| Email provider(s) | <…> | DEC-xxx | … |
 
## 1.3 Architecture drivers
| Driver | Source (PRD ID) | Value | Architectural impact |
|---|---|---|---|
| Users / scale now, 1 yr, 3 yrs | NFR-006 | <numbers> | <…> |
| Latency / throughput | NFR-001 | <…> | <…> |
| Privacy & compliance | NFR-003, NFR-007 | <…> | <…> |
| Availability / offline | NFR-002 | <…> | <…> |
| Budget / running cost ceiling | ASM-xxx | <…/month> | <…> |
| Team size & skills (humans + agents) | ASM-xxx | <…> | <…> |
 
## 1.4 Constraints
| ID | Constraint | Impact |
|---|---|---|
| ASM-T01 | <…> | <…> |
 
---
 
# 2. Decision register (mandatory checklist: every row must be `decided` before approval)
 
> The architect must fill every category. `N/A` needs a reason. This is the guarantee that nothing is left for the coding stage.
 
| ID | Category | Decision (one line) | ADR | Status |
|---|---|---|---|---|
| DEC-001 | Service decomposition: which services exist and why (style fixed = microservices) | | ADR-001 | decided |
| DEC-002 | Runtime & packaging model, OS targets | | | |
| DEC-003 | Backend language + framework + version | | | |
| DEC-004 | Frontend/UI framework + version | | | |
| DEC-005 | Primary datastore type + engine + version | | | |
| DEC-006 | Secondary stores (cache, search, queue, file/blob) | | | |
| DEC-007 | Data modelling approach, ID strategy, migration tool | | | |
| DEC-008 | Inter-service communication (sync/async, protocol, broker) | | | |
| DEC-009 | Service/service boundaries and ownership | | | |
| DEC-010 | Repo structure (mono/poly) and code layering pattern | | | |
| DEC-011 | API style, contract language, versioning | | | |
| DEC-012 | AI/LLM provider abstraction + default provider(s) | | | |
| DEC-013 | Source-connector approach (job sources) + legal/ToS stance | | | |
| DEC-014 | Email provider abstraction + auth approach | | | |
| DEC-015 | Authentication / authorization approach (or N/A + reason) | | | |
| DEC-016 | Secrets & credential storage | | | |
| DEC-017 | Background jobs, scheduling, concurrency model | | | |
| DEC-018 | Error handling, retry, timeout, idempotency conventions | | | |
| DEC-019 | Logging, metrics, tracing stack | | | |
| DEC-020 | Test frameworks, test layout, coverage gates | | | |
| DEC-021 | CI/CD tooling and deployment/update mechanism | | | |
| DEC-022 | Document/PDF/file generation approach | | | |
| DEC-023 | Backup, restore, export, data deletion approach | | | |
| DEC-024 | Dependency, version-pinning and licence policy | | | |
| DEC-025 | Lint/format/type-check rules | | | |
| DEC-026 | Config management and environments | | | |
| DEC-027 | Cost controls (AI usage, third-party quotas) | | | |
| DEC-028 | Deployment topology (single bundle vs per-service) and inter-service transport | | ADR-002 | |
| DEC-029 | Per-service data isolation method (separate store vs separate schema) | | | |
| DEC-030 | Service discovery, startup order, health checks within the chosen topology | | | |
 
---
 
# 3. Architecture decision records (ADRs)
 
## ADR-001: <Decision title>
- **Status:** proposed | accepted | superseded by ADR-xxx
- **Decision IDs:** [DEC-001] · **Satisfies:** [NFR-006, FR-…]
- **Context:** <problem forcing the decision>
- **Options considered:**
  | Option | Pros | Cons | Cost / effort | Agent-friendliness (clear conventions, strong typing, good docs, small context) |
  |---|---|---|---|---|
  | A | | | | |
  | B | | | | |
- **Decision:** <chosen>
- **Why:** <tie to §1.3 drivers>
- **Consequences / trade-offs:** <…>
- **Revisit when:** <measurable trigger>
 
---
 
# 4. Service decomposition and deployment topology
 
> **Fixed by the product owner:** the system is built as **microservices**: logically independent services so that scaling and change stay local. **How they are deployed is a separate decision** (§4.5). Deploying all services together as one bundle is allowed and does not weaken the separation.
 
## 4.1 What "independent" means here (applies even when deployed as one bundle)
| Property | Rule |
|---|---|
| Own data | Each service owns its datastore or private schema; no other service reads or writes it (DEC-029) |
| Own contract | Other services use it only through its published API/events in `/contracts`, never by importing its code |
| Own tests | Passes its Completion Contract (§17.3) with every dependency replaced by a test double |
| Own version | Has its own version number and changelog; contract changes follow compatibility rules (§11) |
| Own config and failure handling | Handles dependency failures itself (timeouts, retries, degraded behaviour) |
| Replaceable | Can be rewritten, scaled, or moved to its own deployment without changing other services (only the contract matters) |
 
## 4.2 Granularity decision (how to avoid too many or too few services)
Analyse before drawing boundaries:
 
| Factor | Value (from §1.3 / PRD) | Effect on boundaries |
|---|---|---|
| Parts of the product that change at different speeds | | split them |
| Workloads that scale differently (e.g. heavy AI generation vs light CRUD vs scheduled scraping) | | split them |
| Parts with different failure impact or different external dependencies | | isolate them |
| Parts always changed together | | keep together |
| Parts with very chatty interaction | | keep together |
| Parallel work by multiple agents/humans | | one owner per service |
 
**Granularity guard:** a service must own a coherent business capability and meaningful data. If a candidate service is only a thin wrapper, or two candidates exchange more than <N> calls per user action, merge them. Record every merge/split in an ADR.
 
## 4.3 Boundary rules
1. Split by business capability (a PRD journey or noun), never by technical layer.
2. One owner per piece of data (single-writer principle); others get it via contract.
3. Every boundary is independently testable with the rest replaced by test doubles.
4. **Agent-workability budget:** a service's spec + contract + code fits in one agent session (target ≤ <N> files / ≤ <N> LOC). Larger → split.
5. Services interact only through network-style contracts (sync API or async events), **even when deployed in the same process or bundle**. No direct function imports across services.
6. Shared code is limited to the allow-list in §7.6 (no business logic, no data access).
7. Every service ships its own fake/in-memory implementation of its contract for others to test against.
 
## 4.4 Independent-scaling and independent-deployment triggers
| Service | Scaling trigger (metric) | Threshold | Action |
|---|---|---|---|
 
## 4.5 Deployment topology decision (DEC-028, ADR-002)
 
| Option | Description | Fits when | Ops burden | Cost | Risk |
|---|---|---|---|---|---|
| **A. Single bundle** | All services built and versioned separately but packaged and started together (one installer / one compose-style bundle), each as its own process or container | one machine/user per copy, simple operations, small team | low | low | scaling is all-or-nothing until split |
| **B. Per-service deployment** | Each service deployed, scaled, released independently | real load, multiple hosts, independent release cadence | high | higher | needs orchestration and monitoring |
| **C. Hybrid** | Core bundle + selected heavy services deployed separately | a few services scale differently | medium | medium | two deployment paths |
 
**Decision:** <A/B/C> → ADR-002 · **Why:** <tie to NFR-006 scale, NFR-008 platform, who operates it>
 
**Rules that make bundling safe (must hold whichever option is chosen):**
- Services still communicate through their transport (<local HTTP / gRPC / message bus>), so moving a service out later changes only an address in config.
- Each service starts, stops, and health-checks independently within the bundle; startup order and readiness are declared (DEC-030).
- Each service has its own process boundary (process or container), data store/schema, logs, and config namespace.
- The bundle manifest lists every service and its pinned version; updating one service does not require rebuilding the others.
- Compatibility rule: a service must work with the previous minor version of every contract it consumes (so partial upgrades are safe).
 
**Topology details to fill:** process/container per service · transport & ports · message broker (if any) and how it is bundled · service registry/config · resource limits per service · local data layout per service · bundle start/stop command · how the bundle is packaged and updated (§5, §18).
 
---
 
# 5. Runtime, packaging and deployment model
 
| Aspect | Decision |
|---|---|
| Runtime model | desktop-installed / local web app / server-hosted / hybrid |
| OS targets and minimum versions | |
| Install method and who performs it | |
| Update mechanism (how every user copy gets new versions) | |
| Where user data lives on disk / in cloud; default paths | |
| Process model (processes, how they start/stop, ports) | |
| Offline behaviour and sync | |
| First-run flow (migrations, seed, config wizard) | |
| Uninstall / data-removal behaviour | |
| Multi-copy isolation (separate data per install) | |
 
---
 
# 6. Technology stack (pin exact versions)
 
| Layer | Choice | Version | Licence | ADR | Why (one line) | Rejected alternatives |
|---|---|---|---|---|---|---|
| Language(s) | | | | | | |
| Backend framework | | | | | | |
| Frontend/UI | | | | | | |
| Datastore(s) | | | | | | |
| ORM / query layer | | | | | | |
| Migration tool | | | | | | |
| Messaging / queue (if any) | | | | | | |
| Scheduler / job runner | | | | | | |
| HTTP / scraping / browser-automation library | | | | | | |
| PDF / document generation | | | | | | |
| Validation / schema library | | | | | | |
| Test frameworks | | | | | | |
| Lint / format / type tools | | | | | | |
| Package manager + lockfile policy | | | | | | |
| Build / bundler / packager | | | | | | |
| CI/CD | | | | | | |
| Observability | | | | | | |
 
**Dependency policy:** only listed libraries; adding one needs an ADR; lockfiles committed; licence allow-list: <…>; automated vulnerability scan in CI.
 
---
 
# 7. Code architecture
 
## 7.1 Pattern
<e.g. hexagonal / clean architecture: domain core with no framework dependencies; ports (interfaces) in the core; adapters at the edges.> (ADR-00x)
 
```
[ UI / API layer ] → [ Application layer (use cases) ] → [ Domain (entities, rules BR-xxx) ]
                                  │                                   ▲
                                  └──► Ports (interfaces) ◄── Adapters (DB, AI, email, web sources)
```
 
## 7.2 Dependency rules (enforced by tooling in CI)
- Domain imports nothing from application/infrastructure.
- Application imports domain + ports only.
- Adapters implement ports; nothing imports adapters except the composition root.
- Services communicate only via their public contract package.
- <tool used to enforce, e.g. import-linter / dependency-cruiser / ArchUnit>
 
## 7.3 Repository layout (authoritative tree)
```
/
├─ docs/                       # 00..03 documents (this file lives here)
├─ contracts/                  # API/event/port schemas (contract-first, source for codegen)
├─ services/
│   └─ <service-name>/
│       ├─ SPEC.md             # copy/link of §8 spec for this service (agent context file)
│       ├─ domain/
│       ├─ application/
│       ├─ ports/
│       ├─ adapters/
│       ├─ api/ (or ui/)
│       ├─ migrations/
│       └─ tests/ {unit, integration, contract, fixtures}
├─ shared/                     # ONLY what §7.6 allows
├─ apps/ (composition roots, UI shell)
├─ infra/                      # IaC, packaging, CI definitions
├─ tools/                      # scripts, generators
└─ AGENTS.md                   # short operating rules pointing to this doc
```
 
## 7.4 Conventions
| Topic | Rule |
|---|---|
| Naming (files, classes, functions, DB objects, endpoints, events) | |
| Error model (typed errors, codes, mapping to API/UI messages from PRD) | |
| Result/exception policy | |
| Configuration (single typed config object, env override order, no hard-coded values) | |
| Logging (format, levels, correlation ID, never log PII/secrets) | |
| Time/locale (UTC storage, IST display, ISO formats, INR money type) | |
| Money, dates, IDs (types, precision) | |
| Async/concurrency rules | |
| Immutability / state management | |
| Dependency injection approach | |
| Feature flags | |
| Comments / docstrings / API docs standard | |
| Commit and PR conventions | |
 
## 7.5 Quality gates (blocking in CI)
Formatter, linter, type-check strict mode, architecture-rule check, unit coverage ≥ <N>%, no high/critical vulnerabilities, licence check.
 
## 7.6 Shared code policy
Allowed in `shared/`: <types, error base classes, logging, config loader>. Forbidden: business logic, entities, datastore access.
 
## 7.7 Service template
Every service is generated from the same skeleton (`tools/new-service`) so every agent finds the same structure.
 
---
 
# 8. Services catalog
 
> One spec per service. Each spec is also saved as `services/<name>/SPEC.md` so an agent can work with a single small context.
 
## 8.1 Catalog
| ID | Name | Responsibility (1 line) | Owns data | Exposes | Consumes | Satisfies | Deployment unit (bundle / own) | Size budget |
|---|---|---|---|---|---|---|---|---|
| SVC-001 | | | DB-001 | API-001 | EVT-002 | FR-001, FR-002 | bundle / own | |
 
## 8.2 SVC-001 spec (repeat per service)
- **Responsibility & non-responsibilities:** <what it must NOT do>
- **Why this boundary:** <§4.3 rules applied>
- **Satisfies:** [FR-…, BR-…, NFR-…]
- **Domain concepts owned:** <entities, rules>
- **Use cases:** UC-001 … (each maps to FR acceptance criteria)
- **Public contract:** API-…, EVT-… (published), PORT-… (required)
- **Dependencies (allowed):** SVC-00x via API-…; INT-… via PORT-…
- **Data owned:** DB-… (§9)
- **Failure behaviour:** per dependency: timeout, retry, fallback, user-visible message (PRD ref)
- **Scaling profile and independent-deployment trigger:** <§4.4>
- **Config keys:** <name, type, default>
- **Test double provided for others:** <fake/in-memory implementation shipped with the service>
- **Completion contract:** §17.3 (instance below)
 
## 8.3 Interaction matrix
| Caller ↓ / Callee → | SVC-001 | SVC-002 | SVC-003 |
|---|---|---|---|
| SVC-001 | – | sync API-010 | async EVT-002 |
 
---
 
# 9. Data design
 
## 9.1 Datastore choice
| ID | Store | Type & engine (version) | Owned by | Why this type for this data | Alternatives rejected | ADR |
|---|---|---|---|---|---|---|
| DB-001 | | relational / document / KV / file | SVC-001 | | | |
 
## 9.2 Data dictionary (field level, authoritative)
### Entity: `<Name>` (DB-001, owner SVC-001) — satisfies [FR-…]
| Field | Type | Null? | Default | Constraints / validation | Source (PRD) | PII? | Notes |
|---|---|---|---|---|---|---|---|
| id | <id type> | no | generated | PK | | no | |
| … | | | | | | | |
 
- **Relationships:** <1—N, N—N with FK/behaviour on delete>
- **Indexes & uniqueness (with reason):** <e.g. dedup key from BR-002>
- **Derived/computed values:** <…>
- **Retention & deletion:** <from NFR-003; cascade rules for "clear all data">
- **Volume estimate:** <rows, size at 1 yr / 3 yrs>
 
## 9.3 State machines (for every status-bearing entity)
### SM-001: <e.g. Job lifecycle>
| From | Event / trigger | To | Guard (rule) | Side effects | Allowed actors |
|---|---|---|---|---|---|
States: <…> · Terminal: <…> · Illegal transitions → error `<code>`.
 
## 9.4 Identity, keys and deduplication
<ID strategy, natural keys, normalisation rules for matching (e.g. BR-002 key construction, text normalisation, tie-breaks)>
 
## 9.5 Consistency and transactions
<where strong consistency is required; transaction boundaries; how cross-service consistency is achieved (eventual, saga, outbox); idempotency keys>
 
## 9.6 Migrations, seed and fixtures
<tool, naming, expand→migrate→contract rule, seed data for dev, anonymised fixtures for tests>
 
## 9.7 Backup, restore, export, deletion
<method, frequency, restore procedure and test; export format (PRD FR-007); full-delete procedure and verification (FR-009)>
 
## 9.8 File / blob data
<stored documents, generated PDFs, paths, naming, size limits, cleanup>
 
---
 
# 10. Data flow between services
 
## 10.1 Rules
| Rule | Decision |
|---|---|
| When to use sync call vs async event | |
| Who may write which data (single writer principle) | |
| How read-only copies are kept in sync | |
| Failure propagation (timeout, retry, circuit breaker, dead-letter) | |
| Ordering and idempotency guarantees | |
| Correlation ID propagation | |
| Service-to-service transport inside the bundle (never direct imports) | |
| Contract compatibility rule for partial upgrades | |
 
## 10.2 Flow per PRD journey (one per JRN)
### FLW-001: <JRN-001 name>
```mermaid
sequenceDiagram
  actor U as User
  participant UI
  participant S1 as SVC-001
  participant S2 as SVC-002
  participant X as PORT/INT
  U->>UI: action
  UI->>S1: API-001
  S1->>S2: EVT-001 (async)
  S2->>X: port call
  X-->>S2: result
  S2-->>S1: EVT-002
  S1-->>UI: response
```
| Step | From → To | Mechanism (API/EVT/PORT) | Payload (contract ID) | Failure handling | PRD step/FR |
|---|---|---|---|---|---|
 
## 10.3 Data ownership & movement matrix
| Data | Source of truth | Copies held by | Sync method | Max staleness | PII / sensitive? |
|---|---|---|---|---|---|
 
---
 
# 11. Interfaces and contracts (contract-first)
 
**Contract location:** `/contracts` (schema language: <OpenAPI / JSON Schema / Protobuf>). Code and tests are generated/validated from these files. Versioning: <semver, deprecation policy>.
 
### API-001: `<METHOD> /path` (or command/query name for in-process contracts)
- **Owner:** SVC-001 · **Satisfies:** [FR-001.AC1]
- **Auth / role:** <…>
- **Request schema / validation (BR links):** <…>
- **Success response:** <…>
- **Errors:** | Code | Condition | Body | PRD message / EC-xxx |
- **Idempotency / rate limit / pagination:** <…>
 
### EVT-001: `<domain.event>`
- **Producer / consumers:** <…> · **Trigger:** <…>
- **Payload schema:** <…> · **Delivery:** <guarantee, ordering key, idempotent consumer?>
- **Retry / dead-letter:** <…> · **Schema version policy:** <…>
 
---
 
# 12. Integrations and provider-agnostic design
 
> Principle: **the core never imports a vendor SDK.** Every external capability sits behind a **port** (an interface the core owns). Providers are **adapters** selected by configuration. Swapping a provider = new adapter + config change, zero core changes.
 
## 12.1 Port catalog
| ID | Port (capability) | Used by | Methods (signature summary) | Adapters planned | Default | Test double |
|---|---|---|---|---|---|---|
| PORT-001 | `LLMProvider` | SVC-0xx | `generate_structured(task, schema, input) → result` | provider A, provider B, local model | <…> | deterministic fake |
| PORT-002 | `JobSource` | SVC-0xx | `search(prefs) → [RawJob]`, `read_description(url)` | LinkedIn-public, Greenhouse, generic career page | | recorded fixtures |
| PORT-003 | `EmailReader` | SVC-0xx | `list_messages(since)`, `get_message(id)` (read-only) | Gmail, Outlook, IMAP | | fake inbox |
| PORT-004 | `DocumentRenderer` | SVC-0xx | `render_pdf(doc)` | | | |
| PORT-005 | `ContactFinder` (Next slice) | | | | | |
| PORT-006 | `Clock`, `Storage`, `SecretStore` | all | | | | |
 
## 12.2 AI/LLM abstraction (model-agnostic requirements)
| Aspect | Decision |
|---|---|
| Interface | task-oriented (`tailor_resume`, `draft_cover_letter`, `extract_skills`, `classify_email`), not "call model X" |
| Capability declaration | each adapter declares: context size, structured-output support, tool use, cost per unit, rate limits |
| Provider/model selection | config (`ai.provider`, `ai.model`, per-task overrides); no model names in code |
| Prompt management | prompts versioned in `/prompts/<task>/vN.md` with input/output schema; template engine: <…> |
| Output contract | JSON-schema-validated structured output; validation failure → retry policy → typed error |
| **Truthfulness guard (BR-001)** | post-generation verifier: every resume claim must map to a master-resume point ID; unmapped claims are rejected before display (deterministic check, not another model's opinion) |
| Fallback chain | primary → secondary provider → user-visible error (PRD wording) |
| Cost & usage tracking | per-call tokens/cost logged; budget cap from DEC-027 |
| Data minimisation | what personal data may be sent to a provider; redaction rules; per-provider data-handling note |
| Determinism for tests | fakes for unit/integration; **eval suite** (golden inputs, rubric, thresholds) for quality; evals run on provider change |
| Swap procedure | steps to add a provider: implement port → pass port contract tests → pass eval suite → register in config |
 
## 12.3 Port contract tests
Every port ships a reusable **contract test suite**; every adapter (real or fake) must pass it identically.
 
## 12.4 Third-party integration records
### INT-001: <provider / source>
- **Purpose · Satisfies:** <…>
- **Port & adapter:** PORT-00x / `<adapter name>`
- **Access method:** <official API / feed / public page parsing> · **Auth:** <…>
- **Legal / ToS stance and risk:** <…> (ties to RISK-001)
- **Limits & politeness:** <rate limits, backoff, user-agent policy, quotas>
- **Failure handling:** <timeouts, retries, partial results, "Needs Attention" mapping to PRD>
- **Cost:** <…> · **Sandbox / fixtures for tests:** <…>
- **Replacement plan:** <alternate provider>
 
---
 
# 13. Security and privacy
 
| ID | Control | Mechanism | Satisfies | Verified by |
|---|---|---|---|---|
| SEC-001 | Authn/authz (or documented N/A) | | | |
| SEC-002 | Secrets & OAuth token storage | | NFR-003 | |
| SEC-003 | Encryption at rest / in transit | | NFR-003 | |
| SEC-004 | Read-only email scope enforcement | | NFR-007 | |
| SEC-005 | Personal data deletion & export | | FR-009 | |
| SEC-006 | Outbound data policy (what may leave the machine) | | NFR-003 | |
| SEC-007 | Input validation, file-upload limits (10 MB), safe parsing | | EC-004 | |
| SEC-008 | Supply-chain (pinned deps, scans) | | – | |
 
---
 
# 14. Non-functional design
 
| PRD ID | Expectation | Design response | Budget / numbers | Verified by |
|---|---|---|---|---|
 
---
 
# 15. Infrastructure and environments
 
| Environment | Purpose | Data | Deployed/installed from | Differences from production |
|---|---|---|---|---|
| local | dev | seed/fake | | |
| ci | automated tests | ephemeral | | |
| staging / pre-release | validation | anonymised | | |
| production / user machine | real | real | | |
 
**Config & feature flags:** <…> · **Infra components (INF-xxx):** <…>
 
---
 
# 16. Observability and operations
 
Logging, metrics (technical + business MET-xxx), tracing, alerts or in-product health indicators, diagnostics export (for a single-user copy: how a user/agent gets a debug bundle without leaking PII), runbooks.
 
---
 
# 17. Test architecture and completion contracts
 
## 17.1 Strategy by layer
| Layer | Scope | Tools | Where (path) | Runs | Gate |
|---|---|---|---|---|---|
| Unit | domain rules (BR-xxx), pure logic | | `services/*/tests/unit` | every commit | ≥ N% coverage, must pass |
| Integration | service + its real datastore | | `tests/integration` | every PR | pass |
| Contract (API/EVT) | schemas & consumer expectations | | `tests/contract` | every PR | pass |
| Port contract | every adapter vs port suite | | `contracts/ports/tests` | every PR | pass |
| AI eval | quality + truthfulness of generated output | | `evals/` | on prompt/model change, nightly | thresholds |
| End-to-end | PRD journeys | | `tests/e2e` | pre-release | pass |
| Non-functional | speed, resilience, scale | | `tests/perf` | pre-release | NFR thresholds |
| Security | SEC-xxx | | pipeline | every PR | no high findings |
 
## 17.2 Test conventions
Naming (`<ID>_<behaviour>`), test-data builders, fixture/recorded-response policy for web sources and email, time and randomness control, flaky-test policy (quarantine ≤ N days), how test IDs map to PRD acceptance criteria (`FR-001.AC1`).
 
## 17.3 Service Completion Contract (template; instantiate per service)
A service is **COMPLETE** only when every box is true and evidence is attached:
 
### Completion contract: SVC-001
- [ ] All use cases in its spec implemented; every mapped PRD acceptance criterion has a passing automated test (list: FR-001.AC1 → test id)
- [ ] Business rules BR-… each have unit tests including the PRD worked example
- [ ] Public contracts (API/EVT/PORT) match `/contracts` exactly; contract tests green
- [ ] Runs and passes tests with all dependencies replaced by test doubles (isolation proof)
- [ ] Starts, stops and reports health on its own (own process, own config namespace, own data store/schema); no code imported from another service
- [ ] Works with the previous minor version of every contract it consumes (partial-upgrade safety)
- [ ] Integration tests pass against the real datastore with migrations applied from empty and from previous version
- [ ] Failure scenarios (EC-…) covered: dependency down, timeout, invalid input, duplicate, concurrent action
- [ ] Architecture-rule check, lint, format, type-check pass; coverage ≥ N%
- [ ] Observability in place: logs with correlation ID, metrics, error codes documented
- [ ] No PII/secrets in logs (automated scan)
- [ ] Config documented with defaults; no hard-coded values
- [ ] Performance budget for its hot path met (NFR-… test id)
- [ ] `SPEC.md` and contract docs updated; test double published for dependants
- [ ] **Evidence recorded:** test report path, coverage report, CI run link/hash
 
## 17.4 Cross-service completion gates
Integration of service sets through flows FLW-xxx, then end-to-end journeys JRN-xxx, then NFR suites, then release checks (§18).
 
---
 
# 18. CI/CD, release and deployment
 
## 18.1 Pipeline
`format/lint/type → unit → architecture rules → build → integration → contract → security/licence scan → package → AI evals (if triggered) → e2e → publish`
 
## 18.2 Release and update strategy
- **Method:** <how new versions reach each user copy / environment> (DEC-021)
- **Data-migration policy:** backward compatible; automatic backup before migration; failed migration → restore backup
- **Rollback:** trigger, steps, time, what data is preserved
- **Versioning & changelog:** <scheme>
 
---
 
# 19. Developer and agent workflow
 
| Topic | Decision |
|---|---|
| One-command setup (`make setup`, etc.) | |
| Standard commands (`test`, `lint`, `run`, `build`, `new-service`) | |
| Branch / PR rules and review checklist | |
| How an agent picks up a task (from phase file) and what it must read first | |
| Definition of Done (task) | contract in §17.3 satisfied + docs updated |
| How an agent requests a decision change | open `Q-T…`, stop, do not improvise |
| Context files provided to agents (`AGENTS.md`, per-service `SPEC.md`) | |
 
---
 
# 20. Traceability matrix (no gaps for `must`/`should`)
 
| PRD ID | Priority | DEC/ADR | SVC | DB/Entity | API/EVT/PORT/INT | SM | SEC | Verified by (test layer + ID pattern) |
|---|---|---|---|---|---|---|---|---|
| FR-001 | must | | | | | | | |
 
**Uncovered PRD items:** <must be empty or each has Q-id>
 
---
 
# 21. Risks and open questions
 
| ID | Type | Description | Impact | Mitigation / owner |
|---|---|---|---|---|
 
| ID | Question | Blocks | Owner | Status | Answer |
|---|---|---|---|---|---|
 
---
 
# 22. Build-order hints for the Planner
 
- **Foundations:** repo skeleton, tooling, CI, config, logging, ports with fakes, migrations framework
- **Dependency edges:** <service → service, port → adapter>
- **De-risk first:** <riskiest integration or generation-quality loop>
- **Vertical slices by journey:** JRN-001 → [services…], …
- **Parallelisable work for multiple agents (non-overlapping services):** <…>
 
---
 
# 23. Validation checklist (all must pass before `ready-for-next-stage`)
 
**Completeness**
- [ ] Decision register (§2) has every category decided; `undecided = 0`
- [ ] Every PRD gap from the PRD review is resolved in §1.2 or sent back as a `Q-`
- [ ] Every `must`/`should` FR, NFR, BR is traced in §20 to design items and a test layer
 
**Architecture**
- [ ] §4 shows granularity analysis, boundary rules, independent-scaling triggers, and a justified deployment topology (ADR-002)
- [ ] Bundle-safety rules in §4.5 are satisfied (own process, own data, own config, contract-only communication)
- [ ] Every service has a spec with boundary rationale, owned data, contracts, failure behaviour, size budget
- [ ] No shared datastores; single writer for every piece of data
 
**Data**
- [ ] Datastore type justified; field-level dictionary for every entity; state machines for every status field
- [ ] ID/dedup strategy, consistency model, migrations, backup/restore, export and delete defined
 
**Flow**
- [ ] A sequence flow exists for every journey; sync/async rule and failure propagation defined
 
**Code**
- [ ] Repo tree, layering pattern, dependency rules (tool-enforced), conventions, quality gates and shared-code policy defined
- [ ] All versions pinned; dependency policy stated
 
**Integrations**
- [ ] Every external capability has a port, ≥1 adapter, a fake, and contract tests
- [ ] AI abstraction covers selection by config, prompt versioning, schema validation, truthfulness guard, fallback, cost, swap procedure, evals
 
**Testing**
- [ ] Layered strategy with paths and gates; completion contract defined for every service
- [ ] AI-output evals defined with thresholds
 
**Operations**
- [ ] Runtime/packaging/update model, environments, CI/CD, rollback, observability defined
- [ ] Agent workflow and change control defined; `AGENTS.md` and per-service `SPEC.md` listed
 
**Hygiene**
- [ ] No unresolved decision hidden in prose; all are `Q-`/`ASM-`
- [ ] `handoff.counts` and `decision_register` counts match the document
 