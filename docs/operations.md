# Operations

Running, migrating, backing up, and evaluating Pathyderm deployments.

## Deployment

For local development, follow the [quickstart](getting-started.md). Docker
Compose starts PostgreSQL, the API, and the built UI. The API entrypoint runs
Alembic before Uvicorn. The Compose file publishes loopback ports and provides
local development database credentials.

For a deployment using a managed PostgreSQL server, configure its connection
and the application's secrets using the [configuration reference](configuration.md).
For a source installation, back up an existing database, run `make db-upgrade`
with the migration role, then start the API. For multiple API replicas, run
the migration once in a deployment job and start Uvicorn separately from
the Compose migration entrypoint. Use the [migration runbook](#migrations)
to adopt Alembic on an older installation and the [backup and restore runbook](#backup-and-restore)
to prepare for recovery.

## Migrations

Alembic owns the Pathyderm schema. It uses `DATABASE_URL` from the shell or
the repository's `.env`, with the same psycopg 3 driver as the API.

### New databases

With the full Compose stack, the API entrypoint upgrades the schema before
starting Uvicorn. When running the API on the host, copy `.env.example` to
`.env` in the repository root and run:

```bash
make db-init
```

This starts only PostgreSQL and runs Alembic on the host. For a PostgreSQL server you already manage,
set `DATABASE_URL` and run `make db-upgrade`. The initial migration creates
the application, knowledge graph, agent state, and audit tables. The database
must have pgvector 0.7 or later available. The migration role needs permission
to create the `vector` and `pg_trgm` extensions if they are missing.

### Databases from earlier releases

Back up the database and work on a restored copy first. The initial revision,
`pathyderm_initial`, replaces the old revisions `0000` and `0001`. An existing
database may have only part of the schema or differences from the old SQL
dumps. Create a separate empty database at the new head, compare its schema
with the restored copy, and apply any required changes to the copy with
reviewed SQL. Once the schemas match, including extensions, constraints, and
indexes, record the new revision and check for model drift:

```bash
uv run --locked alembic -c db/alembic.ini stamp --purge pathyderm_initial
uv run --locked alembic -c db/alembic.ini check
```

Stamping updates the revision record. Back up the live database and repeat
the reviewed steps there only after verifying data and application behavior
on the copy.

### Changing the schema

1. Update the corresponding module in `src/pathyderm/db/models/`. Import new
   modules in its `__init__.py` so Alembic sees their tables.
2. Run `make db-revision msg="describe the schema change"` and review both
   directions. Update HNSW expression indexes explicitly in the migration.
3. Run `make db-upgrade` and
   `uv run --locked alembic -c db/alembic.ini check` on a development database.
4. On a disposable database, test `make db-downgrade` followed by
   `make db-upgrade`. Downgrading the initial revision drops its tables and
   their data. PostgreSQL extensions remain installed.

Preview the initial migration with
`uv run --locked alembic -c db/alembic.ini upgrade head --sql`.
See [backup and restore](#backup-and-restore) before migrating a database with data.

## Backup and restore

Run these examples from the repository root with the [local PostgreSQL service](getting-started.md)
running. Store backups outside Git. Use the same major PostgreSQL version for
backup and restore.

### Back up

```bash
docker compose exec -T postgres sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > pathyderm.dump
```

To compare schemas, run the same command with `--schema-only` in place of
`--format=custom` and write the output to a separate file.

### Restore into a fresh database

```bash
docker compose exec -T postgres sh -c 'createdb -U "$POSTGRES_USER" pathyderm_restore'
docker compose exec -T postgres sh -c \
  'pg_restore -U "$POSTGRES_USER" -d pathyderm_restore --no-owner --exit-on-error' < pathyderm.dump
docker compose exec -T postgres sh -c \
  'psql -U "$POSTGRES_USER" -d pathyderm_restore -c "\dt"'
```

Verify row counts and test the API against the restored database before
using its data. See the [migration procedure](#migrations) when restoring
a backup from an earlier release.

## Model isolation experiments

Use a controlled experiment to separate changes in language model quality
from changes in retrieval or indexing. Earlier exploratory runs changed
several factors together, including the model, indexing, and evaluator.

### Experiment matrix

| | Baseline retrieval | Candidate retrieval |
|---|---|---|
| Baseline model | A | C |
| Candidate model | B | D |

- **B − A** estimates the model effect with baseline retrieval.
- **C − A** estimates the architecture effect with the baseline model.
- **D − B** estimates the architecture effect with the candidate model.
- **D − C** estimates the model effect with candidate retrieval.

Run all four cells with the same corpus and question set, scorer, ingestion
inputs, and evaluation configuration. Prepare a separate database or folder
for each required index layout. Use the same evaluator revision for all
runs, and rerun earlier baselines when evaluator bugs or configuration
differences make their scores incomparable.

### Run and record

For a local document collection, inspect the available runner options from
the repository root:

~~~bash
uv run --locked python scripts/benchmark/run_local_qa.py --help
~~~

Record the commit, database snapshot or corpus identity, index settings,
provider and model IDs, evaluator version, and the report for each cell.
Review errors and timeouts separately from answer quality. If only two cells
are affordable, hold the model fixed and compare A with C first.

For public datasets and reproducible commands, see the [benchmark guide](../benchmark/README.md).
