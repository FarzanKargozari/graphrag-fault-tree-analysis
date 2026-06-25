"""Assemble per-section NodeDraft files into a validated per-manual FaultGraph.

Execution order:
  1. Read all extracted_nodes/<manual>/<section_id>.json files.
  2. Deduplicate by node_id (keep highest-confidence copy; warn on topology conflict).
  3. Repair bidirectional links (parent ↔ children).
  4. Detect and prune hallucinated cross-references (dangling children_ids).
  5. Build NetworkX DiGraph → cycle detection + context_path derivation.
  6. Build FaultNode objects (inject machine_context + source_document_id).
  7. Normalize sibling probabilities per group.
  8. Validate via FaultGraph Pydantic schema.
  9. Persist to data/processed/fault_graphs/<manual>.json.

Usage:
    uv run python -m gfta.extraction.assembler --manual <clean_id>
    uv run python -m gfta.extraction.assembler --all
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Optional

import networkx as nx

from gfta.extraction.extractor import NodeDraft, SectionExtraction
from gfta.schemas.node import (
    EvidenceSpan,
    FaultGraph,
    FaultNode,
    MachineContext,
    NodeType,
    Severity,
)

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]
EXTRACTED_DIR = ROOT / "data/processed/extracted_nodes"
GRAPHS_DIR = ROOT / "data/processed/fault_graphs"
MANIFEST_PATH = ROOT / "data/processed/manifest.json"

_NODE_TYPE_MAP: dict[str, NodeType] = {
    "root": NodeType.ROOT,
    "problem": NodeType.PROBLEM,
    "sub_problem": NodeType.SUB_PROBLEM,
    "solution_leaf": NodeType.SOLUTION_LEAF,
}
_SEVERITY_MAP: dict[str, Severity] = {s.value: s for s in Severity}


def _load_doc_meta(manifest_path: Path = MANIFEST_PATH) -> dict[str, dict]:
    manifest = json.loads(manifest_path.read_text())
    return {d["clean_id"]: d for d in manifest["documents"]}


def _load_drafts(manual_id: str) -> list[NodeDraft]:
    """Load all NodeDraft objects for a manual, deduplicating by node_id.

    When two sections produce the same node_id with different topologies,
    the higher-confidence copy wins and a WARNING is emitted.
    """
    in_dir = EXTRACTED_DIR / manual_id
    if not in_dir.exists():
        return []

    by_id: dict[str, NodeDraft] = {}
    for jf in sorted(in_dir.glob("*.json")):
        try:
            data = json.loads(jf.read_text())
            extraction = SectionExtraction.model_validate(data)
        except Exception as exc:
            log.warning("Skipping corrupt file %s: %s", jf.name, exc)
            continue

        for nd in extraction.nodes:
            existing = by_id.get(nd.node_id)
            if existing is None:
                by_id[nd.node_id] = nd
                continue

            # Topology conflict check
            if (existing.parent_id != nd.parent_id or
                    set(existing.children_ids) != set(nd.children_ids)):
                log.warning(
                    "Topology conflict for node '%s': keeping confidence=%.2f version "
                    "(discarding confidence=%.2f from %s). parent: '%s' vs '%s'",
                    nd.node_id,
                    max(existing.confidence, nd.confidence),
                    min(existing.confidence, nd.confidence),
                    jf.name,
                    existing.parent_id, nd.parent_id,
                )

            if nd.confidence > existing.confidence:
                by_id[nd.node_id] = nd
            elif nd.confidence == existing.confidence:
                # tiebreak: prefer the one with more evidence
                if len(nd.evidence_snippet) > len(existing.evidence_snippet):
                    by_id[nd.node_id] = nd

    return list(by_id.values())


def _repair_links(drafts: list[NodeDraft]) -> list[NodeDraft]:
    """Ensure bidirectional consistency between parent_id and children_ids/solution_ids."""
    by_id = {nd.node_id: nd for nd in drafts}

    # Pass 1: child declares parent → ensure parent lists this child
    for nd in drafts:
        if not nd.parent_id or nd.parent_id not in by_id:
            continue
        parent = by_id[nd.parent_id]
        if nd.node_type == "solution_leaf":
            if nd.node_id not in parent.solution_ids:
                parent.solution_ids.append(nd.node_id)
        else:
            if nd.node_id not in parent.children_ids:
                parent.children_ids.append(nd.node_id)

    # Pass 2: parent lists child → ensure child has parent_id; warn on conflict
    for nd in drafts:
        for cid in list(nd.children_ids):
            if cid not in by_id:
                log.warning("Pruning dangling child ref %s → %s", nd.node_id, cid)
                nd.children_ids.remove(cid)
                continue
            child = by_id[cid]
            if not child.parent_id:
                child.parent_id = nd.node_id
            elif child.parent_id != nd.node_id:
                log.warning(
                    "Parent conflict: %s claims child %s, but %s already has parent_id=%s",
                    nd.node_id, cid, cid, child.parent_id,
                )

        for sid in list(nd.solution_ids):
            if sid not in by_id:
                log.warning("Pruning dangling solution ref %s → %s", nd.node_id, sid)
                nd.solution_ids.remove(sid)
                continue
            sol = by_id[sid]
            if not sol.parent_id:
                sol.parent_id = nd.node_id

    return list(by_id.values())


def _build_digraph(drafts: list[NodeDraft]) -> nx.DiGraph:
    """Build a NetworkX DiGraph from the repaired draft list."""
    G: nx.DiGraph = nx.DiGraph()
    for nd in drafts:
        G.add_node(nd.node_id, draft=nd)
    for nd in drafts:
        for cid in nd.children_ids + nd.solution_ids:
            if G.has_node(cid):
                G.add_edge(nd.node_id, cid)
    return G


def _detect_and_break_cycles(G: nx.DiGraph, drafts: list[NodeDraft]) -> list[NodeDraft]:
    """Detect cycles (LLM hallucination) and break them by removing back-edges."""
    if nx.is_directed_acyclic_graph(G):
        return drafts

    cycles = list(nx.simple_cycles(G))
    log.warning("Found %d cycle(s) in extracted graph — breaking back-edges", len(cycles))

    by_id = {nd.node_id: nd for nd in drafts}
    for cycle in cycles:
        # Remove the last edge in each cycle (back-edge heuristic)
        back_src, back_dst = cycle[-1], cycle[0]
        log.warning("Breaking cycle back-edge: %s → %s", back_src, back_dst)
        G.remove_edge(back_src, back_dst)
        src_node = by_id.get(back_src)
        if src_node:
            if back_dst in src_node.children_ids:
                src_node.children_ids.remove(back_dst)
            if back_dst in src_node.solution_ids:
                src_node.solution_ids.remove(back_dst)

    return drafts


def _derive_context_paths(G: nx.DiGraph, by_id: dict[str, NodeDraft]) -> dict[str, list[str]]:
    """Return {node_id: [ancestor_title, ..., parent_title]} for every node."""
    roots = [n for n in G.nodes if G.in_degree(n) == 0]
    paths: dict[str, list[str]] = {}

    for root in roots:
        for node_id in nx.descendants(G, root) | {root}:
            try:
                path_ids = nx.shortest_path(G, source=root, target=node_id)
                # context_path = titles of ancestors (exclude the node itself)
                paths[node_id] = [
                    by_id[nid].title for nid in path_ids[:-1] if nid in by_id
                ]
            except nx.NetworkXNoPath:
                paths[node_id] = []

    return paths


def _to_fault_node(
    nd: NodeDraft,
    doc_meta: dict,
    context_path: list[str],
) -> FaultNode:
    node_type = _NODE_TYPE_MAP.get(nd.node_type, NodeType.PROBLEM)
    is_matchable = node_type in {NodeType.PROBLEM, NodeType.SUB_PROBLEM}

    evidence = [
        EvidenceSpan(
            source_document_id=doc_meta["clean_id"],
            page=p,
            text_snippet=nd.evidence_snippet[:2000] if nd.evidence_snippet else nd.title,
        )
        for p in nd.evidence_pages  # all pages, no truncation
        if p >= 1
    ]

    return FaultNode(
        node_id=nd.node_id,
        title=nd.title,
        description=nd.description,
        node_type=node_type,
        is_matchable=is_matchable,
        depth=nd.depth,
        parent_id=nd.parent_id,
        children_ids=nd.children_ids,
        solution_ids=nd.solution_ids,
        symptoms=nd.symptoms,
        context_path=context_path,
        keywords=nd.keywords,
        source_document_id=doc_meta["clean_id"],
        machine_context=MachineContext(
            vendor=doc_meta["vendor"],
            machine=doc_meta["machine"],
        ),
        severity=_SEVERITY_MAP.get(nd.severity, Severity.MEDIUM),
        confidence=nd.confidence,
        prior_probability=nd.prior_probability,
        evidence=evidence,
    )


def _normalize_sibling_probabilities(nodes: list[FaultNode]) -> list[FaultNode]:
    """Rescale sibling matchable nodes so they sum to 1.0 per parent group."""
    by_parent: dict[Optional[str], list[FaultNode]] = {}
    for n in nodes:
        if n.is_matchable:
            by_parent.setdefault(n.parent_id, []).append(n)

    for siblings in by_parent.values():
        if len(siblings) < 2:
            continue
        total = sum(s.prior_probability for s in siblings)
        if total > 0 and abs(total - 1.0) > 1e-6:
            log.info(
                "Normalizing sibling group (parent=%s): sum %.3f → 1.0",
                siblings[0].parent_id, total,
            )
            for s in siblings:
                s.prior_probability = round(s.prior_probability / total, 4)
        elif total == 0:
            equal = round(1.0 / len(siblings), 4)
            for s in siblings:
                s.prior_probability = equal

    return nodes


def assemble(manual_id: str, doc_meta: dict) -> FaultGraph | None:
    """Build, validate, and persist a FaultGraph for one manual."""
    GRAPHS_DIR.mkdir(parents=True, exist_ok=True)

    drafts = _load_drafts(manual_id)
    if not drafts:
        log.warning("No extracted nodes for %s — skipping assembly.", manual_id)
        return None

    log.info("Assembling %s: %d raw drafts", manual_id, len(drafts))
    drafts = _repair_links(drafts)

    # Build graph, detect cycles, derive context paths
    G = _build_digraph(drafts)
    drafts = _detect_and_break_cycles(G, drafts)
    G = _build_digraph(drafts)  # rebuild after cycle removal

    by_id = {nd.node_id: nd for nd in drafts}
    context_paths = _derive_context_paths(G, by_id)

    fault_nodes: list[FaultNode] = []
    skip_count = 0
    for nd in drafts:
        try:
            fault_nodes.append(
                _to_fault_node(nd, doc_meta, context_paths.get(nd.node_id, []))
            )
        except Exception as exc:
            log.warning("Skipping node '%s': %s", nd.node_id, exc)
            skip_count += 1

    if skip_count:
        log.warning("Skipped %d invalid nodes for %s", skip_count, manual_id)

    fault_nodes = _normalize_sibling_probabilities(fault_nodes)

    try:
        graph = FaultGraph(nodes=fault_nodes)
    except Exception as exc:
        log.error("FaultGraph validation failed for %s:\n%s", manual_id, exc)
        return None

    out_path = GRAPHS_DIR / f"{manual_id}.json"
    out_path.write_text(graph.model_dump_json(indent=2))

    summary = graph.summary()
    print(f"\n  {manual_id}")
    print(f"    nodes={summary['total_nodes']}  "
          f"by_type={summary['by_type']}  "
          f"max_depth={summary['max_depth']}")
    gate = graph.leaf_leak_check()
    status = "✅ PASS" if gate["passes_hard_gate"] else "❌ FAIL"
    print(f"    leaf_leak_check: {status}  "
          f"leaky={gate['leaky_leaves']}/{gate['solution_leaves']}")
    print(f"    → {out_path}")

    return graph


def validate_all() -> bool:
    """Run leaf_leak_check on all assembled graphs. Returns True if all pass."""
    graphs_files = sorted(GRAPHS_DIR.glob("*.json"))
    if not graphs_files:
        print("No assembled graphs found in", GRAPHS_DIR)
        return False

    all_pass = True
    for gf in graphs_files:
        try:
            graph = FaultGraph.model_validate_json(gf.read_text())
        except Exception as exc:
            print(f"  {gf.stem}: ❌ failed to load — {exc}")
            all_pass = False
            continue
        gate = graph.leaf_leak_check()
        status = "✅" if gate["passes_hard_gate"] else "❌"
        print(f"  {status} {gf.stem}: "
              f"nodes={gate['total_nodes']}  "
              f"leaf_leak={gate['leaf_leak_rate']:.1%}")
        if not gate["passes_hard_gate"]:
            all_pass = False

    return all_pass


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", type=str, help="single manual clean_id")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--validate", action="store_true",
                    help="only run leaf-leak validation on existing graphs")
    args = ap.parse_args()

    if args.validate:
        ok = validate_all()
        raise SystemExit(0 if ok else 1)

    if not (args.manual or args.all):
        ap.error("pick --manual <id>, --all, or --validate")

    doc_metas = _load_doc_meta()
    targets = list(doc_metas.values())
    if args.manual:
        targets = [d for d in targets if d["clean_id"] == args.manual]
    if not targets:
        print("❌ No matching manuals.")
        raise SystemExit(1)

    ok_count = 0
    for doc in targets:
        g = assemble(doc["clean_id"], doc)
        if g:
            ok_count += 1

    print(f"\n✅ Assembled {ok_count}/{len(targets)} graphs.")


if __name__ == "__main__":
    main()
