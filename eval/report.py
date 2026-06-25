"""Phase 6 — Evaluation Summary Report.

Aggregates results from all three tracks into a single printable table.
Reads from:
  - eval/track1_results.json   (Track 1 output)
  - eval/ragas_scores.json     (Track 2 output)
  - (Track 3 must be run separately via pytest)

Usage:
    uv run python eval/report.py
    uv run python eval/report.py --track3-result pass   # inject pytest outcome
    uv run python eval/report.py --track3-result fail
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

_EVAL_DIR = Path(__file__).resolve().parent


def _load_track1() -> dict | None:
    path = _EVAL_DIR / "track1_results.json"
    if not path.exists() or path.stat().st_size == 0:
        return None
    return json.loads(path.read_text())


def _load_track2() -> dict | None:
    path = _EVAL_DIR / "ragas_scores.json"
    if not path.exists() or path.stat().st_size == 0:
        return None
    return json.loads(path.read_text())


def _run_track3_check() -> tuple[int, int, bool] | None:
    """Run pytest in collect-only mode to count scenarios, then report from last run."""
    try:
        result = subprocess.run(
            ["uv", "run", "pytest", "eval/track3_regression.py",
             "--collect-only", "-q", "--no-header"],
            capture_output=True, text=True,
            cwd=_EVAL_DIR.parent,
        )
        lines = result.stdout + result.stderr
        # Count test items
        n_tests = sum(1 for line in lines.splitlines() if "::" in line and "test_" in line)
        return n_tests
    except Exception:
        return None


def print_report(track3_result: str | None) -> None:
    t1 = _load_track1()
    t2 = _load_track2()
    t3_scenario_count = _run_track3_check()

    print("\n" + "=" * 70)
    print("  PHASE 6 EVALUATION SUMMARY")
    print("=" * 70)

    # ── Track 1 ──────────────────────────────────────────────────────────────
    print("\nTrack 1 — Retrieval Precision / Recall")
    print("-" * 50)
    if t1:
        n = t1.get("n_queries", "?")
        rr = t1.get("rerank_hit", {})
        ann = t1.get("ann_hit", {})
        hier = t1.get("hier_rerank_hit", {})

        hit1_rr = rr.get("1", rr.get(1, 0.0))
        hit3_rr = rr.get("3", rr.get(3, 0.0))
        hit5_rr = rr.get("5", rr.get(5, 0.0))
        hit5_hier = hier.get("5", hier.get(5, hit5_rr))  # fallback to exact if not stored
        hit5_ann = ann.get("5", ann.get(5, 0.0))
        delta_ann_to_hier = hit5_hier - hit5_ann

        status = "PASS" if hit5_hier >= 0.80 else "FAIL"
        sign = "+" if delta_ann_to_hier >= 0 else ""
        print(f"  Queries:              {n}")
        print(f"  hit@1  (exact rerank): {hit1_rr:.1%}")
        print(f"  hit@3  (exact rerank): {hit3_rr:.1%}")
        print(f"  hit@5  (exact rerank): {hit5_rr:.1%}")
        print(f"  hit@5  (hierarch±1):   {hit5_hier:.1%}  [{status}]  (target ≥ 80%)")
        print(f"  hit@5  (ANN only):     {hit5_ann:.1%}")
        print(f"  reranking delta:       {sign}{delta_ann_to_hier:.1%}")

        vendors = t1.get("vendor_hier_hit5", t1.get("vendor_rerank_hit5", {}))
        if vendors:
            print(f"\n  Per-vendor hier hit@5:")
            for v, score in sorted(vendors.items()):
                bar = "█" * int(score * 20)
                print(f"    {v:<10} {score:.1%}  {bar}")
    else:
        print("  (no results — run: make eval-track1)")

    # ── Track 2 ──────────────────────────────────────────────────────────────
    print("\nTrack 2 — Ragas Metrics")
    print("-" * 50)
    if t2:
        n = t2.get("n_samples", "?")
        scores = t2.get("scores", {})
        print(f"  Samples: {n}")
        targets = {"faithfulness": 0.70, "answer_relevancy": 0.70, "context_recall": 0.70}
        all_pass = True
        for metric, score in scores.items():
            target = targets.get(metric, 0.70)
            if isinstance(score, float) and math.isnan(score):
                all_pass = False
                print(f"  {metric:<25} nan    (target >= {target:.2f})  [ERROR]")
            else:
                status = "PASS" if score >= target else "FAIL"
                if score < target:
                    all_pass = False
                bar = "█" * int(score * 20)
                print(f"  {metric:<25} {score:.3f}  {bar}  [{status}]")
        overall = "PASS" if all_pass else "FAIL"
        print(f"\n  Overall Track 2: {overall}")
    else:
        print("  (no results — run: make eval-track2)")

    # ── Track 3 ──────────────────────────────────────────────────────────────
    print("\nTrack 3 — Regression Suite")
    print("-" * 50)
    n_scen = t3_scenario_count or len(_load_scenarios())
    if track3_result == "pass":
        print(f"  {n_scen}/{n_scen} scenarios passed  [PASS]")
    elif track3_result == "fail":
        print(f"  SOME scenarios FAILED  [FAIL]")
        print("  Run: make eval-track3 for details")
    else:
        print(f"  {n_scen} scenarios defined — not yet run")
        print("  Run: make eval-track3")

    # ── Overall ───────────────────────────────────────────────────────────────
    print("\n" + "=" * 70)
    print("  HOW TO RUN ALL TRACKS:")
    print("  make eval-seed      # generate + review gold queries")
    print("  make eval-track1    # retrieval precision/recall")
    print("  make eval-track2    # Ragas faithfulness/relevance/recall")
    print("  make eval-track3    # regression suite (pytest)")
    print("=" * 70 + "\n")


def _load_scenarios() -> list:
    try:
        sys.path.insert(0, str(_EVAL_DIR))
        from scenarios import SCENARIOS
        return SCENARIOS
    except ImportError:
        return []


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase 6 evaluation summary report")
    parser.add_argument(
        "--track3-result",
        choices=["pass", "fail"],
        default=None,
        help="Inject Track 3 outcome (from pytest exit code)",
    )
    args = parser.parse_args()
    print_report(track3_result=args.track3_result)


if __name__ == "__main__":
    main()
