"""Read the question together with each page that the search found, and score how well they fit.

The search compares words and vectors that were made before the question was known. A reranker is slower but more exact: it
reads both texts at once. It runs on this computer and needs no Ollama. Download it once: python -m manualchat.rerank
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-v2-m3-int8")
FOLDER = os.getenv("RERANK_FOLDER", "data/rerankers")


@lru_cache(maxsize=1)
def load(download=False):
    """The model, or None when it is not on this computer."""
    if not download and not Path(FOLDER).exists():
        return None
    try:
        from fastembed.rerank.cross_encoder import TextCrossEncoder
        return TextCrossEncoder(MODEL, cache_dir=FOLDER, local_files_only=not download)
    except Exception:      # not installed, not downloaded or damaged: the assistant also works without it
        if download:
            raise
        return None


def page_text(library, page):
    """What the reranker reads of a page: what its last figure shows, then its heading and text."""
    text = next((f"{p.heading}\n{p.text}"[:2500] for p in library.pages if (p.document, p.number) == page), "")
    for f in library.figures:
        if (f.document, f.page) == page:
            text = f"{f.description[:700]}\n{text}"[:3000]
    shown = next((p.pictures for p in library.pages if (p.document, p.number) == page), "")
    return f"{text}\n{shown[:500]}".strip()


def score(question, library, query, document, vector, each=10):
    """A score for each of the best pages by text and by figures, or None without a reranker. Higher is better."""
    model = load() if vector is not None else None
    if model is None:
        return None
    texts = library.ranked("passages", library.passages, library.text.scores(query), document, vector)
    figures = library.ranked("figures", library.figures, library.figure.scores(query), document, vector)
    by_text = dict.fromkeys((library.passages[i].document, library.passages[i].page) for i in texts)
    by_figure = dict.fromkeys((library.figures[i].document, library.figures[i].page) for i in figures)
    pages = list(dict.fromkeys([*list(by_text)[:each], *list(by_figure)[:each]]))
    return dict(zip(pages, map(float, model.rerank(question, [page_text(library, p) for p in pages], batch_size=4)), strict=True)) if pages else None


if __name__ == "__main__":
    print(f"Downloading {MODEL}")
    load(download=True)
    print("The reranker is ready.")
