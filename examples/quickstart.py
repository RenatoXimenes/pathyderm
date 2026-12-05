"""Minimal Pathyderm example: ingest sample docs and ask a multi-hop question.

Prerequisites: the API running locally (make start-api) with a database and
at least one LLM provider configured. See docs/getting-started.md.

Usage:
    uv run python examples/quickstart.py
"""

import glob
import json
import os
import time

import requests

BASE = os.environ.get("PATHYDERM_API", "http://localhost:8000")
USERNAME = os.environ.get("PATHYDERM_DEMO_USER", "demo")
PASSWORD = os.environ.get("PATHYDERM_DEMO_PASSWORD", "demo-password")


def wait_until_processed(doc_id: int, headers: dict, timeout_s: int = 300) -> str:
    """Poll GET /documents/{id}/status until ingestion finishes."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        r = requests.get(f"{BASE}/documents/{doc_id}/status", headers=headers, timeout=30)
        r.raise_for_status()
        status = r.json().get("status")
        if status in ("completed", "failed"):
            return status
        time.sleep(2)
    raise TimeoutError(f"document {doc_id} still processing after {timeout_s}s")


def main() -> None:
    # 1) Register (ignore "already exists") and log in.
    requests.post(
        f"{BASE}/register",
        json={"username": USERNAME, "password": PASSWORD, "email": "demo@example.com"},
        timeout=30,
    )
    token_resp = requests.post(
        f"{BASE}/token",
        data={"username": USERNAME, "password": PASSWORD},
        timeout=30,
    )
    token_resp.raise_for_status()
    headers = {"Authorization": f"Bearer {token_resp.json()['access_token']}"}

    # 2) Upload the sample documents and wait for ingestion to finish.
    for path in sorted(glob.glob("examples/sample_docs/*.md")):
        with open(path, "rb") as fh:
            r = requests.post(
                f"{BASE}/documents/upload", files={"file": fh}, headers=headers, timeout=120
            )
        r.raise_for_status()
        doc_id = r.json()["id"]
        status = wait_until_processed(doc_id, headers)
        print(f"uploaded {path}: id={doc_id} status={status}")

    # 3) Ask a multi-hop question: Project Atlas -> led by Elena Rocha -> reports to Ana Souza.
    #    The chat endpoint streams NDJSON events ({"type": "token", "content": ...}).
    thread_resp = requests.post(
        f"{BASE}/chats/threads", json={"title": "Example"}, headers=headers, timeout=30
    )
    thread_resp.raise_for_status()
    thread = thread_resp.json()
    thread_uuid = thread.get("uuid") or thread.get("id")
    with requests.post(
        f"{BASE}/chats/chat/{thread_uuid}",
        json={"message": "Who does the lead of Project Atlas report to?"},
        headers=headers,
        timeout=300,
        stream=True,
    ) as resp:
        resp.raise_for_status()
        answer_parts = []
        for line in resp.iter_lines(decode_unicode=True):
            if not line:
                continue
            event = json.loads(line)
            if event.get("type") == "token":
                answer_parts.append(event.get("content", ""))
            elif event.get("type") == "error":
                raise RuntimeError(event.get("content", "unknown error"))
        print("".join(answer_parts))


if __name__ == "__main__":
    main()
