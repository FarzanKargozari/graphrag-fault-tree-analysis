"""Overview payload: corpus stats, per-manual counts, eval metrics, phase status."""
from __future__ import annotations

import json
import math
from pathlib import Path

from gfta.dashboard import deps
from gfta.dashboard.services import graph_service


def _sanitize(obj):
    """Replace NaN/Inf floats with None so the payload is valid JSON.

    eval/ragas_scores.json stores NaN for metrics that could not be computed
    (Cohere trial keys were exhausted during Phase 6); raw NaN breaks json.dumps.
    """
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_sanitize(v) for v in obj]
    return obj

# Static phase ledger mirrored from PROGRESS.md (Phases 0–6 done, 7 in progress).
PHASES = [
    {"id": "0", "name": "Setup", "detail": "Schema + Qdrant", "status": "complete"},
    {"id": "1", "name": "OCR Pipeline", "detail": "592 pages", "status": "complete"},
    {"id": "2", "name": "Fault Extraction", "detail": "418 nodes", "status": "complete"},
    {"id": "3", "name": "Vector Indexing", "detail": "dim=1536", "status": "complete"},
    {"id": "3.5", "name": "Graph Merger", "detail": "4 clusters", "status": "complete"},
    {"id": "4", "name": "Retrieval", "detail": "embed+ANN+rerank", "status": "complete"},
    {"id": "5", "name": "LangGraph Agent", "detail": "dual-mode", "status": "complete"},
    {"id": "6", "name": "Evaluation", "detail": "3-track suite", "status": "complete"},
    {"id": "7", "name": "Dashboard", "detail": "this UI", "status": "in_progress"},
]


def _safe_load(path: Path):
    try:
        return json.loads(path.read_text())
    except Exception:
        return None


def overview() -> dict:
    manifest = _safe_load(deps.MANIFEST) or {}
    graphs = graph_service.list_graphs()
    per_manual = [g for g in graphs if g["id"] != "unified"]
    unified = next((g for g in graphs if g["id"] == "unified"), None)

    total_nodes = unified["total_nodes"] if unified else sum(g["total_nodes"] for g in per_manual)
    by_type = unified["by_type"] if unified else {}

    track1 = _safe_load(deps.EVAL_DIR / "track1_results.json")
    ragas = _safe_load(deps.EVAL_DIR / "ragas_scores.json")
    merge_map = _safe_load(deps.MERGE_MAP) or {}

    return _sanitize({
        "corpus": {
            "n_manuals": manifest.get("n_documents") or len(per_manual),
            "total_pages": manifest.get("total_pages"),
            "total_nodes": total_nodes,
            "n_solutions": by_type.get("solution_leaf"),
            "n_problems": by_type.get("problem"),
            "n_sub_problems": by_type.get("sub_problem"),
            "by_type": by_type,
        },
        "manuals": per_manual,
        "eval": {"track1": track1, "ragas": ragas},
        "merge": merge_map.get("summary"),
        "phases": PHASES,
    })
