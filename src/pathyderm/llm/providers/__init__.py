"""
Providers — concrete adapters for providing LLM.

Each provider has a `<provider>_client.py` file that exposes:
- `get_client()`: singleton/cached client
- `call(client, model, request) -> LLMResponse`: synchronous
- `stream(client, model, request) -> AsyncIterator`: streaming

Concrete implementations live in PR 10.
"""
