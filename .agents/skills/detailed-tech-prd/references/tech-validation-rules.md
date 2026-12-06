# Tech PRD Validation Rules (§23 Checklist Rubric & Planner-Readiness Gate)

Every Technical PRD in `documents/PRD-Tech/` must be audited against all **19 items** in §23 (`Validation checklist`) of `documents/PRD-Tech/PRD-Tech-template.md`, cross-checked against its upstream Non-Tech PRD (`documents/PRD-Non-Tech/<product-slug>-PRD.md`), and verified against the **Planner-Readiness Gate**.

## The 19 Mandatory Checklist Items (§23)

| # | Category | Checklist Item | Pass Criteria | Automated? |
|---|---|---|---|---|
| 1 | Completeness | Decision register (§2) has every category decided; `undecided = 0` | All 30 categories (`DEC-001`–`DEC-030`) present, non-empty decision (`N/A` includes explicit reason), `Status == decided`, frontmatter `decision_register.undecided == 0`. | Yes (`validate_tech_prd.py`) |
| 2 | Completeness | Every PRD gap from the PRD review is resolved in §1.2 or sent back as a `Q-` | §1.2 table has concrete resolution + `DEC-xxx` or `Q-xxx` (no `<…>` placeholders); any open `Q-` in upstream PRD is explicitly accounted for. | Partial + Semantic |
| 3 | Completeness | Every `must`/`should` FR, NFR, BR is traced in §20 to design items and a test layer | Every `must`/`should` `FR-xxx`, every `NFR-xxx`, and every `BR-xxx` from the upstream Non-Tech PRD appears in §20 with non-empty design columns and test layer; `Uncovered PRD items` is empty or every item has a `Q-` ID. | Yes (`validate_tech_prd.py --prd`) + Semantic |
| 4 | Architecture | §4 shows granularity analysis, boundary rules, independent-scaling triggers, and a justified deployment topology (ADR-002) | §4.2 table populated, §4.3 `<N>` placeholders replaced with concrete numbers, §4.4 has scaling trigger rows, §4.5 states chosen A/B/C topology + `ADR-002` exists in §3. | Yes + Semantic |
| 5 | Architecture | Bundle-safety rules in §4.5 are satisfied (own process, own data, own config, contract-only communication) | §4.5 topology details concretely specify process/container per service, transport/ports, local data layout, config namespace, bundle manifest, start/stop command, and compatibility rule. | Semantic |
| 6 | Architecture | Every service has a spec with boundary rationale, owned data, contracts, failure behaviour, size budget | Every `SVC-xxx` in §8.1 has a matching §8.2 spec containing all required fields (responsibility, boundary rationale, `Satisfies`, owned data, public contract, dependencies, failure behaviour, scaling trigger, config keys, test double, size budget). | Yes + Semantic |
| 7 | Architecture | No shared datastores; single writer for every piece of data | Every `DB-xxx` in §9.1 has exactly one owning `SVC-xxx`; §10.3 Data ownership matrix assigns a single Source of Truth per data item; no service reads/writes another service's datastore. | Yes + Semantic |
| 8 | Data | Datastore type justified; field-level dictionary for every entity; state machines for every status field | §9.1 has justification + rejected alternatives + ADR; §9.2 has field-level tables (`Field`, `Type`, `Null?`, `Default`, `Constraints`, `Source`, `PII?`); §9.3 has `SM-xxx` for every status-bearing entity. | Yes + Semantic |
| 9 | Data | ID/dedup strategy, consistency model, migrations, backup/restore, export and delete defined | §9.4, §9.5, §9.6, §9.7 (and §9.8 if files/blobs exist) are all concretely filled with zero template placeholders. | Yes + Semantic |
| 10 | Flow | A sequence flow exists for every journey; sync/async rule and failure propagation defined | §10.1 rules table is filled; §10.2 has one `FLW-xxx` with a Mermaid `sequenceDiagram` + step table for every `JRN-xxx` in the upstream Non-Tech PRD. | Yes (`validate_tech_prd.py --prd`) + Semantic |
| 11 | Code | Repo tree, layering pattern, dependency rules (tool-enforced), conventions, quality gates and shared-code policy defined | §7.1–§7.7 filled; §7.2 names a concrete CI enforcement tool; §7.5 has numeric coverage gate; §7.6 states explicit allow/forbid lists. | Yes + Semantic |
| 12 | Code | All versions pinned; dependency policy stated | Every non-`N/A` row in §6 has an exact pinned version (no `latest`, `TBD`, blank, or `<…>`) and licence; dependency policy specifies licence allow-list + lockfile + vulnerability scan. | Yes + Semantic |
| 13 | Integrations | Every external capability has a port, ≥1 adapter, a fake, and contract tests | §12.1 `PORT-xxx` rows have adapters, defaults, and test doubles; §12.3 defines port contract tests; §12.4 has `INT-xxx` records for external providers/sources with legal/ToS stance. | Yes + Semantic |
| 14 | Integrations | AI abstraction covers selection by config, prompt versioning, schema validation, truthfulness guard, fallback, cost, swap procedure, evals | All 11 rows of §12.2 concretely filled (or explicit `N/A — <reason>` when upstream PRD uses zero AI). | Partial + Semantic |
| 15 | Testing | Layered strategy with paths and gates; completion contract defined for every service | §17.1 table filled with tools/paths/gates; §17.3 has an instantiated `### Completion contract: SVC-xxx` section for **every** `SVC-xxx` declared in §8. | Yes + Semantic |
| 16 | Testing | AI-output evals defined with thresholds | §17.1 `AI eval` row + §12.2 specify concrete rubric and numeric pass thresholds (or explicit `N/A — <reason>` when upstream PRD uses zero AI). | Semantic |
| 17 | Operations | Runtime/packaging/update model, environments, CI/CD, rollback, observability defined | §5 table complete, §15 environments complete, §16 observability & diagnostics defined, §18.1 pipeline & §18.2 release/migration/rollback defined. | Yes + Semantic |
| 18 | Operations | Agent workflow and change control defined; `AGENTS.md` and per-service `SPEC.md` listed | §0.3 change control present; §19 table completely filled; `AGENTS.md` and `services/<name>/SPEC.md` explicitly listed in §7.3 and §19. | Yes + Semantic |
| 19 | Hygiene | No unresolved decision hidden in prose; all are `Q-`/`ASM-`; `handoff.counts` & `decision_register` match | Zero `TBD`, `TODO`, `???`, `<…>`, `<...>`, `<N>` placeholders outside code fences; frontmatter `decision_register` (`total`, `decided`, `undecided`) and all 11 `handoff.counts` keys match exact document counts (`open_questions` counts `Status == open` only). | Yes (`validate_tech_prd.py`) |

## Planner-Readiness Gate (Mandatory Semantic Checks Beyond §23)

A Tech PRD must **NOT** be set to `ready-for-next-stage` if any of these fail:

| Check | Failure Signal | Route To |
|---|---|---|
| **Zero silent product decisions** | Tech PRD invents user-facing rules, caps, or scope changes not present in the upstream Non-Tech PRD | `tech-prd-interviewer` (raise `Q-xxx` back to PRD) |
| **Verified pinned versions & licences** | Unpinned ranges (`^`, `~`, `latest`), made-up version numbers, or GPL/AGPL dependency violating §6 licence allow-list | `tech-prd-researcher` (web search) → `tech-prd-drafter` |
| **Zero dangling IDs** | References to `SVC-`, `DB-`, `API-`, `EVT-`, `PORT-`, `INT-`, `ADR-`, or `DEC-` IDs that are not defined in their canonical sections | `tech-prd-drafter` |
| **Contract-first completeness** | Cross-service calls in §8.3 or §10.2 without a matching `API-xxx` or `EVT-xxx` in §11 | `tech-prd-drafter` |
| **Privacy & security alignment** | §13 (`SEC-xxx`) omits or contradicts privacy, encryption, read-only scope, or deletion requirements from upstream `NFR-003` / `NFR-007` | `tech-prd-drafter` or `tech-prd-interviewer` |
| **Actionable Planner handoff (§22)** | §22 lacks concrete foundations, dependency edges, de-risking target, per-journey vertical slices, or non-overlapping parallel service tracks | `tech-prd-drafter` |
