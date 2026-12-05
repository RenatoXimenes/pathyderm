# API

The API is a FastAPI application. The authoritative, always-current reference
is the OpenAPI schema served at `/docs` (Swagger UI) and `/openapi.json` when
the API is running.

## Main endpoint groups

| Prefix | Purpose |
|---|---|
| `/register`, `/token`, `/users/me` | Local account registration and JWT login |
| `/auth/google/*` | Google OAuth login (only when `ENABLE_GOOGLE_AUTH=true`) |
| `/auth/gemini/*` | Gemini CLI OAuth flow |
| `/auth/oauth/*` | Generic OAuth helpers |
| `/documents/`, `/documents/upload` | Upload, list, search, reprocess, and inspect documents |
| `/chats/threads`, `/chats/chat/{thread_uuid}` | Chat threads and question answering |
| `/chats` | Chat history |
| `/folders` | Document folders / namespaces |
| `/knowledge-graph` | Knowledge graph inspection |
| `/drive` | Google Drive file import (read-only) |
| `/prompts` | Prompt templates |
| `/forms` | Structured form extraction |
| `/users` | User management |
| `/admin` | Administration |
| `/api/audit/usage`, `/api/audit/llm-calls` | Usage and per-call LLM audit data |

## Authentication

Most endpoints require a JWT bearer token obtained from `POST /token`.
Google OAuth is optional and disabled by default (see
[configuration](configuration.md)).

## Streaming

`POST /chats/chat/{thread_uuid}` streams newline-delimited JSON. Citation payloads include document,
page, and line references that the UI resolves through
`GET /documents/citation-content` and `GET /chats/citation-content/{chat_id}/{citation_index}`.
