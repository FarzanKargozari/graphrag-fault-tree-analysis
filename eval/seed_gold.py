"""Phase 6 — Track 1 seed helper.

Samples matchable nodes from the unified fault graph, generates natural-language
symptom queries via Cohere chat, and writes candidates to
eval/gold_queries_candidates.jsonl for human review.

Usage:
    uv run python eval/seed_gold.py [--count 40] [--out eval/gold_queries_candidates.jsonl]

After running, review the candidates file:
  - Keep the ones that look like real technician queries
  - Set "approved": true
  - Copy approved rows (or use --finalize flag) to eval/gold_queries.jsonl
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

# Ensure src/ is importable when running as a script outside the package
_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from gfta.ocr.cohere_pool import CohereExhaustedError, CohereKeyPool
from gfta.schemas.node import FaultGraph, FaultNode, NodeType

_PROCESSED = _ROOT / "data" / "processed"
_UNIFIED_GRAPH = _PROCESSED / "unified_fault_graph.json"
_EVAL_DIR = _ROOT / "eval"

_MODEL = "command-a-03-2025"

_SYSTEM_PROMPT = (
    "You are an experienced factory maintenance technician. "
    "You write natural-language fault queries for a troubleshooting system."
)

_USER_PROMPT = """\
Given this fault node from an industrial machine manual:

  Title: {title}
  Machine: {vendor} {machine}
  Description: {description}
  Symptoms: {symptoms}

Write a single natural-language query (1–2 sentences) that a factory technician
would type when they observe this problem. Requirements:
- Use technician vocabulary, not the exact title words
- Describe observable symptoms, not the fault name
- Do NOT include the solution
- Keep it under 30 words

Output only the query text, nothing else."""


def _load_graph() -> list[FaultNode]:
    data = json.loads(_UNIFIED_GRAPH.read_text())
    graph = FaultGraph.model_validate(data)
    return graph.nodes


def _sample_nodes(nodes: list[FaultNode], count: int) -> list[FaultNode]:
    """Sample matchable nodes proportional to vendor size, preferring depth 1-2."""
    matchable = [n for n in nodes if n.is_matchable and n.depth <= 2]

    # Group by vendor
    by_vendor: dict[str, list[FaultNode]] = {}
    for n in matchable:
        v = n.machine_context.vendor
        by_vendor.setdefault(v, []).append(n)

    vendors = list(by_vendor.keys())
    n_vendors = len(vendors)
    per_vendor = max(1, count // n_vendors)

    sampled: list[FaultNode] = []
    for v, vnodes in by_vendor.items():
        take = min(per_vendor, len(vnodes))
        # Prefer depth-1 nodes first
        depth1 = [n for n in vnodes if n.depth == 1]
        depth2 = [n for n in vnodes if n.depth == 2]
        chosen = depth1[:take]
        if len(chosen) < take:
            chosen += random.sample(depth2, min(take - len(chosen), len(depth2)))
        sampled.extend(chosen)

    # Pad to count if needed
    remaining = [n for n in matchable if n not in sampled]
    random.shuffle(remaining)
    sampled += remaining[: max(0, count - len(sampled))]
    return sampled[:count]


def _generate_query(pool: CohereKeyPool, node: FaultNode) -> str | None:
    symptoms_str = "; ".join(node.symptoms) if node.symptoms else "not specified"
    prompt = _USER_PROMPT.format(
        title=node.title,
        vendor=node.machine_context.vendor,
        machine=node.machine_context.machine,
        description=node.description[:300] if node.description else "No description",
        symptoms=symptoms_str,
    )
    return pool.chat(
        model=_MODEL,
        messages=[
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
    )


def run(count: int, out_path: Path, finalize: bool) -> None:
    print(f"Loading unified fault graph from {_UNIFIED_GRAPH}...")
    nodes = _load_graph()
    print(f"  {len(nodes)} total nodes loaded")

    sampled = _sample_nodes(nodes, count)
    print(f"  {len(sampled)} nodes sampled for query generation\n")

    pool = CohereKeyPool()
    candidates: list[dict] = []

    for i, node in enumerate(sampled, 1):
        print(f"[{i}/{len(sampled)}] {node.machine_context.vendor} | {node.node_id}")
        try:
            query = _generate_query(pool, node)
        except CohereExhaustedError as e:
            print(f"  ERROR: Cohere exhausted — {e}")
            print("  Stopping early. Already-generated candidates saved.")
            break

        if query:
            query = query.strip().strip('"').strip()
            print(f"  → {query}")
        else:
            query = f"[FAILED] {node.title}"
            print(f"  → (generation failed, placeholder written)")

        candidate = {
            "id": f"gt_{i:03d}",
            "node_id": node.node_id,
            "vendor": node.machine_context.vendor,
            "machine": node.machine_context.machine,
            "node_title": node.title,
            "depth": node.depth,
            "node_type": node.node_type.value,
            "proposed_query": query,
            "approved": False,
            "notes": "",
        }
        candidates.append(candidate)

    out_path.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in candidates) + "\n"
    )
    print(f"\nWrote {len(candidates)} candidates to {out_path}")
    print("\nNext steps:")
    print(f"  1. Review {out_path}")
    print('     For each good query, set "approved": true and fill "notes" with page ref')
    print(f"  2. Run: python eval/seed_gold.py --finalize (copies approved → gold_queries.jsonl)")
    print("     OR manually copy approved rows to eval/gold_queries.jsonl")

    if finalize:
        _finalize(out_path)


def _finalize(candidates_path: Path) -> None:
    """Copy approved candidates to gold_queries.jsonl with the gold schema."""
    gold_path = _EVAL_DIR / "gold_queries.jsonl"
    approved: list[dict] = []
    for line in candidates_path.read_text().splitlines():
        row = json.loads(line)
        if row.get("approved"):
            gold_row = {
                "id": row["id"],
                "query": row["proposed_query"],
                "vendor": row["vendor"],
                "expected_node_ids": [row["node_id"]],
                "expected_solution_ids": [],
                "notes": row.get("notes", ""),
            }
            approved.append(gold_row)

    existing: list[dict] = []
    if gold_path.exists() and gold_path.stat().st_size > 0:
        for line in gold_path.read_text().splitlines():
            if line.strip():
                existing.append(json.loads(line))

    # Merge: existing IDs win (don't overwrite hand-edited entries)
    existing_ids = {r["id"] for r in existing}
    new_entries = [r for r in approved if r["id"] not in existing_ids]
    all_entries = existing + new_entries

    gold_path.write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in all_entries) + "\n"
    )
    print(f"\nFinalized: {len(new_entries)} new entries added to {gold_path}")
    print(f"Total in gold_queries.jsonl: {len(all_entries)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate gold query candidates for Phase 6 eval")
    parser.add_argument("--count", type=int, default=40, help="How many candidates to generate")
    parser.add_argument(
        "--out", type=Path,
        default=_EVAL_DIR / "gold_queries_candidates.jsonl",
        help="Output path for candidates",
    )
    parser.add_argument(
        "--finalize", action="store_true",
        help="After generation, copy approved=true rows to gold_queries.jsonl",
    )
    parser.add_argument("--seed", type=int, default=42, help="Random seed for sampling")
    args = parser.parse_args()

    random.seed(args.seed)
    run(count=args.count, out_path=args.out, finalize=args.finalize)


if __name__ == "__main__":
    main()

