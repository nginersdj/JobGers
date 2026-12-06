.PHONY: setup up down dev-local check test lint e2e evals backup restore update new-service

COMPOSE_FILE := infra/docker-compose.yml
UV := uv
PYTHON := python3

setup:
	@if [ ! -f .env ]; then cp .env.example .env && chmod 600 .env && echo "Created .env from .env.example (chmod 600)"; fi
	$(UV) sync --frozen
	@if [ -d .git ] && command -v pre-commit >/dev/null 2>&1; then $(UV) run pre-commit install; fi
	@if [ -f apps/web-ui/package.json ]; then cd apps/web-ui && pnpm install --frozen-lockfile; fi

up:
	docker compose -f $(COMPOSE_FILE) up -d

down:
	docker compose -f $(COMPOSE_FILE) down

dev-local:
	@echo "Starting Jobgers local bare-metal dev environment (127.0.0.1)..."
	@if [ -f tools/dev_local.py ]; then $(UV) run python tools/dev_local.py; else echo "No services scaffolded yet; run after PH-03."; fi

lint:
	$(UV) run ruff format --check tools/ $$(for d in services shared contracts tests; do [ -d "$$d" ] && echo "$$d"; done)
	$(UV) run ruff check tools/ $$(for d in services shared contracts tests; do [ -d "$$d" ] && echo "$$d"; done)
	$(UV) run pyright tools/ $$(for d in services shared contracts; do [ -d "$$d" ] && echo "$$d"; done)
	@if [ -d services ]; then $(UV) run lint-imports; fi
	@if [ -f apps/web-ui/package.json ]; then cd apps/web-ui && pnpm lint && pnpm typecheck; fi

test:
	@if [ -d tests ] || [ -d services ] || [ -d shared ] || [ -d contracts ]; then $(UV) run pytest; else echo "No test suites present yet."; fi
	@if [ -f apps/web-ui/package.json ]; then cd apps/web-ui && pnpm test; fi

check: lint test
	$(UV) run pip-audit
	$(UV) run python tools/check_licences.py
	@if [ -f apps/web-ui/package.json ]; then cd apps/web-ui && pnpm audit --audit-level=high; fi

e2e:
	@if [ -f apps/web-ui/package.json ]; then cd apps/web-ui && pnpm test:e2e; else echo "apps/web-ui not present yet; E2E runs from PH-14+."; fi

evals:
	@if [ -d evals ]; then $(UV) run python -m evals.runner; else echo "evals/ not present yet; AI evals run from PH-15+."; fi

backup:
	@if [ -f tools/backup.py ]; then $(UV) run python tools/backup.py backup; else echo "tools/backup.py not present yet; added in PH-15."; fi

restore:
	@if [ -z "$(FILE)" ]; then echo "Usage: make restore FILE=data/backups/<backup>.zip" >&2; exit 1; fi
	@if [ -f tools/backup.py ]; then $(UV) run python tools/backup.py restore "$(FILE)"; else echo "tools/backup.py not present yet; added in PH-15."; fi

update:
	@if [ -f tools/backup.py ]; then $(UV) run python tools/backup.py backup; fi
	git pull --ff-only
	docker compose -f $(COMPOSE_FILE) build
	docker compose -f $(COMPOSE_FILE) up -d

new-service:
	@if [ -z "$(NAME)" ] || [ -z "$(PORT)" ]; then echo "Usage: make new-service NAME=<service-name> PORT=<port>" >&2; exit 1; fi
	$(PYTHON) tools/new-service "$(NAME)" "$(PORT)"
