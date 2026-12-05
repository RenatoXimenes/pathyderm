# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- `.gitignore` no longer excludes `src/pathyderm/lib/` (anchored `/lib/`).
- `pyproject.toml`: runtime dependencies moved from `[project.urls]` to
  `[project]`; added `psycopg[binary]` (the code uses the
  `postgresql+psycopg` dialect).
- CI: smoke test imports the real entry points; frontend job points at
  `src/pathyderm/ui`; integration job uses `db/alembic.ini` and `tests/db`.
- `examples/quickstart.py` uses the real routes (`/documents/upload`,
  `/chats/threads`, `/chats/chat/{id}`), polls ingestion status, and parses
  the NDJSON chat stream.
- UI and launcher scripts now default to the backend port 8000.
- The API refuses to start with the placeholder JWT secret when
  `PATHYDERM_ENV=prod`.
- `assets/examples/` now ships synthetic Acme sample documents.

### Added
- Public open-source release preparation: documentation set
  (`docs/getting-started.md`, `docs/configuration.md`, `docs/api.md`,
  `docs/development.md`), runnable example under `examples/`, and a
  `gitleaks` secret-scanning workflow.

### Changed
- Google OAuth is now opt-in (`ENABLE_GOOGLE_AUTH=false` by default) and
  requests the read-only Drive scope (`drive.readonly`).
- All credentials are read from environment variables; test fixtures use
  obviously fake placeholder values.

### Removed
- System Map page and `/api/system-map/status` endpoint.

## [0.2.0] - 2026-05-14

### Added
- Path-based GraphRAG pipeline with citation-grounded generation.
- Multi-provider LLM dispatcher with per-call audit.
- FastAPI backend + React UI, Postgres/pgvector storage, Alembic migrations.
