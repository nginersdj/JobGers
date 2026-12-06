# Jobgers — Coding Agent Operating Rules

> **Authoritative Architecture:** [`documents/PRD-Tech/jobgers-Tech-PRD.md`](documents/PRD-Tech/jobgers-Tech-PRD.md)
> **Phase Execution Index:** [`documents/Phases/jobgers/00-phase-index.md`](documents/Phases/jobgers/00-phase-index.md)

## 1. Mandatory Reading Order
Before writing any code, read in this exact order:
1. This file (`AGENTS.md`).
2. Your assigned phase PRD under `documents/Phases/jobgers/NN-*.md` (§0–§9).
3. `documents/PRD-Tech/jobgers-Tech-PRD.md`: §2 (Decision Register), §4 (Service Decomposition & Topology), §6 (Pinned Stack), §7 (Code Architecture), and the target service's §8 spec, §9 data, §10 flows, §11 contracts, §12 ports, and §17.3 completion contract.
4. The target service's `services/<name>/SPEC.md` and relevant `/contracts` schemas.

## 2. Hard Operating Rules (Tech PRD §0.2)
- **Zero unlisted dependencies:** Use only exact pinned libraries/versions from Tech PRD §6 (`SPDX` allow-list only: `MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, `MPL-2.0`, `PSF-2.0`, `Public Domain`). Never introduce a new library without an ADR.
- **Strict service isolation:** Never import another service's internals (`services/*`), and never read another service's SQLite database. Communicate exclusively via local HTTP/REST (`/contracts`) or Transactional Outbox events (`/internal/events`).
- **Hexagonal layering (`import-linter` enforced):**
  - `domain/` imports nothing from `application/`, `adapters/`, `api/`, `fastapi`, `sqlalchemy`, or `httpx`.
  - `application/` imports `domain/` and `ports/` only.
  - `adapters/` implements `ports/`; only the service composition root (`main.py`) wires concrete adapters.
- **Security & privacy invariants (`SEC-001`–`SEC-008`):**
  - Bind all local services strictly to `127.0.0.1` (never `0.0.0.0` on host ports).
  - Never commit `.env` or real credentials; read secrets exclusively via `PORT-007 SecretStore`.
  - Never log PII or secrets (`api_key`, `password`, `token`, `email_body`, `resume_text`).
  - Email access is strictly read-only (`SEC-004`); zero auto-apply or auto-send (`BR-007`).
- **Stop on ambiguity or conflict:** When the Tech PRD and code disagree, the Tech PRD wins. If a requirement is ambiguous or a pinned dependency fails, stop and escalate (`Q-T…`) instead of guessing.

## 3. Quality Gates & Standard Commands
Run `make check` before finishing any task. It enforces:
- `ruff format --check`, `ruff check`, `pyright` (strict), `import-linter`
- `pytest` (≥ 85% coverage on `domain/` and `application/`)
- `pip-audit` and `tools/check_licences.py` (SPDX allow-list)
- Frontend `eslint`, `tsc --noEmit`, `dependency-cruiser`, and `pnpm audit` (once `apps/web-ui` exists)

Scaffold new services exclusively with:
```bash
make new-service NAME=<service-name> PORT=<port>
```
