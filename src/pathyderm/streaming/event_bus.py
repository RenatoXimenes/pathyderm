"""
Agent Event Bus — Simple agent lifecycle hooks system.

Inspirado no Claude Code: "Hooks let you attach automation to Claude Code's tool
lifecycle. When Claude reads a file, runs a bash command, or finishes a response,
your configured hooks execute automatically."

Allows you to register callbacks for key events of the age loop:
pre_tool_use, post_tool_use, pre_submit, post_submit, session_start, session_end.
"""

import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable

agent_logger = logging.getLogger("pathrag_agent")


class AgentEventBus:
    """Simple event bus for the agile loop.

    Uso:
        bus = AgentEventBus()
        bus.register("post_tool_use", my_callback)
        bus.emit("post_tool_use", {"tool_name": "pathrag_search", "duration": 1.5})
    """

    # Eventos suportados
    EVENTS = frozenset(
        {
            "pre_tool_use",  # Before performing a tool
            "post_tool_use",  # After running a tool (with result)
            "pre_submit",  # Before delivering the final answer
            "post_submit",  # After delivering the answer
            "session_start",  # Start of agent session
            "session_end",  # End of session (with metrics)
        }
    )

    def __init__(self):
        self._hooks: dict[str, list[Callable]] = defaultdict(list)
        self._metrics = {
            "total_tool_calls": 0,
            "total_tool_duration_s": 0.0,
            "tools_used": defaultdict(int),
            "session_start_time": None,
        }
        # Lock protects mutations of _metrics against racing when emits
        # they happen from different threads (e.g. hooks running on to_thread).
        # On the path purely async mono-thread the overhead is despicable.
        self._metrics_lock = threading.Lock()

    def register(self, event: str, callback: Callable) -> None:
        """Registers a hook for an event.

        Args:
            event: Name of the event (must be in EVENTS).
            callback: Function that receives (payload: dict) -> None.
        """
        if event not in self.EVENTS:
            agent_logger.warning(
                f"[EventBus] Evento desconhecido: '{event}'. Válidos: {self.EVENTS}"
            )
            return
        self._hooks[event].append(callback)

    def emit(self, event: str, payload: dict | None = None) -> None:
        """Issue an event, running all registered hooks.

        Args:
            event: Name of event.
            payload: Event data.
        """
        payload = payload or {}

        # Automatically update internal metrics (protected region).
        with self._metrics_lock:
            if event == "session_start":
                self._metrics["session_start_time"] = time.time()
            elif event == "post_tool_use":
                self._metrics["total_tool_calls"] += 1
                duration = payload.get("duration_s", 0)
                self._metrics["total_tool_duration_s"] += duration
                tool_name = payload.get("tool_name", "unknown")
                self._metrics["tools_used"][tool_name] += 1
            elif event == "session_end":
                if self._metrics["session_start_time"]:
                    payload["total_session_duration_s"] = round(
                        time.time() - self._metrics["session_start_time"], 2
                    )
                payload["total_tool_calls"] = self._metrics["total_tool_calls"]
                payload["total_tool_duration_s"] = round(self._metrics["total_tool_duration_s"], 3)
                payload["tools_used"] = dict(self._metrics["tools_used"])

        # Runs registered hooks OUT of lock — hooks are user-code and can
        # be slow; hold them under lock would turn neck. Exceptions are
        # captured so as not to take down the pipeline.
        for hook in self._hooks.get(event, []):
            try:
                hook(payload)
            except Exception as e:
                agent_logger.warning(f"[EventBus] Erro no hook '{event}': {e}")

    def get_metrics(self) -> dict:
        """Returns accumulated session metrics (consistent snapshot)."""
        with self._metrics_lock:
            metrics = dict(self._metrics)
            metrics["tools_used"] = dict(metrics["tools_used"])
        if metrics["session_start_time"]:
            metrics["session_duration_s"] = round(time.time() - metrics["session_start_time"], 2)
        return metrics


# --- Built-in Hooks ---


def hook_log_tool_use(payload: dict) -> None:
    """Embedded Hook: log each tool call into agent_logger."""
    tool_name = payload.get("tool_name", "?")
    duration = payload.get("duration_s", 0)
    output_size = payload.get("output_size", 0)
    agent_logger.info(f"[Hook:post_tool_use] {tool_name} → {duration:.2f}s, {output_size:,} chars")


def hook_validate_citations_pre_submit(payload: dict) -> None:
    """Embedded Hook: Basic validation of citations before submission.

    Verifies that all quotes [id_doc:X] in the answer correspond
    a IDs na lista valid_document_ids.
    """
    import re

    answer = payload.get("answer", "")
    valid_ids = set(str(v) for v in payload.get("valid_document_ids", []))

    if not valid_ids:
        return

    cited_ids = set(re.findall(r"\[id_doc:(\d+)\]", answer))
    invalid = cited_ids - valid_ids

    if invalid:
        agent_logger.warning(
            f"[Hook:pre_submit] Citações inválidas detectadas: {invalid}. IDs válidos: {valid_ids}"
        )


def hook_session_end_summary(payload: dict) -> None:
    """Embedded Hook: session summary log at the end."""
    duration = payload.get("total_session_duration_s", 0)
    calls = payload.get("total_tool_calls", 0)
    tools = payload.get("tools_used", {})

    summary = ", ".join(f"{k}={v}" for k, v in sorted(tools.items()))
    agent_logger.info(
        f"[Hook:session_end] Sessão encerrada em {duration:.1f}s. {calls} tool calls ({summary})"
    )


def create_default_event_bus() -> AgentEventBus:
    """Create a EventBus with registered built-in hooks."""
    bus = AgentEventBus()
    bus.register("post_tool_use", hook_log_tool_use)
    bus.register("pre_submit", hook_validate_citations_pre_submit)
    bus.register("session_end", hook_session_end_summary)
    return bus
