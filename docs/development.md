# Development

Follow the [source setup](getting-started.md#run-the-api-and-frontend-from-source), then install the development tools
with `make dev`. Run `make pre-commit` to install the repository hooks.

## Commands

| Command | What it does |
|---|---|
| `make test` | Run the provider-free unit suite |
| `make test-integration` | Exercise the migrated PostgreSQL schema and KG stores |
| `make test-e2e` | Exercise registration, login, and folders through the API |
| `make lint` | Run Ruff's static checks |
| `make fmt` | Format Python files and apply Ruff fixes |
| `make typecheck` | Run Pyright |
| `make import-check` | Report existing architectural dependency violations |
| `make start-api` / `make start-ui` | Run the API and UI in separate terminals |
| `make benchmark` | Run the public QA benchmark |
| `make db-revision msg="describe the change"` | Generate a migration from the models |

For the integration and end-to-end suites, point `DATABASE_URL` at a
development or test database that has been migrated with `make db-upgrade`.
See the [test layout](../tests/README.md) and the [benchmark guide](../benchmark/README.md).

## Conventions

- Route new LLM calls through the dispatcher and keep provider selection explicit.
- Manage schema changes through [Alembic](operations.md#migrations).
- Keep credentials in local environment files or a secret store. Use synthetic
  test fixtures and placeholder credentials.
- See the [contribution guide](../CONTRIBUTING.md) for pull requests.
