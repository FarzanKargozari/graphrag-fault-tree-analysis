"""Optional Langfuse tracing for the Phase 5 agent.

Langfuse is enabled when LANGFUSE_PUBLIC_KEY + LANGFUSE_SECRET_KEY are present.
If absent, all helpers are safe no-ops — the agent runs identically, untraced.

Integration pattern (CLI):
    from gfta.agent.tracing import build_invoke_config, flush_langfuse

    cfg = build_invoke_config(thread_id)          # adds callbacks if Langfuse is on
    with langfuse_session(thread_id=thread_id):   # sets session_id on all spans
        result = GRAPH.invoke(payload, cfg)

    flush_langfuse()                              # at CLI exit

What gets traced when enabled:
  - Every LangGraph node execution (route_intent, retrieve_nodes, handle_selection, …)
    appears as a LangChain chain span in Langfuse.
  - All turns of one thread_id share the same session_id, so the full conversation
    is visible as a session in the Langfuse dashboard.
  - Cohere chat calls inside generate_auto_answer appear as output of that node span.

Environment variables (add to .env):
    LANGFUSE_PUBLIC_KEY=pk-lf-...
    LANGFUSE_SECRET_KEY=sk-lf-...
    LANGFUSE_HOST=https://cloud.langfuse.com   # or https://us.cloud.langfuse.com
"""
from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Any

log = logging.getLogger(__name__)


def langfuse_enabled() -> bool:
    """True when both key env vars are present."""
    return bool(
        os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY")
    )


def make_handler() -> Any | None:
    """Return a Langfuse CallbackHandler, or None if Langfuse is not configured.

    The handler is passed into graph.invoke() via config["callbacks"].
    A fresh handler is created per invoke so each turn produces a clean root span.
    """
    if not langfuse_enabled():
        return None
    try:
        from langfuse.langchain import CallbackHandler
        return CallbackHandler()
    except Exception as exc:
        log.warning("Langfuse CallbackHandler init failed: %s", exc)
        return None


def build_invoke_config(thread_id: str, base_config: dict | None = None) -> dict:
    """Return a LangGraph invoke config that includes Langfuse callbacks when enabled.

    Args:
        thread_id:   LangGraph thread id (also used as Langfuse session_id).
        base_config: Existing config dict to extend (e.g. {"configurable": {...}}).
    """
    cfg: dict = dict(base_config or {})
    handler = make_handler()
    if handler is not None:
        cfg["callbacks"] = [handler]
    return cfg


@contextmanager
def langfuse_session(thread_id: str, user_id: str | None = None):
    """Context manager that attaches session_id (= thread_id) to all Langfuse spans.

    Wrap each graph.invoke() call in this context so all turns of one conversation
    are grouped into one session in the Langfuse dashboard.

    If Langfuse is not configured, this is a transparent no-op context manager.
    """
    if not langfuse_enabled():
        yield
        return

    try:
        from langfuse import propagate_attributes
        with propagate_attributes(
            session_id=thread_id,
            user_id=user_id,
            trace_name="fault-diagnosis",
            metadata={"phase": "5", "agent": "gfta"},
        ):
            yield
    except Exception as exc:
        log.warning("Langfuse propagate_attributes failed: %s", exc)
        yield


def flush_langfuse() -> None:
    """Flush all buffered Langfuse events. Call once at CLI exit.

    Langfuse batches events; without a flush, the last traces of a session may
    be lost if the process exits before the background thread has sent them.
    """
    if not langfuse_enabled():
        return
    try:
        from langfuse import get_client
        get_client().flush()
        log.info("Langfuse flush complete")
    except Exception as exc:
        log.warning("Langfuse flush failed: %s", exc)
