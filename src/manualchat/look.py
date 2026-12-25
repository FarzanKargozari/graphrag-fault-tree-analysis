"""Look at the pages themselves when the reranker cannot decide between figures.

Pages of a manual can have almost the same text while their pictures differ. The vision model sees each of the close pages and
says whether it answers the question. How sure it is, as a log-odds value, is added to the score of the page.
"""
from __future__ import annotations

import math
from pathlib import Path

import pymupdf

from . import ollama
from .reader import document_name

CLOSE = 1.5      # pages within this score of the best one are looked at
PROMPT = "A technician asks: {}\nDoes this manual page show the answer? Reply with yes or no only."


def picture(source, page, side=1000):
    """The page as a PNG image, or None when its PDF file is not there."""
    file = next((f for f in Path(source).glob("*.pdf") if document_name(f) == page[0]), None) if source else None
    if file is None:
        return None
    with pymupdf.open(file) as pdf:
        sheet = pdf[page[1] - 1]
        zoom = side / max(sheet.rect.width, sheet.rect.height)
        return sheet.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")


def decide(question, scores, source, top=3):
    """The best page of a {page: score} table, after a look at the pages that are close to it."""
    order = sorted(scores, key=lambda p: -scores[p])[:top]
    close = [p for p in order if scores[p] >= scores[order[0]] - CLOSE]
    if len(close) < 2:
        return order[0]
    images = [picture(source, p) for p in close]
    if None in images:
        return order[0]
    try:
        chance = [ollama.yes_or_no(PROMPT.format(question), image) for image in images]
    except ollama.NotRunning:
        return order[0]
    total = {p: scores[p] + math.log((yes + 1e-4) / (no + 1e-4)) for p, (yes, no) in zip(close, chance, strict=True)}
    return max(close, key=total.get)
