---
doc_type: phase_prd
phase_id: PH-01
phase_number: 1
phase_slug: "01-repo-foundation"
title: "Monorepo Foundation, Tooling & Local Bundle Infra"
product_name: "Jobgers"
status: completed # pending | in_progress | blocked | completed
parallel_wave: 0
depends_on: []
upstream_tech_prd: "documents/PRD-Tech/jobgers-Tech-PRD.md"
upstream_non_tech_prd: "documents/PRD-Non-Tech/jobgers-PRD.md"
estimated_files: 18
estimated_loc: 1100
owns_paths:
  - "AGENTS.md"
  - "Makefile"
  - "pyproject.toml"
  - "uv.lock"
  - ".env.example"
  - ".gitignore"
  - ".pre-commit-config.yaml"
  - "infra/"
  - "tools/new-service"
  - "tools/check_licences.py"
forbidden_paths:
  - "documents/PRD-Non-Tech/"
  - "documents/PRD-Tech/"
  - "services/"
  - "shared/"
  - "contracts/"
  - "apps/"
prd_ids_covered: ["NFR-003", "NFR-006", "NFR-008"]
tech_ids_covered: ["DEC-002", "DEC-003", "DEC-010", "DEC-015", "DEC-016", "DEC-021", "DEC-024", "DEC-025", "DEC-026", "DEC-028", "DEC-030", "INF-001", "INF-002", "INF-003", "SEC-001", "SEC-002", "SEC-008"]
completed_at: "2026-12-06T19:07:00+05:30"
completed_by: "phase-exec-team"
evidence_commit: "local-verified"
---

<!-- PHASE_STATUS: completed -->

> **Purpose:** Bootstrap the Jobgers monorepo skeleton, pinned Python/Node toolchain config, hexagonal architecture boundary linters, single-bundle Docker Compose & `bundle-manifest.json`, `tools/new-service` generator, root `AGENTS.md`, and `Makefile` quality gates (`make setup`, `make check`, `make up`, `make down`, `make update`) so every subsequent phase starts from a green, deterministic baseline.

---

# 0. Strict Agent Operating Rules (Mandatory)

1. **Pre-Start Dependency Gate (Hard Stop):** `PH-01` has `depends_on: []` (root foundation phase). If this phase already has `status: completed` and `<!-- PHASE_STATUS: completed -->`, stop and do not re-run.
2. **Authoritative hierarchy:** Follow `documents/PRD-Tech/jobgers-Tech-PRD.md` verbatim. Never invent libraries, versions, ports, or architectural patterns.
3. **Reading order before writing code:** Read this entire phase file (§0–§9) → read ONLY the Tech PRD sections listed in §3.
4. **Strict file & boundary discipline:** Create/modify files **ONLY** inside `owns_paths`. **NEVER** touch `forbidden_paths` or create service business logic here.
5. **Zero unlisted dependencies:** Pin exact versions from Tech PRD §6 (`Python 3.13.3`, `uv 0.13.12`, `ruff 0.16.0`, `pyright 1.1.414`, `import-linter 2.11.0`, `pip-audit 2.9.0`, `pre-commit 4.2.0`, `Docker Compose v2.34.0`). SPDX licence allow-list only (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `MPL-2.0`, `PSF-2.0`, `Public Domain`).
6. **Stop-on-ambiguity rule:** If any requirement or tool conflict blocks completion, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->`, record the blocker in §9.2, and stop.

---

# 1. Phase Goal & Scope Boundary

## 1.1 Objective
Establish the complete Jobgers monorepo scaffolding, local single-bundle Docker Compose & bare-metal dev launcher, `import-linter` / `ruff` / `pyright` / `pip-audit` quality gates, `tools/new-service` hexagonal generator, `.env.example`, and root `AGENTS.md` so all downstream phases run `make check` cleanly from day one.

## 1.2 In-Scope Deliverables
- Root `AGENTS.md` pointing coding agents to `documents/PRD-Tech/jobgers-Tech-PRD.md` and `documents/Phases/jobgers/00-phase-index.md`.
- Root `pyproject.toml` (`uv` workspace, exact pinned dev tools, `ruff`, `pyright` strict, `import-linter` contracts preventing cross-service imports and enforcing `domain → application → ports → adapters → api`).
- `Makefile` with `setup`, `up`, `down`, `dev-local`, `check`, `test`, `lint`, `e2e`, `evals`, `backup`, `restore`, `update`, `new-service`.
- `.env.example` documenting all service ports (`8001–8007`, UI `3000`), `JOBGERS_DATA_DIR`, `AI_PROVIDER`, `AI_MODEL`, `AI_MONTHLY_BUDGET_USD`, `APIFY_*`, `EMAIL_*`, `FEATURE_OUTREACH_ENABLED=false`, `FEATURE_INSIGHTS_ENABLED=false`, plus `.gitignore` (ensuring `.env` and `data/` are gitignored) and `.pre-commit-config.yaml` (secret scanner + `ruff`).
- `infra/docker-compose.yml` (`127.0.0.1`-only port bindings, isolated `./data/<service>` volume mounts, CPU/RAM limits per Tech PRD §4.5, optional `next` profile for `SVC-007`), `infra/bundle-manifest.json`, and base `infra/Dockerfile.python` + `infra/Dockerfile.pack` (Tectonic `0.17.0` layer).
- `tools/new-service` CLI script generating the exact hexagonal service skeleton (Tech PRD §7.7) and `tools/check_licences.py` enforcing the SPDX allow-list (`SEC-008`).

## 1.3 Explicitly Out of Scope (Do Not Build Here)
- Shared Python utilities and `/contracts` schemas — handled in `PH-02` (`02-shared-contracts.md`).
- Any microservice code under `services/*` — handled in `PH-03`..`PH-10`, `PH-16`.
- Frontend React code under `apps/web-ui/` — handled in `PH-11`..`PH-14`, `PH-17`.
- Seed/backup/debug scripts (`tools/seed_dev.py`, `tools/backup.py`, `tools/debug_bundle.py`) — handled in `PH-15`.

---

# 2. Prerequisites & Dependencies

| Upstream Phase | Status Required | Artifacts / Guarantees Needed | Pre-Start Verification Command |
|---|---|---|---|
| None — `PH-01` is the root foundation phase. | N/A | Upstream Tech PRD `documents/PRD-Tech/jobgers-Tech-PRD.md` has `status: ready-for-next-stage` | `grep -E "^status: ready-for-next-stage" documents/PRD-Tech/jobgers-Tech-PRD.md` |

---

# 3. Required Reading & Authoritative References

| Document | Sections / IDs | Why Needed |
|---|---|---|
| `documents/PRD-Tech/jobgers-Tech-PRD.md` | §0.2, §4.5, §5, §6, §7.1–§7.7, §13 (`SEC-001`, `SEC-002`, `SEC-008`), §15, §18, §19 | Exact pinned versions, ports, Docker resource limits, hexagonal rules, `Makefile` targets, and `.env.example` keys |
| `documents/PRD-Non-Tech/jobgers-PRD.md` | `NFR-003`, `NFR-006`, `NFR-008` | Single-user local-only privacy & desktop constraints |

---

# 4. Target File & Directory Structure

## 4.1 Exact File Tree to Create / Modify
```text
/
├── AGENTS.md                        # Operating rules & reading order for coding agents
├── Makefile                         # Standard developer & CI commands (Tech PRD §19)
├── pyproject.toml                   # uv workspace, ruff, pyright strict, import-linter rules
├── .env.example                     # Complete documented config template (no real secrets)
├── .gitignore                       # Ignores .env, data/, __pycache__, .venv, node_modules
├── .pre-commit-config.yaml          # Secret scanner + ruff format/check hooks
├── infra/
│   ├── docker-compose.yml           # Single-bundle 127.0.0.1 services, isolated volumes, limits
│   ├── bundle-manifest.json         # Pinned service versions, ports & event subscriber map
│   ├── Dockerfile.python            # Base Python 3.13.3 + uv slim image for services
│   └── Dockerfile.pack              # Python 3.13.3 + Tectonic 0.17.0 cached TeX bundle image
└── tools/
    ├── new-service                  # Executable Python script generating §7.7 service skeleton
    └── check_licences.py            # SPDX licence allow-list verifier (SEC-008)
```

## 4.2 Layering, Dependency & Path Rules
- **Allowed paths (`owns_paths`):** `AGENTS.md`, `Makefile`, `pyproject.toml`, `.env.example`, `.gitignore`, `.pre-commit-config.yaml`, `infra/`, `tools/new-service`, `tools/check_licences.py`.
- **Forbidden paths (`forbidden_paths`):** `documents/PRD-Non-Tech/`, `documents/PRD-Tech/`, `services/`, `shared/`, `contracts/`, `apps/`.
- **Layering rule (Tech PRD §7.2):** `import-linter` configured in `pyproject.toml` to forbid cross-service imports across `services.*` and forbid `domain` from importing `application`, `adapters`, `api`, `fastapi`, `sqlalchemy`, or `httpx`.
- **Size budget:** ≤ 18 files, ≤ 1,100 LOC.

---

# 5. Detailed Implementation Specification

## 5.1 Core Components & Behaviour
- **`infra/docker-compose.yml` (`INF-001`, `INF-002`, `INF-003`, `DEC-028`, `SEC-001`):**
  - Bind ALL ports strictly to `127.0.0.1` (never `0.0.0.0`): `web-ui` (`127.0.0.1:3000`), `profile` (`8001`), `discovery` (`8002`), `pack` (`8003`), `tracker` (`8004`), `email-sync` (`8005`), `notification` (`8006`), `outreach` (`8007`, Compose `profiles: ["next"]`).
  - Mount ONLY each service's own data subfolder (`${JOBGERS_DATA_DIR:-./data}/<service>:/data/<service>`) and blob subfolder where applicable (`profile`, `pack`).
  - Resource limits: `pack-service` 1.0 CPU / 1 GB RAM; other backend services 0.5 CPU / 256 MB RAM; `web-ui` 0.25 CPU / 128 MB RAM.
  - Health checks polling `/healthz` and `/readyz`.
- **`infra/bundle-manifest.json` (`DEC-030`):** Lists all 7 services (`SVC-001`..`SVC-007`), SemVer `0.1.0`, deterministic localhost URLs, and outbox event subscriber routes (`/internal/events`) for `EVT-001`..`EVT-007`.
- **`tools/new-service` (`§7.7`):** Accepts `<name> <port>`, scaffolds `SPEC.md`, `pyproject.toml`, `domain/`, `application/`, `ports/`, `adapters/`, `api/`, `migrations/`, `tests/{unit,integration,contract,fixtures}` with zero cross-service imports.
- **`Makefile` (`§18`, `§19`):** Implement `setup`, `up`, `down`, `dev-local`, `check`, `test`, `lint`, `e2e`, `evals`, `backup`, `restore`, `update`, `new-service`. `make check` runs `ruff format --check`, `ruff check`, `pyright`, `import-linter`, `pytest`, `pip-audit`, and `tools/check_licences.py` (and frontend checks once `apps/web-ui` exists).

## 5.2 Data Models, Storage & Migrations
N/A — no database or entities owned by this phase.

## 5.3 Contracts, APIs, Events & Ports
N/A — `/contracts` schemas are created in `PH-02`.

## 5.4 Business Rules, State Machines & Edge Cases
| ID | Rule / State Machine / Edge Case | Exact Required Implementation & Worked Example |
|---|---|---|
| `SEC-001` | Localhost-only binding | Every Compose port mapping uses `127.0.0.1:<port>:<port>`; reject `0.0.0.0`. |
| `SEC-002` | Secret protection | `.env` in `.gitignore`; `.pre-commit-config.yaml` blocks committed secrets/keys; `.env.example` contains only safe placeholder values. |
| `SEC-008` | Supply-chain licence gate | `tools/check_licences.py` fails non-zero on any GPL/AGPL or unlisted SPDX licence. |

## 5.5 Security, Config & Observability Controls
- **Security (`SEC-001`, `SEC-002`, `SEC-008`):** `127.0.0.1` binding, `.env` gitignored, pre-commit secret scan, SPDX allow-list checker.
- **Config / `.env.example`:** Include `JOBGERS_DATA_DIR`, `PROFILE_*`, `DISCOVERY_*`, `PACK_*`, `TRACKER_*`, `EMAIL_*`, `NOTIFICATION_*`, `OUTREACH_*`, `AI_PROVIDER=fake` (safe dev default), `AI_MODEL`, `AI_MONTHLY_BUDGET_USD=10.00`, `APIFY_LINKEDIN_ACTOR_ID`, `APIFY_NAUKRI_ACTOR_ID`, `FEATURE_OUTREACH_ENABLED=false`, `FEATURE_INSIGHTS_ENABLED=false`.
- **Observability:** Compose stdout JSON log driver configured; `data/logs/` directory noted in `.gitignore`.

---

# 6. Step-by-Step Execution Plan

- [x] **T-01:** Create `.gitignore`, `.env.example`, `.pre-commit-config.yaml`, and root `AGENTS.md`.
- [x] **T-02:** Create root `pyproject.toml` with pinned tool versions, `ruff`, `pyright` strict, and `import-linter` hexagonal contracts.
- [x] **T-03:** Create `infra/docker-compose.yml`, `infra/bundle-manifest.json`, `infra/Dockerfile.python`, and `infra/Dockerfile.pack` (Tectonic `0.17.0`).
- [x] **T-04:** Implement `tools/new-service`, `tools/check_licences.py`, and root `Makefile`.
- [x] **T-05:** Run all §7.2 verification commands and record evidence in §9.

---

# 7. Verification, Tests & Quality Gates

## 7.1 Required Automated Tests
| Test ID / File | Layer | PRD / Tech IDs Verified | Pass Criteria |
|---|---|---|---|
| `docker compose -f infra/docker-compose.yml config` | Infra | `DEC-028`, `SEC-001`, `INF-001` | Valid Compose v2 YAML; all bindings strictly `127.0.0.1` |
| `python3 tools/check_licences.py` | Security | `DEC-024`, `SEC-008` | Exit 0; blocks GPL/AGPL |
| `python3 tools/new-service --help` | Tooling | `§7.7` | Exit 0; prints usage cleanly |

## 7.2 Mandatory Verification Commands (All Must Exit 0)
```bash
# 1. Lint, format & static type check
uv run ruff format --check tools/
uv run ruff check tools/
uv run pyright tools/

# 2. Docker Compose & manifest validation
docker compose -f infra/docker-compose.yml config --quiet
python3 -c "import json; json.load(open('infra/bundle-manifest.json'))"

# 3. Licence allow-list & Makefile dry-run
python3 tools/check_licences.py
make -n check
```

## 7.3 Phase Completion Contract
- [x] All subtasks `T-01`..`T-05` in §6 are completed and checked `[x]`
- [x] All §7.2 verification commands exit `0`
- [x] Every file created/modified is strictly within `owns_paths`; zero edits in `forbidden_paths`
- [x] Zero unlisted dependencies introduced; `.env.example` documents all config keys with safe defaults
- [x] `infra/docker-compose.yml` binds strictly to `127.0.0.1` with isolated per-service volume mounts

---

# 8. Strict Phase Completion Protocol (How to Mark This Phase Complete)

1. Run every command in **§7.2** and confirm exit code `0`.
2. Tick all boxes in **§6** and **§7.3** as `[x]`.
3. Fill **§9.1 Verification Evidence** with commit hash, exact commands, and file list.
4. Update this file's YAML frontmatter (`status: completed`, `completed_at`, `completed_by`, `evidence_commit`) AND change `<!-- PHASE_STATUS: pending -->` → `<!-- PHASE_STATUS: completed -->`.
5. Update `documents/Phases/jobgers/00-phase-index.md` (`PH-01` row → `completed` + increment `counts.completed_phases`).
6. If blocked, set `status: blocked` + `<!-- PHASE_STATUS: blocked -->` here and in `00-phase-index.md`, record the exact blocker in **§9.2**, and stop.

---

# 9. Phase Completion Evidence Log

## 9.1 Verification Evidence (Filled by Executing Agent on Completion)
- **Completed At:** `2026-12-06T19:07:00+05:30`
- **Completed By:** `phase-exec-team` (Developer + Tester + QC, 12/12 PASS in Round 1)
- **Git Commit / Diff Ref:** `local-verified` (uncommitted working tree on top of `39fb8b8`, ready for user review & commit)
- **Commands Executed & Results:**
  - `uv run ruff format --check tools/` → `exit 0` (`1 file already formatted`)
  - `uv run ruff check tools/` → `exit 0` (`All checks passed!`)
  - `uv run pyright tools/` → `exit 0` (`0 errors, 0 warnings, 0 informations`)
  - `docker compose -f infra/docker-compose.yml config --quiet` → `exit 0` (valid Compose v2 YAML, strict `127.0.0.1` bindings)
  - `python3 -c "import json; json.load(open('infra/bundle-manifest.json'))"` → `exit 0` (valid JSON manifest)
  - `python3 tools/check_licences.py` → `exit 0` (`All installed Python distributions satisfy the Jobgers SPDX licence allow-list.`)
  - `python3 tools/check_licences.py --check-licence GPL-3.0` → `exit 1` (negative test: blocks disallowed GPL licence)
  - `python3 tools/new-service --help` → `exit 0` (clean usage output)
  - `make -n check` → `exit 0` (dry-run verified)
  - `python3 /tmp/jobgers-ph01-verify/test_ph01.py` → `exit 0` (`6 passed, 0 failed`: `SEC-001`, `DEC-030`, `SEC-002`, `SEC-008`, `T-04`, `DEC-024`)
- **Files Created / Modified:**
  - `AGENTS.md` (37 LOC)
  - `Makefile` (60 LOC)
  - `pyproject.toml` (134 LOC)
  - `uv.lock` (user-approved lockfile generated via `uv sync` with CPython `3.13.3`)
  - `.env.example` (61 LOC)
  - `.gitignore` (38 LOC)
  - `.pre-commit-config.yaml` (32 LOC)
  - `infra/docker-compose.yml` (189 LOC)
  - `infra/bundle-manifest.json` (97 LOC)
  - `infra/Dockerfile.python` (34 LOC)
  - `infra/Dockerfile.pack` (60 LOC)
  - `tools/new-service` (144 LOC, executable)
  - `tools/check_licences.py` (208 LOC, stdlib-only)

## 9.2 Blockers / Handoff Notes for Next Phase
- **Blockers:** None
- **Notes for Downstream Phases:**
  - Confirm `uv` workspace root (`shared/*`, `services/*`) and `import-linter` contract names before `PH-02` adds `shared/` and `contracts/`.
  - `uv.lock` was generated using local `uv 0.13.5` with Python `3.13.3` and all exact Tech PRD §6 dev tool pins (`ruff==0.16.0`, `pyright==1.1.414`, `import-linter==2.11.0`, `pip-audit==2.9.0`, `pre-commit==4.2.0`, `pytest==9.2.0`, `pytest-asyncio==1.5.0`).
  - `infra/Dockerfile.python` runs `uvicorn services.${SERVICE_NAME}.main:app`; when `PH-10` implements `email-sync`, normalize hyphens to underscores (e.g., `SERVICE_MODULE=email_sync`).
  - `tools/new-service` emits `[tool.hatch.build.targets.wheel] packages = ["{pkg_name}"]` while scaffolding layers directly inside `services/<name>/`; `PH-03+` should align wheel package paths if building service wheels with Hatchling.
