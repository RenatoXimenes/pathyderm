"""
Exception sorter for friendly error messages in the chat stream.

The stream generator (routes.py) captures various exceptions (RetryError of tenacity
involving RateLimitError, APIConnectionError, TimeoutError, etc.) and propagates them
via `str(e)` to the frontend. Gross result appears in the UI as:

    "RetryError[<Future at 0x7673e34ed610 state=finished raised RateLimitError>]"

This module translates these exceptions into end-user actionable messages.
Philosophy: describe the problem, suggest action, without technical jargon.
"""

from __future__ import annotations

import contextlib


def classify_error_message(exc: Exception) -> str:
    """Return a user-facing explanation of a provider error."""
    err_str = str(exc).lower()
    err_type = type(exc).__name__

    # tenacity.RetryError — unwrap to classify the internal exception
    if err_type == "RetryError":
        last_exc = None
        with contextlib.suppress(Exception):
            last_exc = exc.last_attempt.exception()  # type: ignore[attr-defined]
        if last_exc is not None:
            inner_msg = classify_error_message(last_exc)
            return f"{inner_msg} (the request failed after several attempts)"

    # Rate limit (429)
    if "ratelimit" in err_type.lower() or "429" in err_str or "model busy" in err_str:
        if "model busy" in err_str:
            return (
                'The model provider is temporarily overloaded ("Model busy"). '
                "Wait 30–60 seconds and try again."  # noqa: RUF001 - typographic dash in user-facing text
            )
        if "quota" in err_str or "insufficient" in err_str or "billing" in err_str:
            return (
                "Your provider account has reached its usage limit. "
                "Check your subscription or available credits."
            )
        return "The provider's request limit was exceeded (429). Wait a few seconds and try again."

    # Timeout
    if "timeout" in err_type.lower() or "timed out" in err_str or "timeout" in err_str:
        return (
            "The model provider did not respond in time. "
            "Try a simpler question or try again in a moment."
        )

    # Connection
    if "connection" in err_type.lower() or "connection" in err_str or "unreachable" in err_str:
        return (
            "Could not connect to the model provider. Check your network "
            "connection and the endpoint configured in Settings."
        )

    # Auth
    if "401" in err_str or "unauthorized" in err_str or ("invalid" in err_str and "key" in err_str):
        return "The API key is invalid or expired. Update it in the provider settings."

    # Context overflow
    if "context" in err_str and ("length" in err_str or "limit" in err_str or "exceed" in err_str):
        return (
            "The conversation exceeds the model's context limit. "
            "Start a new thread or select a model with a larger context window."
        )

    # Limit the length of unclassified error messages.
    clean = str(exc).strip()
    if len(clean) > 300:
        clean = clean[:300] + "…"
    return f"Unexpected generation error: {clean}"
