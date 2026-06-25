"""mem0 short-term memory layer for the GraphRAG Fault Tree Analysis dashboard.

Provides a lazy singleton wrapper around the open-source ``mem0.Memory`` class,
backed by the same Qdrant instance used by the fault-node index but isolated in
its own ``mem0_fta`` collection.

All public functions are exception-safe: any failure (Qdrant unavailable, bad
key, etc.) is logged as a WARNING and a safe empty value is returned — callers
are never interrupted by memory errors.
"""
from __future__ import annotations

import logging
import os
from typing import Any

log = logging.getLogger(__name__)

# Module-level cache — populated once on first successful construction.
_memory: Any = None
_memory_init_attempted: bool = False

_COLLECTION_NAME = "mem0_fta"

# ── OpenRouter routing ───────────────────────────────────────────────────────
# Both the fact-extraction LLM and the embedder are served through OpenRouter's
# OpenAI-compatible endpoint, so a single OPENROUTER_API_KEY drives everything
# (no OpenAI account needed). mem0's "openai" provider talks to any
# OpenAI-compatible base_url, and OpenRouter exposes both /chat/completions and
# /embeddings.
_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
_LLM_MODEL = "google/gemini-3.1-flash-lite"
_EMBED_MODEL = "google/gemini-embedding-2"
# google/gemini-embedding-2 returns 3072-dim vectors; the Qdrant collection must
# be created with the SAME width or inserts fail. If a `mem0_fta` collection was
# previously created at a different size (e.g. 1536), drop it so mem0 recreates
# it at 3072.
_EMBED_DIMS = 3072


def _build_config() -> dict:
    """Return the ``Memory.from_config`` dict for this deployment.

    Routes both the LLM (``google/gemini-3.1-flash-lite``) and the embedder
    (``google/gemini-embedding-2``) through OpenRouter using OPENROUTER_API_KEY
    (from env). Storage uses QDRANT_HOST/QDRANT_PORT (defaulting to
    localhost:6333) and a dedicated collection so mem0 never touches the
    fault-node Qdrant collection.
    """
    qdrant_host = os.getenv("QDRANT_HOST", "localhost")
    qdrant_port = int(os.getenv("QDRANT_PORT", "6333"))
    api_key = os.getenv("OPENROUTER_API_KEY")

    return {
        "llm": {
            "provider": "openai",
            "config": {
                "model": _LLM_MODEL,
                "temperature": 0.1,
                "api_key": api_key,
                "openai_base_url": _OPENROUTER_BASE_URL,
            },
        },
        "embedder": {
            "provider": "openai",
            "config": {
                "model": _EMBED_MODEL,
                "embedding_dims": _EMBED_DIMS,
                "api_key": api_key,
                "openai_base_url": _OPENROUTER_BASE_URL,
            },
        },
        "vector_store": {
            "provider": "qdrant",
            "config": {
                "collection_name": _COLLECTION_NAME,
                "embedding_model_dims": _EMBED_DIMS,
                "host": qdrant_host,
                "port": qdrant_port,
                "on_disk": False,
            },
        },
    }


def get_memory() -> Any | None:
    """Return the shared ``Memory`` singleton, constructing it on first call.

    Returns ``None`` (and logs a warning) if construction fails — e.g., when
    Qdrant is not reachable or OPENROUTER_API_KEY is absent.  Subsequent calls
    return the cached value (either a live ``Memory`` instance or ``None``) so
    the expensive construction is attempted only once.
    """
    global _memory, _memory_init_attempted

    if _memory_init_attempted:
        return _memory

    _memory_init_attempted = True
    try:
        from mem0 import Memory  # heavy import — keep lazy

        config = _build_config()
        _memory = Memory.from_config(config)
        log.info(
            "mem0 Memory initialised (collection=%s, qdrant=%s:%s)",
            _COLLECTION_NAME,
            os.getenv("QDRANT_HOST", "localhost"),
            os.getenv("QDRANT_PORT", "6333"),
        )
    except Exception:
        log.warning(
            "mem0 Memory could not be initialised — memory features disabled.",
            exc_info=True,
        )
        _memory = None

    return _memory


def recall(
    query: str,
    user_id: str,
    run_id: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """Search stored memories relevant to *query* for the given *user_id*.

    Parameters
    ----------
    query:
        Natural-language question or context string.
    user_id:
        Identity scope — only memories for this user are searched.
    run_id:
        Optional session/run scope.  When provided, narrows results to
        memories stored under that run.
    limit:
        Maximum number of results to return (passed as ``top_k``).

    Returns
    -------
    list[dict]
        Each element is ``{"memory": <text>, "score": <float>}``.
        Returns an empty list on any error, including when mem0 is unavailable.
    """
    try:
        m = get_memory()
        if m is None:
            return []

        filters: dict[str, Any] = {"user_id": user_id}
        if run_id is not None:
            filters["run_id"] = run_id

        raw = m.search(query, filters=filters, limit=limit)

        # Normalise — mem0 OSS returns {"results": [...]} in v3
        results = raw.get("results", raw) if isinstance(raw, dict) else raw
        normalised: list[dict] = []
        for hit in results:
            if not isinstance(hit, dict):
                continue
            normalised.append(
                {
                    "memory": str(hit.get("memory", hit.get("text", ""))),
                    "score": float(hit.get("score", 0.0)),
                }
            )
        return normalised

    except Exception:
        log.warning("mem0 recall failed for user=%s query=%r", user_id, query, exc_info=True)
        return []


def remember(
    messages: list[dict],
    user_id: str,
    run_id: str | None = None,
    metadata: dict | None = None,
) -> None:
    """Store *messages* in the memory layer for future retrieval.

    Parameters
    ----------
    messages:
        List of ``{"role": str, "content": str}`` dicts — the conversation
        turn(s) to persist.
    user_id:
        Identity scope under which the memories are stored.
    run_id:
        Optional session/run identifier for short-lived session memory.
    metadata:
        Arbitrary key/value pairs attached to the memory entries.

    This function never raises — any failure is logged as a warning.
    """
    try:
        m = get_memory()
        if m is None:
            return

        kwargs: dict[str, Any] = {"user_id": user_id}
        if run_id is not None:
            kwargs["run_id"] = run_id
        if metadata is not None:
            kwargs["metadata"] = metadata

        m.add(messages, **kwargs)

    except Exception:
        log.warning(
            "mem0 remember failed for user=%s run_id=%s",
            user_id,
            run_id,
            exc_info=True,
        )
