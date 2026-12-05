.PHONY: db-init help install dev test test-unit test-integration test-e2e lint fmt typecheck import-check pre-commit clean db-upgrade db-downgrade db-revision api ui start stop start-api start-ui benchmark

# ----------------------------------------------------------------------------
# Default
# ----------------------------------------------------------------------------
help:
	@echo "Pathyderm — Makefile"
	@echo ""
	@echo "Setup:"
	@echo "  install              install runtime deps via uv"
	@echo "  dev                  install dev deps (lint/test/types/pre-commit)"
	@echo "  pre-commit           install pre-commit hooks"
	@echo ""
	@echo "Quality:"
	@echo "  lint                 ruff check"
	@echo "  fmt                  ruff format"
	@echo "  typecheck            pyright"
	@echo "  import-check         import-linter (architectural dependency rules)"
	@echo "  test                 pytest tests/unit"
	@echo "  test-integration     pytest tests/integration (requires PostgreSQL with pgvector)"
	@echo "  test-e2e             pytest tests/e2e"
	@echo ""
	@echo "Database:"
	@echo "  db-init              start local PostgreSQL and apply Alembic migrations"
	@echo "  db-upgrade           alembic upgrade head"
	@echo "  db-downgrade         alembic downgrade -1"
	@echo "  db-revision msg='X'  alembic revision -m \"X\" --autogenerate"
	@echo ""
	@echo "Run:"
	@echo "  start                start API + UI (orchestrator)"
	@echo "  stop                 stop services started by make start"
	@echo "  start-api            start FastAPI dev server (port 8000)"
	@echo "  start-ui             start React dev server (port 3000)"
	@echo "  api                  alias of start-api"
	@echo "  ui                   alias of start-ui"
	@echo "  benchmark            run benchmark suite"
	@echo ""
	@echo "Cleanup:"
	@echo "  clean                remove caches, build artifacts"

# ----------------------------------------------------------------------------
# Setup
# ----------------------------------------------------------------------------
install:
	uv sync --locked

dev:
	uv sync --locked --extra dev

pre-commit: dev
	uv run --locked --extra dev pre-commit install

# ----------------------------------------------------------------------------
# Quality
# ----------------------------------------------------------------------------
lint:
	uv run --locked --extra dev ruff check src tests

fmt:
	uv run --locked --extra dev ruff format src tests
	uv run --locked --extra dev ruff check --fix src tests

typecheck:
	uv run --locked --extra dev pyright

import-check:
	uv run --locked --extra dev lint-imports

test test-unit:
	uv run --locked --extra dev pytest tests/unit -v

test-integration:
	uv run --locked --extra dev pytest tests/integration -v

test-e2e:
	uv run --locked --extra dev pytest tests/e2e -v

# ----------------------------------------------------------------------------
# Database
# ----------------------------------------------------------------------------
db-init:
	docker compose up -d --wait postgres
	$(MAKE) db-upgrade

db-upgrade:
	uv run --locked alembic -c db/alembic.ini upgrade head

db-downgrade:
	uv run --locked alembic -c db/alembic.ini downgrade -1

db-revision:
	@if [ -z "$(msg)" ]; then echo "Use: make db-revision msg='describe the migration'"; exit 1; fi
	uv run --locked alembic -c db/alembic.ini revision --autogenerate -m "$(msg)"

# ----------------------------------------------------------------------------
# Run — scripts/commands/. Wrappers Makefile = public API.
# ----------------------------------------------------------------------------
start:
	./scripts/commands/start.sh

stop:
	./scripts/commands/stop.sh

start-api:
	./scripts/commands/start-api.sh

start-ui:
	./scripts/commands/start-ui.sh

# Command aliases
api: start-api
ui: start-ui

# ----------------------------------------------------------------------------
# Benchmark
# ----------------------------------------------------------------------------
BENCHMARK_ARGS ?= --dataset hotpotqa --limit 20 --conditions retrieved_only

benchmark:
	uv run --locked --extra benchmark python scripts/benchmark/run_public_benchmark.py $(BENCHMARK_ARGS)

# ----------------------------------------------------------------------------
# Cleanup
# ----------------------------------------------------------------------------
clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache -exec rm -rf {} + 2>/dev/null || true
	rm -rf build dist *.egg-info src/*.egg-info
