"""
monitoring/langfuse_config.py
=============================
Sets up Langfuse observability for the CrewAI app.

Langfuse captures: agent execution traces, every LLM call, every tool call,
inputs/outputs, errors, latency, and (where the provider reports it) token
usage and cost.

We use the modern, recommended path:
    CrewAI/LiteLLM emit OpenTelemetry (OTEL) traces  ->  openinference
    instruments CrewAI  ->  traces are exported to Langfuse's OTEL endpoint.

Everything is OPTIONAL: if the Langfuse keys are missing, this module quietly
does nothing so the app still runs (that is itself a small fallback).

Setup for the student:
    1. Make a free account at https://cloud.langfuse.com (EU or US region).
    2. Create a project, copy the Public + Secret keys into .env.
    3. Run the app - traces appear in the Langfuse dashboard.
"""

import base64
import os
from typing import Any, Callable, TypeVar

from crewai.tools import BaseTool

F = TypeVar("F", bound=Callable[..., Any])

_langfuse_enabled = False


def setup_langfuse() -> bool:
    """
    Configure Langfuse + OTEL + CrewAI instrumentation.

    Returns
    -------
    bool
        True if Langfuse was enabled, False if it was skipped (no keys / not
        installed). Never raises - observability must not break the app.
    """
    public_key = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    secret_key = os.getenv("LANGFUSE_SECRET_KEY", "")
    host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")

    global _langfuse_enabled

    if not (public_key and secret_key):
        print("[langfuse] No Langfuse keys found - observability disabled (app still runs).")
        _langfuse_enabled = False
        return False

    try:
        # Initialise the Langfuse SDK so @observe / langfuse_tool_observe decorators
        # export spans (used by the pipeline's direct tool-function calls).
        try:
            from langfuse import Langfuse

            Langfuse(public_key=public_key, secret_key=secret_key, host=host)
        except Exception:  # noqa: BLE001
            pass

        # Build the OTEL endpoint + Basic-auth header from the Langfuse keys.
        otel_endpoint = host.rstrip("/") + "/api/public/otel"
        auth = base64.b64encode(f"{public_key}:{secret_key}".encode()).decode()

        os.environ["OTEL_EXPORTER_OTLP_ENDPOINT"] = otel_endpoint
        os.environ["OTEL_EXPORTER_OTLP_HEADERS"] = f"Authorization=Basic {auth}"

        # Set up the OpenTelemetry tracer provider that exports over HTTP.
        from opentelemetry import trace
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
            OTLPSpanExporter,
        )

        provider = TracerProvider()
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)

        # Instrument CrewAI so agent/task/tool spans are captured automatically.
        from openinference.instrumentation.crewai import CrewAIInstrumentor

        CrewAIInstrumentor().instrument()

        # Also instrument LiteLLM (CrewAI's model layer) for rich LLM-call spans
        # incl. token usage where available.
        try:
            from openinference.instrumentation.litellm import LiteLLMInstrumentor

            LiteLLMInstrumentor().instrument()
        except Exception:  # noqa: BLE001 - optional extra, fine to skip
            pass

        _langfuse_enabled = True
        print(f"[langfuse] Observability ENABLED -> {host}")
        return True

    except Exception as exc:  # noqa: BLE001
        _langfuse_enabled = False
        print(f"[langfuse] Setup failed, continuing without observability: {exc}")
        return False


def langfuse_observe(name=None, as_type="span", capture_input=True, capture_output=True):
    """Return a Langfuse decorator when available, otherwise use a no-op."""

    def decorator(func: F) -> F:
        try:
            from langfuse import observe

            return observe(
                name=name,
                as_type=as_type,
                capture_input=capture_input,
                capture_output=capture_output,
            )(func)
        except Exception:
            return func

    return decorator


def langfuse_tool_observe(name: str | None = None) -> Callable[[F], F]:
    """Decorator for tool spans (pipeline functions and CrewAI tool entry points)."""
    return langfuse_observe(name=name, as_type="tool", capture_input=True, capture_output=True)


def trace_tool_call(name: str | None, func: Callable[..., Any], *args, **kwargs) -> Any:
    """Run a callable inside a Langfuse tool span (used by TracedBaseTool)."""
    span_name = name or getattr(func, "__name__", "tool")
    try:
        from langfuse import observe

        return observe(
            name=span_name,
            as_type="tool",
            capture_input=True,
            capture_output=True,
        )(func)(*args, **kwargs)
    except Exception:
        return func(*args, **kwargs)


class TracedBaseTool(BaseTool):
    """
    CrewAI BaseTool that traces every run() invocation in Langfuse.

    Subclasses implement _run() as usual; the public run() entry point is
    wrapped automatically so agent-invoked tools are always observed.
    """

    def run(self, *args, **kwargs):
        tool_name = getattr(self, "name", None) or self.__class__.__name__
        return trace_tool_call(tool_name, self._run, *args, **kwargs)


def flush_langfuse() -> None:
    """Best-effort flush of pending Langfuse spans (e.g. before process exit)."""
    if not _langfuse_enabled:
        return
    try:
        from langfuse import get_client

        get_client().flush()
    except Exception:
        try:
            from langfuse import Langfuse

            Langfuse().flush()
        except Exception:  # noqa: BLE001
            pass
