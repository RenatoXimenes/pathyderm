# Contributing to Pathyderm

Thanks for considering a contribution! This document covers setup,
conventions, and the PR workflow.

## Local setup

```bash
git clone https://github.com/RenatoXimenes/pathyderm.git
cd pathyderm
make dev            # creates .venv, installs deps + dev tools
make pre-commit     # installs git hooks (ruff + gitleaks)
cp .env.example .env
# edit .env — see docs/configuration.md
make db-init        # start local PostgreSQL and apply migrations
make start-api      # API on :8000
make start-ui       # UI on :3000 (in another terminal)
```

## Conventions

- No silent provider fallbacks in the LLM dispatcher.
- Database schema changes only via Alembic migrations.
- Never commit secrets. Use `.env` locally; fixtures must use fake values.
- Tests and examples must use synthetic data only (no real people/documents).

## Pull requests

1. Open an issue first for non-trivial changes.
2. Keep PRs focused and include tests for behavior changes.
3. Run `make lint`, `make typecheck`, and `make test`. Fix new failures.
4. Describe *why* the change is needed, not just *what* changed.

Good first issues are tagged `good first issue`. By participating you agree to
the [Code of Conduct](.github/CODE_OF_CONDUCT.md).
