"""Text-quality scoring for PyMuPDF extractions.

Produces observability metrics for the OCR pipeline. Every page is processed
by BOTH PyMuPDF and dots.mocr regardless of these scores — they exist to:
  1. Estimate reconciliation difficulty per page
  2. Surface pages where PyMuPDF text is empty/garbage so we know the
     reconciler should weight dots.mocr more heavily
  3. Provide before/after comparison data for QA
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from typing import Optional

import fitz  # PyMuPDF


# ---- Heuristics -------------------------------------------------------

JUNK_CHARS = re.compile(r"[^\w\s.,;:!?()\[\]{}/\\\-+=@#$%&*'\"<>~`|^°±×÷ \t\n]")
HEADER_RX  = re.compile(r"^\s*(?:\d+(?:\.\d+)*\s+|[A-Z][A-Z0-9 \-_/]{3,}$)", re.M)
TABLE_RX   = re.compile(r"(?:\|.*\|.*\|)|(?:\t.*\t)")


@dataclass
class PageQuality:
    page: int
    word_count: int
    char_count: int
    junk_ratio: float
    has_layout_order_ok: bool
    header_count: int
    table_hits: int
    empty: bool
    pymupdf_quality: float                  # 0..1 composite
    reconciliation_difficulty: str          # "easy" | "moderate" | "hard"

    def to_dict(self) -> dict:
        return asdict(self)


def _reading_order_ok(blocks: list) -> bool:
    if len(blocks) < 2:
        return True
    ys = [b[1] for b in blocks]
    out_of_order = sum(1 for a, b in zip(ys, ys[1:]) if b + 20 < a)
    return out_of_order / max(1, len(ys) - 1) < 0.15


def score_page(page: fitz.Page) -> PageQuality:
    """Score one page's PyMuPDF extraction quality."""
    text = page.get_text("text") or ""
    blocks = page.get_text("blocks") or []

    char_count = len(text)
    word_count = len(text.split())
    if char_count == 0:
        return PageQuality(
            page=page.number + 1, word_count=0, char_count=0,
            junk_ratio=0.0, has_layout_order_ok=True,
            header_count=0, table_hits=0, empty=True,
            pymupdf_quality=0.0, reconciliation_difficulty="hard",
        )

    junk_hits = len(JUNK_CHARS.findall(text))
    junk_ratio = junk_hits / char_count
    headers = HEADER_RX.findall(text)
    tables  = TABLE_RX.findall(text)
    order_ok = _reading_order_ok(blocks)

    density_score  = min(1.0, word_count / 150)
    junk_score     = max(0.0, 1.0 - junk_ratio * 5)
    order_score    = 1.0 if order_ok else 0.5
    header_score   = 1.0 if headers else 0.8

    quality = round(
        0.40 * density_score + 0.35 * junk_score
      + 0.15 * order_score   + 0.10 * header_score,
        3,
    )

    # Reconciliation difficulty (NOT a routing decision):
    #   easy     — both sources will likely agree → quick merge
    #   moderate — meaningful disagreement expected → LLM does real work
    #   hard     — PyMuPDF nearly empty/garbage → reconciler relies on dots.mocr
    if quality >= 0.70:
        diff = "easy"
    elif quality >= 0.40:
        diff = "moderate"
    else:
        diff = "hard"

    return PageQuality(
        page=page.number + 1,
        word_count=word_count,
        char_count=char_count,
        junk_ratio=round(junk_ratio, 4),
        has_layout_order_ok=order_ok,
        header_count=len(headers),
        table_hits=len(tables),
        empty=False,
        pymupdf_quality=quality,
        reconciliation_difficulty=diff,
    )


def score_document(pdf_path: str, sample_n: Optional[int] = None,
                   sample_seed: int = 42) -> list[PageQuality]:
    import random
    doc = fitz.open(pdf_path)
    idxs = list(range(doc.page_count))
    if sample_n and sample_n < len(idxs):
        random.Random(sample_seed).shuffle(idxs)
        idxs = sorted(idxs[:sample_n])
    out = [score_page(doc[i]) for i in idxs]
    doc.close()
    return out
