"""Shared paths and lazily-constructed singletons for the dashboard backend.

Everything that touches the heavy runtime (Cohere pool, Qdrant client, the
compiled LangGraph agent) is created on first use and cached, so importing the
FastAPI app stays cheap and read-only routes work without any external service.
"""
from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path

log = logging.getLogger(__name__)

# ── Paths ────────────────────────────────────────────────────────────────────
# deps.py → dashboard → gfta → src → <repo root>
ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data"
PROCESSED = DATA / "processed"

FAULT_GRAPHS_DIR = PROCESSED / "fault_graphs"
UNIFIED_GRAPH = PROCESSED / "unified_fault_graph.json"
OCR_PAGES_DIR = PROCESSED / "ocr_pages"
OCR_IMAGES_DIR = PROCESSED / "ocr_images"
OCR_OVERLAYS_DIR = PROCESSED / "ocr_overlays"
MANIFEST = PROCESSED / "manifest.json"
MACHINE_REGISTRY = PROCESSED / "machine_registry.json"
MERGE_MAP = PROCESSED / "merge_map.json"

EVAL_DIR = ROOT / "eval"
FRONTEND_DIST = ROOT / "frontend" / "dist"

# Load .env once so Cohere / Langfuse keys are available to the singletons.
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except Exception:  # pragma: no cover - dotenv is a hard dep, but never block import
    log.debug("dotenv not loaded", exc_info=True)


# ── Heavy singletons (lazy) ──────────────────────────────────────────────────
@lru_cache(maxsize=1)
def get_pool():
    """Shared CohereKeyPool (key rotation + CohereExhaustedError hard-stop)."""
    from gfta.ocr.cohere_pool import CohereKeyPool

    return CohereKeyPool()


@lru_cache(maxsize=1)
def get_qdrant():
    """Shared Qdrant client.

    Host/port come from QDRANT_HOST/QDRANT_PORT (default localhost:6333) so the
    same code runs locally and inside Docker (where Qdrant is the `qdrant` service).
    """
    from qdrant_client import QdrantClient

    return QdrantClient(
        host=os.getenv("QDRANT_HOST", "localhost"),
        port=int(os.getenv("QDRANT_PORT", "6333")),
        check_compatibility=False,
    )


@lru_cache(maxsize=1)
def get_graph_app():
    """The compiled Phase 5 LangGraph agent (MemorySaver persists sessions)."""
    from gfta.agent.graph import GRAPH

    return GRAPH


# ── mem0 short-term memory ───────────────────────────────────────────────────
# User identity scope and collection name used by the memory layer.
MEM0_USER_ID: str = os.getenv("MEM0_USER_ID", "fta-dashboard")
MEM0_COLLECTION: str = "mem0_fta"


@lru_cache(maxsize=1)
def get_memory():
    """Shared mem0 Memory singleton (lazy, exception-safe).

    Delegates to ``gfta.memory.store.get_memory()`` so the heavy mem0
    import and Qdrant connection happen only on first use.  Returns ``None``
    when mem0 cannot initialise (Qdrant down, missing key, etc.) — callers
    must handle ``None`` gracefully.
    """
    import gfta.memory.store as _mem_store  # lazy import — keeps startup cheap

    return _mem_store.get_memory()
