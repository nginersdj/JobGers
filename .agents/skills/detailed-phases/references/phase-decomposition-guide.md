# Phase Decomposition & Interview Playbook

Reference guide for `phases-architect`, `phases-interviewer`, and `phases-orchestrator`.

---

## 1. Strict Naming Convention (`NN-{word1}-{word2}.md`)

Every phase file in the target phases directory MUST match:
```regex
^\d{2}-[a-z0-9]+-[a-z0-9]+\.md$
```
- **Zero-padded 2-digit prefix:** `01`, `02`, ..., `99`, strictly contiguous with no gaps.
- **Strictly two lowercase kebab-case words** capturing the phase's primary deliverable:
  - Foundations: `01-repo-foundation.md`, `02-shared-contracts.md`
  - Services: `03-profile-service.md`, `04-notification-service.md`, `05-discovery-service.md`, `06-pack-core.md`, `07-pack-pdf.md`, `08-tracker-service.md`, `09-email-sync.md`
  - Frontend: `10-web-shell.md`, `11-feed-ui.md`, `12-pack-ui.md`, `13-tracker-ui.md`
  - Verification & Ops: `14-e2e-hardening.md`, `15-release-ops.md`
  - Next / Later slices: `16-outreach-service.md`, `17-insights-ui.md`
- **Master Index:** Always `00-phase-index.md`.

---

## 2. Phase Sizing Heuristics (Small Yet Complete)

An AI coding agent performs best when a phase is bounded, unambiguous, and verifiable in one focused session:

| Metric | Ideal Target | Warning Threshold | Hard Split Trigger |
|---|---:|---:|---:|
| Files created/modified | 8–20 files | 25 files | > 30 files |
| Estimated LOC (incl. tests) | 600–1,800 LOC | 2,500 LOC | > 3,000 LOC |
| Services per phase | 1 service (or 1 bounded sub-slice) | 1 complex service | ≥ 2 services in one phase |
| UI views/journeys per phase | 1–2 tightly related views | 3 views | Entire frontend in 1 phase |
| Verification runtime | < 2 min local | < 5 min | Unrunnable / manual-only |

### When to Split a Single Service into 2 Phases
Split a service (e.g., `pack-service` or `discovery-service`) into two sequential phases when it combines heavy independent subsystems:
- Example A: `06-pack-core.md` (DB, `PORT-001` LLM adapters, `BR-001` truthfulness verifier, APIs) → `07-pack-pdf.md` (`PORT-004` Tectonic LaTeX escaping/PDF compile + `/evals` suite).
- Example B: `05-discovery-core.md` (DB, dedup `BR-002`, archive `BR-005`, APIs/events) → `06-discovery-connectors.md` (`PORT-002` Apify + ATS + career-page adapters & contract tests).

### Never Split Mid-Invariant
Never create a phase that:
- Writes schemas/models without migrations or tests.
- Writes API endpoints without contract tests or fakes.
- Leaves broken imports, failing `make check`, or half-implemented business rules.

---

## 3. Parallel Wave & Path Disjointness Rules

Multiple AI agents can execute phases in the same `parallel_wave` concurrently **only if**:
1. Every phase in Wave `W` depends **only** on phases in waves `< W`.
2. For any two phases `A` and `B` in the same Wave `W`, their `owns_paths` have **zero overlap**:
   - Neither `pA == pB`, nor `pA` is a parent directory of `pB`, nor `pB` is a parent directory of `pA`.
3. Shared root files (`Makefile`, `infra/docker-compose.yml`, `infra/bundle-manifest.json`, `apps/web-ui/src/App.tsx`, root `pyproject.toml` / `package.json`) are owned by **one** wave-0/wave-1 foundation phase or a dedicated wiring/integration phase — never edited concurrently by parallel service phases.

---

## 4. User Clarification Interview Playbook

### Round 1 — Blueprint Review & Planning Decisions (2–5 Questions)
Always display the proposed Phase Blueprint table first, then ask only the questions not already answered by the user:

1. **Scope Boundary:**
   - **Option A (Recommended for MVP launch):** Include all `must` and `should` MVP items; defer `could` / Next-slice services (`SVC-007`, etc.) to a later pass.
   - **Option B (MVP + Next Slice Gated):** Include all MVP phases first, followed by feature-flagged Next-slice phases at the end of the DAG.
   - **Option C (Full):** Include every `must`, `should`, and `could` item from the Tech PRD.
2. **Phase Granularity:**
   - **Option A (Recommended — Balanced):** 1 phase per service (splitting only heavy services) + shell + focused UI slices (~10–25 files/phase).
   - **Option B (Ultra-Granular):** Split services into domain/data vs adapters/API (~5–12 files/phase; more phase files, smaller context per session).
3. **Output Folder:**
   - **Option A (`documents/Phases/`):** Flat inside `documents/Phases/` (`00-phase-index.md`, `01-...md`, ...) — best when this repo holds one product.
   - **Option B (`documents/Phases/<product-slug>/`):** Subfolder per product — best when `documents/Phases/` will host multiple products.
4. **Execution Mode:**
   - **Option A (Recommended — Parallel-Safe Waves):** Disjoint `owns_paths` per wave so 1 or many AI agents can execute safely.
   - **Option B (Strictly Sequential):** Linear `01 → 02 → ... → NN` single-agent chain.
5. **Blueprint Adjustments:** Confirm the proposed phase list, ordering, and 2-word filenames (or specify any splits/merges/renames).

*(Add any Tech-PRD-specific ambiguity questions discovered by `phases-architect`.)*

### Impasse Criteria
Stop questioning and trigger `phases-orchestrator`'s Impasse Protocol when:
1. User explicitly says "don't know / skip / stop / finalize as-is".
2. The same blocking question remains unanswered after **2 consecutive follow-up rounds**.
3. The blocker stems from an unresolved upstream `Q-Txx` / `Q-xxx` requiring external sign-off.
