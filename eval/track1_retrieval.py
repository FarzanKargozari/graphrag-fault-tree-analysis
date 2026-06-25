
"""Phase 6 — Track 1: Retrieval Precision / Recall.

Measures hit@k before and after reranking, using eval/gold_queries.jsonl as
ground truth.

Usage:
    uv run python eval/track1_retrieval.py
    uv run python eval/track1_retrieval.py --top-k 20 --rerank-top-n 5
    uv run python eval/track1_retrieval.py --out eval/track1_results.json

gold_queries.jsonl schema (one JSON object per line):
    {
      "id": "gt_001",
      "query": "robot arm jerking during weld cycle",
      "vendor": "AXIOM",           # optional — omit for unfiltered search
      "expected_node_ids": ["axiom_vibration_resonance"],
      "expected_solution_ids": ["axiom_reducer_backlash_check"],
      "notes": "AXIOM manual p.47"
    }
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from gfta.ocr.cohere_pool import CohereExhaustedError, CohereKeyPool
from gfta.retrieval import searcher as _searcher
from gfta.retrieval.pipeline import retrieve, _load_nodes
from gfta.retrieval.schemas import RetrievedNode
from gfta.schemas.node import FaultNode
from qdrant_client import QdrantClient

_RATE_LIMIT_WAIT = 75  # seconds to wait when all keys are rate-limited

_EVAL_DIR = _ROOT / "eval"
_GOLD_FILE = _EVAL_DIR / "gold_queries.jsonl"


@dataclass
class QueryResult:
    id: str
    query: str
    vendor: str | None
    expected_node_ids: list[str]
    ann_top5_ids: list[str]
    reranked_top5_ids: list[str]
    rerank_top_score: float | None


@dataclass
class EvalReport:
    n_queries: int
    k_values: list[int]
    ann_hit: dict[int, float] = field(default_factory=dict)         # exact hit@k ANN-only
    rerank_hit: dict[int, float] = field(default_factory=dict)      # exact hit@k after rerank
    hier_rerank_hit: dict[int, float] = field(default_factory=dict) # 1-hop hierarchical hit@k
    vendor_ann_hit5: dict[str, float] = field(default_factory=dict)
    vendor_rerank_hit5: dict[str, float] = field(default_factory=dict)
    vendor_hier_hit5: dict[str, float] = field(default_factory=dict)
    per_query: list[QueryResult] = field(default_factory=list)


def _load_gold(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        print(f"ERROR: {path} is empty or missing.")
        print("Run 'make eval-seed' to generate gold queries, then review + approve them.")
        sys.exit(1)
    rows = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    if not rows:
        print(f"ERROR: {path} has no entries.")
        sys.exit(1)
    return rows


def _hit_at_k(expected: list[str], actual: list[str], k: int) -> bool:
    return bool(set(expected) & set(actual[:k]))


def _hierarchical_hit_at_k(
    expected: list[str],
    actual: list[str],
    k: int,
    nodes_by_id: dict[str, FaultNode],
) -> bool:
    """Credit a hit if any actual[:k] is the expected node or within 1 hop.

    1-hop means: a direct child (children_ids/solution_ids) or direct parent
    of the expected node. This is appropriate for graph-based retrieval where
    parent→child navigation is instantaneous — landing in the right
    neighbourhood of the fault tree counts as a hit.
    """
    actual_set = set(actual[:k])
    for exp_id in expected:
        if exp_id in actual_set:
            return True
        exp_node = nodes_by_id.get(exp_id)
        if not exp_node:
            continue
        # 1-hop down: children / solutions of expected
        for child_id in exp_node.children_ids + exp_node.solution_ids:
            if child_id in actual_set:
                return True
        # 1-hop up: parent of expected
        if exp_node.parent_id and exp_node.parent_id in actual_set:
            return True
    return False


def run(top_k: int, rerank_top_n: int, gold_path: Path, out_path: Path | None) -> EvalReport:
    gold = _load_gold(gold_path)
    print(f"Loaded {len(gold)} gold queries from {gold_path}\n")

    pool = CohereKeyPool()
    client = QdrantClient(host="localhost", port=6333, check_compatibility=False)
    nodes_by_id = _load_nodes()  # for hierarchical hit computation

    k_values = [1, 3, 5]
    results: list[QueryResult] = []

    for i, row in enumerate(gold, 1):
        qid = row.get("id", f"q{i:03d}")
        query = row["query"]
        vendor = row.get("vendor") or None
        expected = row.get("expected_node_ids", [])

        print(f"[{i}/{len(gold)}] {qid}: {query[:60]}...")

        # Retry loop handles transient rate-limits with a single wait-and-retry
        for attempt in range(2):
            try:
                # ANN-only top-5 (direct searcher call, no reranking)
                ann_hits = _searcher.search(query, pool, client, top_k=5, vendor=vendor)
                ann_ids = [h.node_id for h in ann_hits]

                # Full pipeline: ANN(top_k) → rerank(top_n)
                full_result = retrieve(
                    query,
                    pool=pool,
                    client=client,
                    vendor=vendor,
                    top_k=top_k,
                    rerank_top_n=rerank_top_n,
                )
                reranked_ids = [r.node.node_id for r in full_result.top_nodes]
                top_score = full_result.top_nodes[0].rerank_score if full_result.top_nodes else None
                break  # success
            except CohereExhaustedError:
                if attempt == 0:
                    print(f"  rate-limited — waiting {_RATE_LIMIT_WAIT}s then retrying...")
                    time.sleep(_RATE_LIMIT_WAIT)
                else:
                    print(f"  still rate-limited after wait — skipping query")
                    ann_ids = []
                    reranked_ids = []
                    top_score = None
                    break

        hit_ann5 = _hit_at_k(expected, ann_ids, 5)
        hit_rr5 = _hit_at_k(expected, reranked_ids, 5)
        hier_rr5 = _hierarchical_hit_at_k(expected, reranked_ids, 5, nodes_by_id)
        marker = "✓" if hit_rr5 else ("~" if hier_rr5 else "✗")
        score_str = f"{top_score:.3f}" if top_score is not None else "n/a"
        print(f"  {marker} ann@5={hit_ann5}  exact@5={hit_rr5}  hier@5={hier_rr5}  score={score_str}")
        if not hier_rr5 and expected:
            print(f"  expected={expected}  got={reranked_ids}")

        results.append(QueryResult(
            id=qid,
            query=query,
            vendor=vendor,
            expected_node_ids=expected,
            ann_top5_ids=ann_ids,
            reranked_top5_ids=reranked_ids,
            rerank_top_score=top_score,
        ))

    report = _compute_report(results, k_values, nodes_by_id)
    _print_report(report)

    if out_path:
        _save_report(report, out_path)
        print(f"\nResults saved to {out_path}")

    return report


def _compute_report(
    results: list[QueryResult],
    k_values: list[int],
    nodes_by_id: dict[str, FaultNode] | None = None,
) -> EvalReport:
    n = len(results)
    nodes_by_id = nodes_by_id or {}
    ann_hit: dict[int, float] = {}
    rerank_hit: dict[int, float] = {}
    hier_rerank_hit: dict[int, float] = {}

    for k in k_values:
        ann_hit[k] = sum(
            _hit_at_k(r.expected_node_ids, r.ann_top5_ids, k) for r in results
        ) / n
        rerank_hit[k] = sum(
            _hit_at_k(r.expected_node_ids, r.reranked_top5_ids, k) for r in results
        ) / n
        hier_rerank_hit[k] = sum(
            _hierarchical_hit_at_k(r.expected_node_ids, r.reranked_top5_ids, k, nodes_by_id)
            for r in results
        ) / n

    # Per-vendor hit@5
    by_vendor: dict[str, list[QueryResult]] = {}
    for r in results:
        v = r.vendor or "all"
        by_vendor.setdefault(v, []).append(r)

    vendor_ann5: dict[str, float] = {}
    vendor_rr5: dict[str, float] = {}
    vendor_hier5: dict[str, float] = {}
    for v, vresults in by_vendor.items():
        nv = len(vresults)
        vendor_ann5[v] = sum(_hit_at_k(r.expected_node_ids, r.ann_top5_ids, 5) for r in vresults) / nv
        vendor_rr5[v] = sum(_hit_at_k(r.expected_node_ids, r.reranked_top5_ids, 5) for r in vresults) / nv
        vendor_hier5[v] = sum(
            _hierarchical_hit_at_k(r.expected_node_ids, r.reranked_top5_ids, 5, nodes_by_id)
            for r in vresults
        ) / nv

    return EvalReport(
        n_queries=n,
        k_values=k_values,
        ann_hit=ann_hit,
        rerank_hit=rerank_hit,
        hier_rerank_hit=hier_rerank_hit,
        vendor_ann_hit5=vendor_ann5,
        vendor_rerank_hit5=vendor_rr5,
        vendor_hier_hit5=vendor_hier5,
        per_query=results,
    )


def _print_report(report: EvalReport) -> None:
    print("\n" + "=" * 70)
    print("TRACK 1 — RETRIEVAL PRECISION / RECALL")
    print("=" * 70)
    print(f"Queries evaluated: {report.n_queries}")
    print(f"  ✓ = exact match   ~ = 1-hop match (child/parent)   ✗ = miss\n")

    print(f"{'Metric':<22} {'ANN-only':>10} {'Exact Rerank':>14} {'Hier Rerank':>13}")
    print("-" * 62)
    for k in report.k_values:
        ann = report.ann_hit[k]
        rr = report.rerank_hit[k]
        hier = report.hier_rerank_hit.get(k, 0.0)
        print(f"  hit@{k:<17} {ann:>9.1%} {rr:>13.1%} {hier:>12.1%}")

    print(f"\nPer-vendor hit@5 (reranked):")
    all_vendors = sorted(set(list(report.vendor_ann_hit5) + list(report.vendor_rerank_hit5)))
    for v in all_vendors:
        ann = report.vendor_ann_hit5.get(v, 0.0)
        rr = report.vendor_rerank_hit5.get(v, 0.0)
        hier = report.vendor_hier_hit5.get(v, 0.0)
        n = sum(1 for r in report.per_query if (r.vendor or "all") == v)
        print(f"  {v:<10} n={n:<3} ann={ann:.0%}  exact={rr:.0%}  hier={hier:.0%}")

    hier5 = report.hier_rerank_hit.get(5, 0.0)
    rr5 = report.rerank_hit[5]
    status = "PASS" if hier5 >= 0.80 else "FAIL"
    print(f"\nTarget: hierarchical hit@5 >= 80% — {status} ({hier5:.1%})")
    print(f"        (exact hit@5: {rr5:.1%}  |  ANN hit@5: {report.ann_hit[5]:.1%})")
    print("=" * 70)


def _save_report(report: EvalReport, path: Path) -> None:
    out = {
        "n_queries": report.n_queries,
        "k_values": report.k_values,
        "ann_hit": {str(k): v for k, v in report.ann_hit.items()},
        "rerank_hit": {str(k): v for k, v in report.rerank_hit.items()},
        "hier_rerank_hit": {str(k): v for k, v in report.hier_rerank_hit.items()},
        "vendor_ann_hit5": report.vendor_ann_hit5,
        "vendor_rerank_hit5": report.vendor_rerank_hit5,
        "vendor_hier_hit5": report.vendor_hier_hit5,
        "per_query": [
            {
                "id": r.id,
                "query": r.query,
                "vendor": r.vendor,
                "expected_node_ids": r.expected_node_ids,
                "ann_top5_ids": r.ann_top5_ids,
                "reranked_top5_ids": r.reranked_top5_ids,
                "rerank_top_score": r.rerank_top_score,
                "hit_ann5": _hit_at_k(r.expected_node_ids, r.ann_top5_ids, 5),
                "hit_rerank5": _hit_at_k(r.expected_node_ids, r.reranked_top5_ids, 5),
            }
            for r in report.per_query
        ],
    }
    path.write_text(json.dumps(out, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="Track 1: retrieval precision/recall")
    parser.add_argument("--top-k", type=int, default=40, help="ANN candidates (pre-rerank)")
    parser.add_argument("--rerank-top-n", type=int, default=5, help="Final ranked results")
    parser.add_argument("--gold", type=Path, default=_GOLD_FILE, help="Gold queries JSONL")
    parser.add_argument("--out", type=Path, default=_EVAL_DIR / "track1_results.json",
                        help="Output JSON path")
    args = parser.parse_args()
    run(top_k=args.top_k, rerank_top_n=args.rerank_top_n, gold_path=args.gold, out_path=args.out)


if __name__ == "__main__":
    main()
