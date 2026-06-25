"""Fault-graph data for the dashboard: list, render (React Flow), node detail, search.

Reuses the Phase 3 hierarchical layout (``viz.graph._layout_tree``) and the
``FaultGraph`` Pydantic schema so positions and node semantics match the rest of
the system.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from gfta.dashboard import deps
from gfta.schemas.node import FaultGraph, FaultNode
from gfta.viz.graph import _layout_tree

# Same palette as the static Phase 3 viz (viz/graph.py).
NODE_COLORS = {
    "root": "#6c757d",
    "problem": "#dc3545",
    "sub_problem": "#fd7e14",
    "solution_leaf": "#198754",
}

# Pixel spacing applied to the unit layout coords for React Flow.
_X_SPACING = 240
_Y_SPACING = 150


@lru_cache(maxsize=8)
def _load_graph(path_str: str) -> FaultGraph:
    return FaultGraph.model_validate(json.loads(Path(path_str).read_text()))


def _graph_path(graph_id: str) -> Path:
    if graph_id == "unified":
        return deps.UNIFIED_GRAPH
    return deps.FAULT_GRAPHS_DIR / f"{graph_id}.json"


@lru_cache(maxsize=1)
def _unified() -> FaultGraph:
    return _load_graph(str(deps.UNIFIED_GRAPH))


@lru_cache(maxsize=1)
def _unified_by_id() -> dict[str, FaultNode]:
    return {n.node_id: n for n in _unified().nodes}


def _brief(n: FaultNode) -> dict:
    return {
        "node_id": n.node_id,
        "title": n.title,
        "node_type": n.node_type.value,
        "vendor": n.machine_context.vendor,
        "machine": n.machine_context.machine,
        "depth": n.depth,
    }


def list_graphs() -> list[dict]:
    """All per-manual graphs plus the unified graph, with summary counts."""
    out: list[dict] = []
    manifest = json.loads(deps.MANIFEST.read_text())
    for doc in manifest.get("documents", []):
        cid = doc["clean_id"]
        gpath = deps.FAULT_GRAPHS_DIR / f"{cid}.json"
        if not gpath.exists():
            continue
        summary = _load_graph(str(gpath)).summary()
        out.append({
            "id": cid,
            "vendor": doc.get("vendor"),
            "machine": doc.get("machine"),
            "doc_type": doc.get("doc_type"),
            "pages": doc.get("pages"),
            "total_nodes": summary["total_nodes"],
            "by_type": summary["by_type"],
        })

    if deps.UNIFIED_GRAPH.exists():
        summary = _unified().summary()
        out.insert(0, {
            "id": "unified",
            "vendor": "ALL",
            "machine": "Unified cross-manual graph",
            "doc_type": "unified",
            "pages": None,
            "total_nodes": summary["total_nodes"],
            "by_type": summary["by_type"],
        })
    return out


def get_graph_data(graph_id: str) -> dict:
    """React Flow payload: nodes (with positions + styling data) and edges."""
    path = _graph_path(graph_id)
    if not path.exists():
        raise FileNotFoundError(graph_id)

    graph = _load_graph(str(path))
    nodes = graph.nodes
    pos = _layout_tree(nodes)
    present = {n.node_id for n in nodes}

    rf_nodes = []
    for n in nodes:
        x, y = pos.get(n.node_id, (0.0, 0.0))
        nt = n.node_type.value
        rf_nodes.append({
            "id": n.node_id,
            # _layout_tree uses y = -depth (up is positive); flip for top-down canvas.
            "position": {"x": x * _X_SPACING, "y": -y * _Y_SPACING},
            "data": {
                "label": n.title,
                "node_type": nt,
                "vendor": n.machine_context.vendor,
                "machine": n.machine_context.machine,
                "probability": n.prior_probability,
                "severity": n.severity.value,
                "depth": n.depth,
                "color": NODE_COLORS.get(nt, "#6c757d"),
                "has_children": bool(n.children_ids or n.solution_ids),
                "n_children": len(n.children_ids),
                "n_solutions": len(n.solution_ids),
                "n_related": len(n.related_ids),
            },
        })

    edges = []
    for n in nodes:
        for cid in n.children_ids:
            if cid in present:
                edges.append({"id": f"{n.node_id}__{cid}", "source": n.node_id,
                              "target": cid, "kind": "child"})
        for sid in n.solution_ids:
            if sid in present:
                edges.append({"id": f"{n.node_id}__{sid}", "source": n.node_id,
                              "target": sid, "kind": "solution"})

    return {"id": graph_id, "summary": graph.summary(), "nodes": rf_nodes, "edges": edges}


def get_node(node_id: str) -> dict | None:
    """Full detail for one node (resolved against the unified graph)."""
    by_id = _unified_by_id()
    n = by_id.get(node_id)
    if n is None:
        return None
    return {
        "node_id": n.node_id,
        "title": n.title,
        "description": n.description,
        "node_type": n.node_type.value,
        "depth": n.depth,
        "severity": n.severity.value,
        "prior_probability": n.prior_probability,
        "confidence": n.confidence,
        "symptoms": n.symptoms,
        "keywords": n.keywords,
        "context_path": n.context_path,
        "vendor": n.machine_context.vendor,
        "machine": n.machine_context.machine,
        "subsystem": n.machine_context.subsystem,
        "source_document_id": n.source_document_id,
        "parent_id": n.parent_id,
        "children": [_brief(by_id[c]) for c in n.children_ids if c in by_id],
        "solutions": [_brief(by_id[c]) for c in n.solution_ids if c in by_id],
        "related": [_brief(by_id[c]) for c in n.related_ids if c in by_id],
        "evidence": [ev.model_dump() for ev in n.evidence],
        "n_evidence": len(n.evidence),
    }


def search_nodes(graph_id: str, q: str, limit: int = 25) -> list[dict]:
    """Substring search over title / description / symptoms / keywords."""
    path = _graph_path(graph_id)
    if not path.exists():
        raise FileNotFoundError(graph_id)
    ql = q.strip().lower()
    if not ql:
        return []
    results = []
    for n in _load_graph(str(path)).nodes:
        hay = " ".join(
            [n.title, n.description, " ".join(n.symptoms), " ".join(n.keywords)]
        ).lower()
        if ql in hay:
            # crude relevance: title hit ranks first
            score = 2 if ql in n.title.lower() else 1
            results.append({**_brief(n), "score": score})
    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]
