# Tests

| Directory | Run from the repository root | Dependencies |
|---|---|---|
| `unit/` | `make test` | Python and development dependencies |
| `integration/` | `make test-integration` | PostgreSQL with pgvector at Alembic head |
| `e2e/` | `make test-e2e` | PostgreSQL with pgvector at Alembic head |
| `manual/` | Run the relevant file individually | Varies by diagnostic |

Install the development dependencies with `make dev`. Bare `pytest` runs
the unit suite. The database suites use `DATABASE_URL` and exercise a migrated
test database. The end-to-end tests start the API in-process.

The manual directory contains exploratory checks and dataset-driven examples
from earlier development. Some require a running API, provider credentials,
local fixtures, or a database with seeded records. The citation runner uses
synthetic documents and can be run from the root with
`uv run --locked --extra dev python -m tests.manual.citation.test_runner`.
