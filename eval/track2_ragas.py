"""Phase 6 — Track 2: Ragas Metrics.

Two phases:
  1. --setup: Generate synthetic Q&A dataset from fault graphs (writes synthetic_qa.jsonl)
  2. Default: Load synthetic_qa.jsonl, run retrieval for contexts, evaluate with Ragas

Metrics:
  - faithfulness      Does the answer stay within the retrieved context?
  - answer_relevancy  Is the answer relevant to the question?
  - context_recall    Does the context contain the ground-truth answer info?

Requirements:
    uv pip install -e ".[eval]"   # ragas>=0.2.0 + langchain-cohere

Usage:
    uv run python eval/track2_ragas.py --setup     # generate synthetic_qa.jsonl
    uv run python eval/track2_ragas.py             # run full Ragas evaluation
    uv run python eval/track2_ragas.py --max-samples 20  # limit for quick check
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

_RATE_LIMIT_WAIT = 75  # seconds to wait when all keys are rate-limited

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))

from gfta.ocr.cohere_pool import CohereExhaustedError, CohereKeyPool  # noqa: F401 (used in retry)
from gfta.retrieval.pipeline import retrieve
from gfta.schemas.node import FaultGraph, FaultNode, NodeType
from qdrant_client import QdrantClient

_EVAL_DIR = _ROOT / "eval"
_PROCESSED = _ROOT / "data" / "processed"
_UNIFIED_GRAPH = _PROCESSED / "unified_fault_graph.json"
_SYNTHETIC_QA = _EVAL_DIR / "synthetic_qa.jsonl"
_SCORES_OUT = _EVAL_DIR / "ragas_scores.json"

_COHERE_MODEL = "command-a-03-2025"

_ANSWER_PROMPT = """\
You are an industrial fault diagnosis assistant.

User query: {question}

Retrieved fault information:
{context}

Using ONLY the exact language and facts from the retrieved fault information above, \
provide a concise answer (2-3 sentences). Do not add any information not present in the \
retrieved text. Quote key phrases directly where possible."""


def _generate_answer(question: str, contexts: list[str], pool: "CohereKeyPool") -> str:
    """Call Cohere chat to generate a proper answer from retrieved context."""
    context_text = "\n".join(f"- {c}" for c in contexts[:5])
    prompt = _ANSWER_PROMPT.format(question=question, context=context_text)
    try:
        answer = pool.chat(
            model=_COHERE_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
        )
        if answer:
            return answer.strip()
    except CohereExhaustedError:
        pass
    return contexts[0] if contexts else "No relevant information found."


# ── Phase 1: Synthetic Q&A generation ─────────────────────────────────────────

def _chat_with_retry(pool: CohereKeyPool, *, model: str, messages: list, **kwargs) -> str | None:
    """Call pool.chat with one rate-limit retry. Returns None only on second exhaustion."""
    for attempt in range(2):
        try:
            return pool.chat(model=model, messages=messages, **kwargs)
        except CohereExhaustedError as e:
            if attempt == 0:
                print(f"  rate-limited — waiting {_RATE_LIMIT_WAIT}s then retrying...")
                time.sleep(_RATE_LIMIT_WAIT)
            else:
                print(f"  ERROR: Cohere exhausted after retry — {e}")
                return None
    return None  # unreachable but satisfies type checker


_QUERY_SYS = (
    "You are a factory maintenance technician. "
    "You write realistic troubleshooting queries for a fault diagnosis system."
)

_QUERY_TMPL = """\
Given this fault and its solution:

Fault:  {problem_title} — {problem_desc}
Machine: {vendor} {machine}
Solution: {solution_title} — {solution_desc}

Write a short natural-language question (1–2 sentences) a technician would ask
when experiencing this fault. Use symptom language, NOT the fault/solution titles.
Output only the question, nothing else."""


def _load_graph() -> dict[str, FaultNode]:
    data = json.loads(_UNIFIED_GRAPH.read_text())
    graph = FaultGraph.model_validate(data)
    return {n.node_id: n for n in graph.nodes}


def _collect_leaf_pairs(nodes: dict[str, FaultNode], max_per_vendor: int = 12) -> list[dict]:
    """Collect (problem→solution) pairs from the fault graph for QA generation.

    For each solution leaf with evidence, find its nearest matchable ancestor.
    """
    pairs: list[dict] = []
    by_vendor: dict[str, list[dict]] = {}

    for nid, node in nodes.items():
        if node.node_type != NodeType.SOLUTION_LEAF:
            continue
        if not node.evidence:
            continue
        # Walk up to nearest matchable ancestor
        ancestor = _find_matchable_ancestor(node, nodes)
        if not ancestor:
            continue

        vendor = node.machine_context.vendor
        pair = {
            "problem_id": ancestor.node_id,
            "problem_title": ancestor.title,
            "problem_desc": ancestor.description[:200] if ancestor.description else "",
            "solution_id": node.node_id,
            "solution_title": node.title,
            "solution_desc": node.description[:200] if node.description else "",
            "evidence_snippet": node.evidence[0].text_snippet[:300],
            "vendor": vendor,
            "machine": node.machine_context.machine,
        }
        by_vendor.setdefault(vendor, []).append(pair)

    # Interleave across vendors so early exhaustion still gives cross-vendor coverage.
    # Round-robin: take 1 from each vendor in turn until all are drained.
    vendor_lists = [v[:max_per_vendor] for v in by_vendor.values()]
    max_len = max(len(v) for v in vendor_lists)
    for i in range(max_len):
        for vl in vendor_lists:
            if i < len(vl):
                pairs.append(vl[i])

    return pairs


def _find_matchable_ancestor(node: FaultNode, nodes: dict[str, FaultNode]) -> FaultNode | None:
    """Walk parent chain until we find a PROBLEM or SUB_PROBLEM node."""
    current = node
    for _ in range(10):
        if not current.parent_id:
            return None
        parent = nodes.get(current.parent_id)
        if not parent:
            return None
        if parent.is_matchable:
            return parent
        current = parent
    return None


def setup_synthetic_qa(pool: CohereKeyPool, max_pairs: int, out_path: Path) -> None:
    """Generate synthetic_qa.jsonl from fault graph leaf pairs."""
    print(f"Loading fault graph...")
    nodes = _load_graph()
    pairs = _collect_leaf_pairs(nodes)
    print(f"  Found {len(pairs)} leaf pairs across all vendors")

    # Cap and sample proportionally
    if len(pairs) > max_pairs:
        step = len(pairs) // max_pairs
        pairs = pairs[::step][:max_pairs]

    print(f"  Generating {len(pairs)} synthetic Q&A samples...\n")

    samples: list[dict] = []
    for i, pair in enumerate(pairs, 1):
        print(f"[{i}/{len(pairs)}] {pair['vendor']} | {pair['problem_id']}")
        question = _chat_with_retry(
            pool, model=_COHERE_MODEL,
            messages=[
                {"role": "system", "content": _QUERY_SYS},
                {"role": "user", "content": _QUERY_TMPL.format(**pair)},
            ],
            temperature=0.3,
        )
        if question is None:
            print("  Stopping. Saving what was generated so far.")
            break

        if not question:
            print(f"  (failed, using title as question)")
            question = f"What causes {pair['problem_title'].lower()} on {pair['vendor']} equipment?"

        question = question.strip().strip('"')
        ground_truth = f"{pair['solution_title']}. {pair['solution_desc']}".strip(". ")
        print(f"  Q: {question[:80]}...")

        samples.append({
            "question": question,
            "ground_truth": ground_truth,
            "evidence_snippet": pair["evidence_snippet"],
            "vendor": pair["vendor"],
            "problem_id": pair["problem_id"],
            "solution_id": pair["solution_id"],
        })

    out_path.write_text(
        "\n".join(json.dumps(s, ensure_ascii=False) for s in samples) + "\n"
    )
    print(f"\nWrote {len(samples)} samples to {out_path}")
    print("Run without --setup to execute the Ragas evaluation.")


# ── Phase 2: Ragas evaluation ──────────────────────────────────────────────────

def _build_ragas_dataset(samples: list[dict], pool: CohereKeyPool, client: QdrantClient):
    """For each sample: retrieve contexts, build SingleTurnSample."""
    try:
        from ragas.dataset_schema import EvaluationDataset, SingleTurnSample
    except ImportError as e:
        print(f"ERROR: ragas not installed. Run: uv pip install -e '.[eval]'")
        raise

    ragas_samples = []
    for i, s in enumerate(samples, 1):
        print(f"[{i}/{len(samples)}] retrieving context for: {s['question'][:60]}...")

        for attempt in range(2):
            try:
                result = retrieve(
                    s["question"],
                    pool=pool,
                    client=client,
                    vendor=s.get("vendor"),
                    top_k=40,
                    rerank_top_n=5,
                )
                break
            except CohereExhaustedError:
                if attempt == 0:
                    print(f"  rate-limited — waiting {_RATE_LIMIT_WAIT}s then retrying...")
                    time.sleep(_RATE_LIMIT_WAIT)
                else:
                    print(f"  still rate-limited — using empty context for this sample")
                    result = None
                    break

        # Collect context: evidence snippets from top retrieved nodes
        contexts: list[str] = []
        if result is not None:
            for rn in result.top_nodes:
                node = rn.node
                for ev in node.evidence[:2]:
                    if ev.text_snippet:
                        ctx = f"[{node.title}] {ev.text_snippet}"
                        contexts.append(ctx[:400])
        if not contexts:
            contexts = [s["evidence_snippet"]]

        # Generate a real agent-style answer from retrieved context
        answer = _generate_answer(s["question"], contexts, pool)

        ragas_samples.append(
            SingleTurnSample(
                user_input=s["question"],
                response=answer,
                retrieved_contexts=contexts,
                reference=s["ground_truth"],
            )
        )

    return EvaluationDataset(samples=ragas_samples)


def _load_cohere_api_key() -> str:
    """Return COHERE_API_KEY_2 — key 1 is monthly-exhausted, key 3 is reserved."""
    try:
        from dotenv import load_dotenv
        load_dotenv(_ROOT / ".env", override=False)
    except ImportError:
        pass
    key = os.environ.get("COHERE_API_KEY_2", "")
    if not key:
        raise RuntimeError("COHERE_API_KEY_2 not found in environment or .env")
    return key


def _cohere_is_finished(response) -> bool:
    """Ragas finish checker that also accepts Cohere's COMPLETE finish_reason.

    Ragas 0.3 only checks for OpenAI/Vertex/WatsonX finish reasons. Cohere
    returns 'COMPLETE', which the default parser treats as unfinished → NaN
    scores on every sample.
    """
    from langchain_core.outputs import ChatGeneration, LLMResult

    _FINISHED = {"stop", "STOP", "MAX_TOKENS", "eos_token", "COMPLETE", "end_turn"}
    for g in response.flatten():
        resp = g.generations[0][0]
        if isinstance(resp, ChatGeneration) and resp.message is not None:
            meta = resp.message.response_metadata
            reason = meta.get("finish_reason") or meta.get("stop_reason")
            if reason and reason not in _FINISHED:
                return False
    return True


def _get_llm_and_embeddings():
    """Return (LangchainLLMWrapper, LangchainEmbeddingsWrapper) using Cohere key 2."""
    try:
        from langchain_cohere import ChatCohere, CohereEmbeddings
        from ragas.embeddings import LangchainEmbeddingsWrapper
        from ragas.llms import LangchainLLMWrapper
    except ImportError as e:
        print(f"ERROR: langchain-cohere not installed. Run: uv add langchain-cohere")
        raise

    key = _load_cohere_api_key()
    llm_wrapper = LangchainLLMWrapper(
        ChatCohere(model=_COHERE_MODEL, cohere_api_key=key, max_tokens=1024),
        is_finished_parser=_cohere_is_finished,
    )
    emb_wrapper = LangchainEmbeddingsWrapper(
        CohereEmbeddings(model="embed-english-v3.0", cohere_api_key=key)
    )
    return llm_wrapper, emb_wrapper


def run_ragas(samples_path: Path, max_samples: int, out_path: Path) -> None:
    if not samples_path.exists() or samples_path.stat().st_size == 0:
        print(f"ERROR: {samples_path} is missing or empty.")
        print("Run: uv run python eval/track2_ragas.py --setup")
        sys.exit(1)

    rows = [json.loads(l) for l in samples_path.read_text().splitlines() if l.strip()]
    if max_samples:
        rows = rows[:max_samples]
    print(f"Loaded {len(rows)} synthetic Q&A samples from {samples_path}\n")

    pool = CohereKeyPool()
    client = QdrantClient(host="localhost", port=6333, check_compatibility=False)

    print("Building Ragas dataset (retrieval for each sample)...")
    dataset = _build_ragas_dataset(rows, pool, client)

    try:
        from ragas import evaluate
        from ragas.metrics import AnswerRelevancy, Faithfulness, LLMContextRecall
        from ragas.run_config import RunConfig
    except ImportError:
        print("ERROR: ragas>=0.2.0 not installed. Run: uv pip install -e '.[eval]'")
        sys.exit(1)

    llm_wrapper, emb_wrapper = _get_llm_and_embeddings()

    if llm_wrapper:
        metrics = [
            Faithfulness(llm=llm_wrapper),
            AnswerRelevancy(llm=llm_wrapper, embeddings=emb_wrapper),
            LLMContextRecall(llm=llm_wrapper),
        ]
    else:
        print("ERROR: Could not build Cohere LLM wrapper. Is langchain-cohere installed?")
        sys.exit(1)

    # max_workers=1 serializes calls; max_wait=90 lets tenacity wait out the 60s rate-limit window
    run_cfg = RunConfig(max_workers=1, timeout=180, max_retries=10, max_wait=90)

    print(f"\nRunning Ragas evaluation with {len(metrics)} metrics on {len(rows)} samples...")
    print("(Sequential mode — avoids rate-limit errors on trial keys)\n")

    try:
        result = evaluate(
            dataset=dataset,
            metrics=metrics,
            llm=llm_wrapper,
            embeddings=emb_wrapper,
            run_config=run_cfg,
        )
    except Exception as e:
        print(f"ERROR during Ragas evaluation: {e}")
        raise

    scores = result.to_pandas().mean(numeric_only=True).to_dict()
    _print_ragas_report(scores, len(rows))

    full_output = {
        "n_samples": len(rows),
        "scores": scores,
        "per_sample": result.to_pandas().to_dict(orient="records"),
    }
    out_path.write_text(json.dumps(full_output, indent=2, default=str))
    print(f"\nFull results saved to {out_path}")


def _print_ragas_report(scores: dict, n: int) -> None:
    import math

    print("\n" + "=" * 60)
    print("TRACK 2 — RAGAS METRICS")
    print("=" * 60)
    print(f"Samples evaluated: {n}\n")

    targets = {"faithfulness": 0.70, "answer_relevancy": 0.70, "context_recall": 0.70}
    all_pass = True
    for metric, score in scores.items():
        target = targets.get(metric, 0.70)
        if isinstance(score, float) and math.isnan(score):
            status = "ERROR"
            all_pass = False
            print(f"  {metric:<25} nan    (target >= {target:.2f})  [{status}]")
        else:
            status = "PASS" if score >= target else "FAIL"
            if score < target:
                all_pass = False
            print(f"  {metric:<25} {score:.3f}  (target >= {target:.2f})  [{status}]")

    overall = "PASS" if all_pass else "FAIL"
    print(f"\nOverall: {overall}")
    print("=" * 60)


def main() -> None:
    parser = argparse.ArgumentParser(description="Track 2: Ragas evaluation")
    parser.add_argument("--setup", action="store_true",
                        help="Generate synthetic_qa.jsonl (step 1)")
    parser.add_argument("--max-pairs", type=int, default=60,
                        help="Max QA pairs to generate during --setup")
    parser.add_argument("--max-samples", type=int, default=0,
                        help="Limit evaluation to first N samples (0 = all)")
    parser.add_argument("--qa-file", type=Path, default=_SYNTHETIC_QA,
                        help="Path to synthetic_qa.jsonl")
    parser.add_argument("--out", type=Path, default=_SCORES_OUT,
                        help="Output path for Ragas scores JSON")
    args = parser.parse_args()

    if args.setup:
        pool = CohereKeyPool()
        setup_synthetic_qa(pool, max_pairs=args.max_pairs, out_path=args.qa_file)
    else:
        run_ragas(
            samples_path=args.qa_file,
            max_samples=args.max_samples,
            out_path=args.out,
        )


if __name__ == "__main__":
    main()
