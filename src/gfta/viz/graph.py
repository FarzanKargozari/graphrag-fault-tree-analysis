"""Static Plotly fault tree visualizer for Phase 3 QA.

Usage:
    uv run python -m gfta.viz.graph --manual <id>
    uv run python -m gfta.viz.graph --manual <id> --output /tmp/out.html
"""
from __future__ import annotations

import argparse
import json
import logging
from collections import deque
from pathlib import Path

import plotly.graph_objects as go

from gfta.schemas.node import FaultGraph, FaultNode, NodeType

log = logging.getLogger(__name__)

_FAULT_GRAPHS_DIR = Path(__file__).resolve().parents[3] / "data" / "processed" / "fault_graphs"
_VIZ_OUTPUT_DIR = Path(__file__).resolve().parents[3] / "data" / "processed" / "viz"

_NODE_COLORS = {
    NodeType.ROOT:          "#6c757d",
    NodeType.PROBLEM:       "#dc3545",
    NodeType.SUB_PROBLEM:   "#fd7e14",
    NodeType.SOLUTION_LEAF: "#198754",
}
_NODE_SIZES = {
    NodeType.ROOT:          18,
    NodeType.PROBLEM:       20,
    NodeType.SUB_PROBLEM:   14,
    NodeType.SOLUTION_LEAF: 10,
}


def _layout_tree(nodes: list[FaultNode]) -> dict[str, tuple[float, float]]:
    """BFS top-down layout. Returns {node_id: (x, y)}."""
    by_id = {n.node_id: n for n in nodes}

    # Build children map: include both children_ids and solution_ids
    children_of: dict[str, list[str]] = {n.node_id: [] for n in nodes}
    for n in nodes:
        for cid in n.children_ids + n.solution_ids:
            if cid in by_id:
                children_of[n.node_id].append(cid)

    # Virtual root connects all parentless nodes
    roots = [n.node_id for n in nodes if n.parent_id is None]

    # BFS to assign depth layers
    depth_map: dict[str, int] = {}
    queue: deque = deque()
    for r in roots:
        depth_map[r] = 0
        queue.append(r)
    while queue:
        nid = queue.popleft()
        for cid in children_of.get(nid, []):
            if cid not in depth_map:
                depth_map[cid] = depth_map[nid] + 1
                queue.append(cid)

    # Group by depth layer, preserving BFS order (= roughly left-to-right)
    layers: dict[int, list[str]] = {}
    for nid, d in depth_map.items():
        layers.setdefault(d, []).append(nid)

    pos: dict[str, tuple[float, float]] = {}
    for depth, layer_nodes in sorted(layers.items()):
        n_nodes = len(layer_nodes)
        for i, nid in enumerate(layer_nodes):
            x = (i - (n_nodes - 1) / 2.0)
            y = -depth
            pos[nid] = (x, y)

    return pos


def render_graph(manual_id: str, output_path: str | Path | None = None) -> str:
    """Render fault graph as Plotly HTML. Returns the output path."""
    graph_path = _FAULT_GRAPHS_DIR / f"{manual_id}.json"
    if not graph_path.exists():
        raise FileNotFoundError(f"Fault graph not found: {graph_path}")

    graph = FaultGraph.model_validate(json.loads(graph_path.read_text()))
    nodes = graph.nodes
    by_id = {n.node_id: n for n in nodes}
    pos = _layout_tree(nodes)

    # --- edge traces (one invisible line trace) ---
    edge_x, edge_y = [], []
    for n in nodes:
        if n.node_id not in pos:
            continue
        nx, ny = pos[n.node_id]
        for cid in n.children_ids + n.solution_ids:
            if cid in pos:
                cx, cy = pos[cid]
                edge_x += [nx, cx, None]
                edge_y += [ny, cy, None]

    edge_trace = go.Scatter(
        x=edge_x,
        y=edge_y,
        mode="lines",
        line=dict(width=1, color="#adb5bd"),
        hoverinfo="none",
        showlegend=False,
    )

    # --- node traces, one per node_type for legend grouping ---
    node_traces = []
    for node_type in [NodeType.PROBLEM, NodeType.SUB_PROBLEM, NodeType.SOLUTION_LEAF, NodeType.ROOT]:
        group = [n for n in nodes if n.node_type == node_type and n.node_id in pos]
        if not group:
            continue
        xs = [pos[n.node_id][0] for n in group]
        ys = [pos[n.node_id][1] for n in group]
        texts = [
            (
                f"<b>{n.title}</b><br>"
                f"type: {n.node_type.value}<br>"
                f"depth: {n.depth}<br>"
                f"p: {n.prior_probability:.3f}<br>"
                f"id: {n.node_id}<br>"
                f"doc: {n.source_document_id}"
            )
            for n in group
        ]
        node_traces.append(
            go.Scatter(
                x=xs,
                y=ys,
                mode="markers",
                marker=dict(
                    size=_NODE_SIZES[node_type],
                    color=_NODE_COLORS[node_type],
                    line=dict(width=1, color="#fff"),
                ),
                text=texts,
                hovertemplate="%{text}<extra></extra>",
                name=node_type.value,
            )
        )

    summary = graph.summary()
    title = (
        f"Fault Graph — {manual_id}<br>"
        f"<sup>{summary['total_nodes']} nodes | "
        f"{summary['by_type'].get('problem', 0)} problems | "
        f"{summary['by_type'].get('sub_problem', 0)} sub-problems | "
        f"{summary['by_type'].get('solution_leaf', 0)} solutions</sup>"
    )

    fig = go.Figure(
        data=[edge_trace] + node_traces,
        layout=go.Layout(
            title=dict(text=title, font=dict(size=14)),
            showlegend=True,
            hovermode="closest",
            xaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            yaxis=dict(showgrid=False, zeroline=False, showticklabels=False),
            plot_bgcolor="#ffffff",
            paper_bgcolor="#f8f9fa",
            margin=dict(b=20, l=10, r=10, t=60),
            height=800,
        ),
    )

    if output_path is None:
        _VIZ_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        output_path = _VIZ_OUTPUT_DIR / f"{manual_id}.html"

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.write_html(str(output_path))
    log.info("Saved viz to %s", output_path)
    return str(output_path)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s: %(message)s")
    ap = argparse.ArgumentParser(description="Render static Plotly fault tree")
    ap.add_argument("--manual", required=True, metavar="ID", help="Manual ID")
    ap.add_argument("--output", default=None, help="Output HTML path (default: data/processed/viz/<id>.html)")
    args = ap.parse_args()

    out = render_graph(args.manual, output_path=args.output)
    print(f"✅ Saved: {out}")


if __name__ == "__main__":
    main()
