# Configuration

Pathyderm is configured through environment variables. Copy `.env.example` to
`.env` and adjust. Never commit a real `.env`.

## Core

| Variable | Description | Default |
|---|---|---|
| `PATHYDERM_ENV` | Environment name (`dev`, `test`, or `prod`) | `dev` |
| `PATHYDERM_DEBUG` | Debug mode | `false` |
| `DATABASE_URL` | PostgreSQL URL for host-side tools and API (`postgresql+psycopg://`) | Required. The example points to `localhost:55432`. |
| `COMPOSE_DATABASE_URL` | Override the API container connection URL, for example with percent-encoded credentials | Derived from `POSTGRES_*` values, using `postgres:5432` |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | Credentials and database name used when the Compose database volume is initialized | `pathyderm` / local development placeholder / `pathyderm_dev` |
| `POSTGRES_PORT` / `UI_PORT` | Host ports published by Compose for PostgreSQL and the built UI | `55432` / `3000` |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` / `DB_ECHO` | SQLAlchemy pool settings | `10` / `20` / `false` |
| `API_HOST` / `API_PORT` | Host-run API bind address and port. Compose uses `API_PORT` as the published port. | `0.0.0.0` / `8000` |
| `API_CORS_ORIGINS` | JSON list used by typed settings. The FastAPI app currently uses its built-in localhost origins. | `["http://localhost:3000"]` |
| `REACT_APP_API_URL` | API base URL for the npm development UI | `http://localhost:8000` |

The Compose UI uses a same-origin API proxy. When changing `POSTGRES_*`, keep
the separate host `DATABASE_URL` in sync if you use host-side commands. The
database initialization settings apply when the volume is empty.

## Auth

| Variable | Description | Default |
|---|---|---|
| `SECRET_KEY` | JWT signing key used by the HTTP API | dev placeholder |
| `JWT_SECRET` | Signing key field required by typed settings | — |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Lifetime of HTTP API access tokens | `20160` |
| `JWT_ALGORITHM` / `JWT_EXPIRE_HOURS` | Values exposed by typed settings | `HS256` / `24` |
| `ENABLE_GOOGLE_AUTH` | Enable Google OAuth login routes | `false` |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Google OAuth credentials | — |
| `GOOGLE_REDIRECT_URI` | OAuth callback URL. Compose builds the default from `API_PORT`. | `http://localhost:8000/auth/google/callback` |
| `FRONTEND_URL` | OAuth return origin. Compose builds the default from `UI_PORT`. | `http://localhost:3000` |
| `ALLOWED_GOOGLE_EMAILS` | Optional comma-separated allowlist for Google login | empty = any |
| `GEMINI_CLIENT_ID` / `GEMINI_CLIENT_SECRET` | Gemini CLI OAuth credentials (optional) | — |

Google OAuth is **disabled by default**. When `ENABLE_GOOGLE_AUTH` has a value other than
`true`, `1`, or `yes`, the `/auth/google/*` routes return `404`. The requested Google scope is
`drive.readonly` (the app only reads/exports Drive files by ID).

## LLM providers and models

| Variable | Description |
|---|---|
| `OPENAI_API_KEY`, `GEMINI_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY` | Keys for the providers selected for ingestion and chat. The sample models use OpenAI. |
| `CUSTOM_API_KEY` / `CUSTOM_API_BASE` | Any OpenAI-compatible endpoint (Ollama, vLLM, ...) |
| `PATHYDERM_MODEL_SYNTHESIS` | Answer synthesis model (`provider:model`) |
| `PATHYDERM_MODEL_RERANK_JUDGE` | Reranking judge model |
| `PATHYDERM_MODEL_KEYWORD_EXTRACTION` | Keyword extraction model |
| `PATHYDERM_MODEL_QUERY_REWRITE` | Query rewriting model |
| `PATHYDERM_MODEL_AGENT_PLANNER` | Agent planner model |
| `PATHYDERM_MODEL_FACT_EXTRACTION` | Fact-triple extraction model |
| `PATHYDERM_MODEL_CITATION_VALIDATOR` | Citation validation model |
| `PATHYDERM_MODEL_ENTITY_RESOLUTION` | Entity resolution model |
| `PATHYDERM_EMBEDDING_MODEL` / `PATHYDERM_EMBEDDING_DIM` | Embedding model and dimension |

For document ingestion and chat, save provider credentials and model selections
in the web UI's account settings. The per-user settings in the database
(`user_settings` and its `advanced_config` field) can override model defaults
for individual roles.

## Retrieval and generation

| Variable | Description | Default |
|---|---|---|
| `PATHYDERM_DEFAULT_CHAT_CHUNKS` | Chunks per chat answer | `10` |
| `PATHYDERM_RERANK_POOL_K` | Rerank candidate pool size | `30` |
| `PATHYDERM_BM25_ENABLED` | Lexical (BM25) search | `true` |
| `PATHYDERM_GRAPH_ENABLED` | Graph path retrieval | `true` |
| `PATHYDERM_FACT_TRIPLES_ENABLED` | Fact-triple extraction at ingestion | `false` |
| `PATHYDERM_FACT_TRIPLES_TOP_K` | Triples kept per chunk | `20` |
| `PATHYDERM_USE_EXTRACTIVE_SYNTHESIS` | Extractive synthesis mode | `true` |
| `PATHYDERM_LLM_CONCURRENCY` / `PATHYDERM_EMBED_CONCURRENCY` | Concurrency limits | `8` / `8` |

## Audit

| Variable | Description | Default |
|---|---|---|
| `PATHYDERM_AUDIT_ENABLED` | Record LLM calls (role, model, tokens, latency, cost) | `true` |
| `PATHYDERM_AUDIT_LOG_RAW_PROMPTS` | Log raw prompts — **dev only, never in production** | `false` |
