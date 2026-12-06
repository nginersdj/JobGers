# PRD Validation Rules (§15 Checklist Rubric)

Every PRD in `documents/PRD-Non-Tech/` must be audited against all 11 items from §15 of `documents/PRD-Non-Tech/PRD-Template.md`.

## The 11 Mandatory Checklist Items

| # | Checklist Item | Pass Criteria | Automated? |
|---|---|---|---|
| 1 | Original idea preserved verbatim in §1.1 | §1.1 blockquote matches the user's raw idea character-for-character with zero edits. | Partial (non-empty check) + Semantic |
| 2 | Every persona appears in at least one journey | Every `PER-xxx` declared in §2.1 is referenced in at least one `JRN-xxx` in §4. | Yes (`validate_prd.py`) |
| 3 | Every journey has a failure path, and every step references the requirements it needs | Every `JRN-xxx` has ≥1 substantive failure/alternate path and every step row references ≥1 valid `FR-xxx`. | Yes (`validate_prd.py`) + Semantic |
| 4 | Every FR has priority, persona, journey link, ≥1 acceptance criterion in Given/When/Then, and error behaviour | Every `FR-xxx` has `Priority` (`must`/`should`/`could`/`wont`), valid `PER-xxx`, valid `JRN-xxx`, ≥1 `FR-xxx.ACn` with `Given`/`When`/`Then`, and explicit empty/loading/error behaviour. | Yes (`validate_prd.py`) + Semantic |
| 5 | Every FR is linked to a goal or metric (no orphan features) | Every `FR-xxx` cites a valid `G-xx` or `MET-xxx` in `Why it matters:` and is listed in §14 Traceability summary. | Yes (`validate_prd.py`) |
| 6 | Every business rule has a worked example | Every `BR-xxx` row in §6 has a concrete worked example (not blank, not `<...>`, not just restating the rule). | Yes (`validate_prd.py`) + Semantic |
| 7 | Quality expectations have measurable numbers, or an open question explaining why not | Every `NFR-xxx` in §8 has a measurable target (numbers, %, explicit standard/list) OR cites an open `Q-xxx` in §12. | Partial + Semantic |
| 8 | Roles/permission matrix covers every FR | Every `FR-xxx` appears in §2.2's Roles and permissions table across all personas, Admin, and Not signed in. | Yes (`validate_prd.py`) + Semantic |
| 9 | No technology terms appear anywhere | Zero forbidden technical terms (including veiled format/tech terms like `PDF`, `CSV`, `spreadsheet`, `URL`, `web address`, `source document`, `parsed`, `sync`, `queue`) outside §1.1 (raw user quote) and §15 (checklist text itself). | Yes (`validate_prd.py`) + Semantic |
| 10 | All unknowns are `Q-` or `ASM-` items, none are hidden in prose | Zero `TBD`, `TODO`, `???`, `to be decided`, `<placeholder>`, or unlogged open uncertainties outside §11/§12. | Yes (`validate_prd.py`) + Semantic |
| 11 | `handoff.counts` matches the document | YAML frontmatter `handoff.counts` (`personas`, `journeys`, `functional_requirements`, `business_rules`, `quality_expectations`, `open_questions` counting **only `Status: open`** rows) exactly equals document counts. | Yes (`validate_prd.py`) |

## Architect-Readiness Gate (Mandatory Semantic Checks Beyond §15)

A PRD must NOT be set to `ready-for-next-stage` if any of these architecture-blocking or requirement-completeness checks fail:

| Category | Check | Failure Signal |
|---|---|---|
| **Fix before approving** | Platform, delivery & distribution | Vague platform ("desktop" / "mobile") without installed vs. browser model, OS list, installer owner, or update mechanism |
| **Fix before approving** | External / AI processing vs. privacy | Promises "private/local-only" storage while smart features imply sending personal data to online AI/external services without explicit approval or `Q-xxx` |
| **Fix before approving** | External provider specifics | Connects to email/calendar/payments/etc. without naming MVP provider(s) (e.g., Gmail vs. Outlook) |
| **Fix before approving** | Third-party ToS / blocking vs. metrics | External reading ignores ToS/blocking risk, or an `Out of scope` rule undermines a `MET-xxx` target |
| **Fix before approving** | Cap overflow & deduplication interaction | Numeric cap/batch size lacks overflow rule (drop vs. carry over) or risks marking dropped items as already seen |
| **Should fix** | Concrete matching & missing fields | Subjective words ("relevant", "high-confidence") undefined, or missing/unlisted fields (e.g., unlisted salary) unhandled |
| **Should fix** | Input-to-output completeness & post-import editing | Downstream outputs require fields never collected in earlier FRs (e.g., contact info), or imported inputs lack an edit/fix AC |
| **Should fix** | BR exception-to-FR coverage | A `BR-xxx` Exception describes a user capability with no backing `FR-xxx` or AC |
| **Should fix** | Entity lifecycle & out-of-order transitions | Stateful entity lacks a canonical state table, allowed transitions (including Cancel/Withdraw), or out-of-order update handling |
| **Should fix** | Single-priority FR alignment | A `should`/`could` FR bundles a `must` privacy/compliance capability |
| **Should fix** | External check rules & backup/restore | Missing manual-vs-auto cadence, lookback window, stored-content scope, or device-switch backup/restore |
| **Minor** | Precision & realism | Off-by-one boundary mismatch (`14 days` vs `day 15`), meaningless uptime % on local desktop apps, unclear shared vs. separate limits, or `MET-xxx` unmeasurable in a private single-user copy |

## Forbidden Technology Terms (Non-Exhaustive Scan List)

The following terms must **NOT** appear anywhere in §1.2–§14:
- Infrastructure / architecture: `database`, `API`, `APIs`, `server`, `servers`, `microservice`, `microservices`, `monolith`, `framework`, `cloud`, `cluster`, `container`, `Docker`, `Kubernetes`, `AWS`, `GCP`, `Azure`, `CDN`, `serverless`, `load balancer`, `queue`, `broker`, `Kafka`, `RabbitMQ`
- Data / backend: `SQL`, `NoSQL`, `Postgres`, `PostgreSQL`, `MySQL`, `MongoDB`, `Redis`, `cache`, `caching`, `schema`, `table join`, `index`, `query`, `stored procedure`, `ORM`, `migration`, `backend`, `endpoint`, `endpoints`, `REST`, `RESTful`, `GraphQL`, `gRPC`, `webhook`, `JSON`, `XML`, `YAML`, `payload`, `HTTP`, `HTTPS`, `cron`, `JWT`, `OAuth`, `OAuth2`, `SDK`
- Frontend / code / veiled file-or-format tech terms: `frontend`, `React`, `Vue`, `Angular`, `Next.js`, `TypeScript`, `JavaScript`, `Python`, `Node.js`, `Swift`, `Kotlin`, `Flutter`, `DOM`, `CSS`, `HTML`, `component`, `repo`, `repository`, `git`, `CI/CD`, `URL`, `PDF`, `CSV`, `spreadsheet`, `web address`, `source document`, `parsed`, `parsing`, `sync`, `syncing`, `regex`

### Plain-Language Replacements
- Instead of `database` -> `saved records` / `the product's records`
- Instead of `API` / `webhook` -> `connection to an external service` / `automatic update from [partner]`
- Instead of `server` / `cloud` -> `the product` / `the service`
- Instead of `endpoint` / `payload` -> `action` / `information sent`
- Instead of `cache` -> `remembered copy` / `saved locally`
- Instead of `cron job` -> `scheduled daily check`
- Instead of `JWT` / `OAuth` -> `signed-in session` / `sign in with Google`
- Instead of `PDF` / `CSV` / `spreadsheet` / `source document` -> `downloadable document` / `printable copy` / `exportable table` / `complete career document`
- Instead of `URL` / `web address` -> `link`
- Instead of `parsed` / `sync` / `queue` -> `read and organized` / `check for updates` / `list`
