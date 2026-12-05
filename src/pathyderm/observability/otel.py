"""
PathRAG Tracing — Structured observation with OpenTelemetry.

Inspired by Claude Code: "OpenTelemetry traces for every tool call, LLM request,
and session, enabling production debugging and performance analysis."

Conditional activation: PATHRAG_ENABLE_TELEMETRY=1

Uso:
    from pathyderm.observability.otel import get_tracer, trace_tool, trace_llm, trace_session

    tracer = get_tracer()
    with tracer.start_as_current_span("agent_iteration") as span:
        span.set_attribute("agent.iteration", 1)
"""

import logging
import os
from contextlib import contextmanager

agent_logger = logging.getLogger("pathrag_agent")

# Activation flag
_TELEMETRY_ENABLED = os.environ.get("PATHRAG_ENABLE_TELEMETRY", "0") == "1"

# Tracer singleton (lazy init)
_tracer = None
_meter = None


def is_enabled() -> bool:
    """Check to see if the telemetry is enabled."""
    return _TELEMETRY_ENABLED


def get_tracer():
    """Returns OpenTelemetry tracer (or NoOp if disabled).

    Lazy initiation to not impact startup when disabled.
    """
    global _tracer

    if _tracer is not None:
        return _tracer

    if not _TELEMETRY_ENABLED:
        from opentelemetry import trace

        _tracer = trace.get_tracer("pathyderm.noop")
        return _tracer

    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import (
            BatchSpanProcessor,
            ConsoleSpanExporter,
        )

        resource = Resource.create(
            {
                "service.name": "pathrag-agent",
                "service.version": "1.0.0",
            }
        )

        provider = TracerProvider(resource=resource)

        # Export to OTLP if endpoint configured, otherwise console
        otlp_endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        if otlp_endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter

                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint))
                )
                agent_logger.info(f"[Tracing] OTLP exporter: {otlp_endpoint}")
            except ImportError:
                provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
                agent_logger.info("[Tracing] OTLP not available, using console exporter")
        else:
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
            agent_logger.info(
                "[Tracing] Console exporter (set OTEL_EXPORTER_OTLP_ENDPOINT for OTLP)"
            )

        trace.set_tracer_provider(provider)
        _tracer = trace.get_tracer("pathyderm.agent")
        agent_logger.info("[Tracing] OpenTelemetry inicializado com sucesso")

    except ImportError as e:
        agent_logger.warning(f"[Tracing] OpenTelemetry SDK não instalado: {e}")
        from opentelemetry import trace

        _tracer = trace.get_tracer("pathyderm.noop")

    return _tracer


def get_meter():
    """Returns the OpenTelemetry meter to metrics (or NoOp)."""
    global _meter

    if _meter is not None:
        return _meter

    if not _TELEMETRY_ENABLED:
        from opentelemetry import metrics

        _meter = metrics.get_meter("pathyderm.noop")
        return _meter

    try:
        from opentelemetry import metrics
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import (
            ConsoleMetricExporter,
            PeriodicExportingMetricReader,
        )

        reader = PeriodicExportingMetricReader(
            ConsoleMetricExporter(), export_interval_millis=30000
        )
        provider = MeterProvider(metric_readers=[reader])
        metrics.set_meter_provider(provider)
        _meter = metrics.get_meter("pathyderm.agent")

    except ImportError:
        from opentelemetry import metrics

        _meter = metrics.get_meter("pathyderm.noop")

    return _meter


# --- Predefined metrics (lazy) ---

_iterations_counter = None
_tool_calls_counter = None
_response_histogram = None


def _ensure_metrics():
    """Initialize metric counters (lazy)."""
    global _iterations_counter, _tool_calls_counter, _response_histogram
    if _iterations_counter is not None:
        return
    meter = get_meter()
    _iterations_counter = meter.create_counter(
        "agent.iterations_total",
        description="Total de iterações do agente",
    )
    _tool_calls_counter = meter.create_counter(
        "agent.tool_calls_total",
        description="Total de chamadas de ferramentas",
    )
    _response_histogram = meter.create_histogram(
        "agent.response_time_seconds",
        description="Tempo de resposta do agente em segundos",
        unit="s",
    )


def record_iteration(namespace: str = "default"):
    """Increases the iteration counter."""
    if not _TELEMETRY_ENABLED:
        return
    _ensure_metrics()
    _iterations_counter.add(1, {"namespace": namespace})


def record_tool_call(tool_name: str, namespace: str = "default"):
    """Increases the tool call counter."""
    if not _TELEMETRY_ENABLED:
        return
    _ensure_metrics()
    _tool_calls_counter.add(1, {"tool_name": tool_name, "namespace": namespace})


def record_response_time(duration_s: float, namespace: str = "default"):
    """It records the response time."""
    if not _TELEMETRY_ENABLED:
        return
    _ensure_metrics()
    _response_histogram.record(duration_s, {"namespace": namespace})


# --- Context Managers para Spans ---


@contextmanager
def trace_tool(tool_name: str, args_summary: str = ""):
    """Context manager to create tool call span.

    Uso:
        with trace_tool("pathrag_search", "query=contrato") as span:
            result = await execute_tool(...)
            span.set_attribute("output_size", len(result))
    """
    tracer = get_tracer()
    with tracer.start_as_current_span(f"tool:{tool_name}") as span:
        span.set_attribute("tool.name", tool_name)
        span.set_attribute("tool.args_summary", args_summary[:200])
        try:
            yield span
        except Exception as e:
            span.set_attribute("error", True)
            span.set_attribute("error.message", str(e)[:500])
            raise


@contextmanager
def trace_llm(model: str, iteration: int = 0):
    """Context manager to create call span LLM."""
    tracer = get_tracer()
    with tracer.start_as_current_span(f"llm:{model}") as span:
        span.set_attribute("llm.model", model)
        span.set_attribute("agent.iteration", iteration)
        try:
            yield span
        except Exception as e:
            span.set_attribute("error", True)
            span.set_attribute("error.message", str(e)[:500])
            raise


@contextmanager
def trace_session(thread_uuid: str, query: str, namespace: str = "default"):
    """Context manager to create full session span."""
    tracer = get_tracer()
    with tracer.start_as_current_span("agent_session") as span:
        span.set_attribute("session.thread_uuid", thread_uuid)
        span.set_attribute("session.query", query[:500])
        span.set_attribute("session.namespace", namespace)
        try:
            yield span
        except Exception as e:
            span.set_attribute("error", True)
            span.set_attribute("error.message", str(e)[:500])
            raise
