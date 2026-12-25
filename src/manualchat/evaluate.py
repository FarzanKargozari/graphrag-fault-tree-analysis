"""Measure the assistant on questions with known pages: python -m manualchat.evaluate eval/manualchat/sample_questions.jsonl"""
import argparse
import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import ollama
from .answer import answer, route
from .build import DEFAULT
from .index import Library


def pages_of(result):
    """The pages that an answer points to, best first."""
    if result.kind == "figure":
        return [(result.figure.document, result.figure.page)]
    if result.tree:
        return [(result.tree.document, result.tree.root.page)]
    return [(s.document, s.page) for s in result.sources]


def passed(item, result):
    """Right kind of answer and right place: the figure or fault itself, or a gold page among the sources of a text."""
    if item["kind"] == "none" or result.kind != item["kind"]:
        return result.kind == item["kind"]
    gold = {(item["document"], p) for p in item["pages"]}
    return bool(gold & set(pages_of(result)))


def shown_first(item, result):
    """Is the page that the user sees first a right one, whatever the type of the answer? No page is right for an unknown topic."""
    pages = pages_of(result)[:1]
    return not pages if item["kind"] == "none" else bool(pages) and pages[0] in {(item["document"], p) for p in item["pages"]}


def run(library, items, use_model=False, mode="auto"):
    rows = []
    for item in items:
        start = time.perf_counter()
        result = answer(item["question"], library, mode=mode, use_model=use_model)
        rows.append({"question": item["question"], "expected": item["kind"], "got": result.kind, "passed": passed(item, result), "shown": shown_first(item, result),
                     "pages": [f"{d}, page {p}" for d, p in pages_of(result)], "seconds": round(time.perf_counter() - start, 2),
                     "facts": (all(f.lower() in result.text.lower() for f in item["facts"]) if result.by_model and item["facts"] else None),
                     "answer": result.text if result.by_model else ""})
        if use_model:
            print(f"{len(rows)} of {len(items)} questions", end="\r", flush=True)
    return rows


def retrieval(library, items, use_vectors, links):
    """Share of text questions with a gold page at rank 1, and within the first five passages."""
    hits = Counter()
    asked = [i for i in items if i["kind"] == "text"]
    for item in asked:
        vector = ollama.embed([item["question"]], "query")[0] if use_vectors else None
        gold = {(item["document"], p) for p in item["pages"]}
        found = [(p.document, p.page) in gold for p in library.search(item["question"], top=5, query_vector=vector, links=links)]
        hits["1"] += any(found[:1])
        hits["5"] += any(found)
    return {k: f"{hits[k]}/{len(asked)}" for k in ("1", "5")}


def tree_support(library):
    """How many nodes of the fault trees have at least 95% of their words on the page that they name."""
    page = {(p.document, p.number): set(re.findall(r"\w+", p.text.lower())) for p in library.pages}
    good, bad = 0, []
    for tree in library.trees:
        for node in tree.root.walk():
            words = re.findall(r"\w+", node.title.lower())
            if sum(w in page.get((tree.document, node.page), ()) for w in words) >= 0.95 * len(words):
                good += 1
            else:
                bad.append((tree.title, node.page, node.title))
    return good, bad


def question_vectors(library, items):
    """The embeddings of the questions, to study the search later without Ollama. Both forms: as asked, and without the manual's name."""
    asked = [i["question"] for i in items]
    return {"questions": np.array(asked), "asked": ollama.embed(asked, "query"),
            "focused": ollama.embed([library.focus(q)[1] for q in asked], "query")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions")
    parser.add_argument("--index", default=DEFAULT)
    parser.add_argument("--model", action="store_true", help="Also use the models in Ollama")
    parser.add_argument("--mode", default="auto", choices=["auto", "text", "figure", "fault"], help="Fix the type of answer")
    parser.add_argument("--out", help="Save every answer to this JSON file")
    args = parser.parse_args()
    library = Library.load(args.index)
    items = [json.loads(line) for line in Path(args.questions).read_text().splitlines() if line.strip()]
    rows = run(library, items, args.model, args.mode)
    groups = defaultdict(list)
    for row in rows:
        groups[row["expected"]].append(row["passed"])
    print("Correct kind of answer and correct page")
    for kind, values in groups.items():
        print(f"  {kind:7} {sum(values)}/{len(values)}")
    print(f"  {'all':7} {sum(r['passed'] for r in rows)}/{len(rows)}")
    print(f"Right page shown first, whatever the type of answer: {sum(r['shown'] for r in rows)}/{len(rows)}")
    routed = sum(route(i["question"], library) == i["kind"] for i in items if i["kind"] != "none")
    print(f"Kind of question recognised: {routed}/{sum(i['kind'] != 'none' for i in items)}")
    facts = [r["facts"] for r in rows if r["facts"] is not None]
    if facts:
        print(f"Written answers with the expected fact: {sum(facts)}/{len(facts)}")
    print("Page search for text questions (rank 1, rank 5)")
    modes = [("words", False, False), ("words and links", False, True)]
    if args.model and library.vectors:
        modes += [("words, meaning and links", True, True)]
    for name, vectors, links in modes:
        print(f"  {name:25} {' '.join(retrieval(library, items, vectors, links).values())}")
    good, bad = tree_support(library)
    print(f"Fault tree nodes whose words are on their source page: {good}/{good + len(bad)}")
    for row in rows:
        if not row["passed"]:
            print(f"MISSED ({row['expected']}, got {row['got']}): {row['question']} -> {row['pages'][:3]}")
    if args.out:
        if args.model:
            np.savez(Path(args.out).with_suffix(".npz"), **question_vectors(library, items))
        Path(args.out).write_text(json.dumps(rows, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
