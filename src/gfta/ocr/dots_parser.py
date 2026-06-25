"""Parse dots.mocr layout JSON output into structured artifacts + markdown.

dots.mocr emits a JSON array of layout elements when given the
`prompt_layout_all_en` style prompt. Each element looks like:

    {"bbox": [x1, y1, x2, y2],
     "category": "Text" | "Title" | "Section-header" | "Picture" |
                 "Table" | "Formula" | "List-item" | "Page-header" |
                 "Page-footer" | "Footnote" | "Caption",
     "text": "..."}

We sort top-to-bottom, render to markdown by category, and also produce
LayoutBox records for downstream uses (Phase 2 chunker, Phase 3 viz).
"""
from __future__ import annotations

import json
import re
from typing import Iterable

from gfta.ocr.schemas import LayoutBox
from gfta.ocr.json_safe import parse_first_json


_JSON_ARRAY_RX = re.compile(r"\[\s*\{.*\}\s*\]", re.S)


def _coerce_to_json_array(raw: str) -> list[dict]:
    """Robustly extract the JSON array even if model wraps it in fences/objects."""
    parsed = parse_first_json(raw, expect="array")
    if isinstance(parsed, list):
        return parsed
    return []


def parse_layout(raw: str) -> tuple[list[LayoutBox], str]:
    """Return (layout_boxes, rendered_markdown).

    If parsing fails, return ([], raw) so the reconciler still sees something.
    """
    elements = _coerce_to_json_array(raw)
    if not elements:
        return [], raw

    # Sort top-to-bottom, then left-to-right
    def _key(e: dict) -> tuple[float, float]:
        b = e.get("bbox") or [0, 0, 0, 0]
        return (float(b[1]), float(b[0]))
    elements.sort(key=_key)

    boxes: list[LayoutBox] = []
    md_lines: list[str] = []

    for el in elements:
        cat = (el.get("category") or "").strip()
        text = (el.get("text") or "").strip()
        bbox = tuple(el.get("bbox") or [0, 0, 0, 0])
        if len(bbox) != 4:
            bbox = (0.0, 0.0, 0.0, 0.0)

        kind = _category_to_kind(cat)
        boxes.append(LayoutBox(
            bbox=tuple(float(x) for x in bbox),
            kind=kind,
            content=text if kind != "image" else "",
        ))

        rendered = _render_element(cat, text)
        if rendered:
            md_lines.append(rendered)

    markdown = "\n\n".join(md_lines).strip()
    return boxes, markdown


def _category_to_kind(category: str) -> str:
    c = category.lower()
    if c in ("picture",):
        return "image"
    if c in ("table",):
        return "table"
    if c in ("formula",):
        return "formula"
    return "text"


def _render_element(category: str, text: str) -> str:
    """Render a single element to markdown based on its category."""
    if not text and category.lower() != "picture":
        return ""

    c = category.lower()
    if c == "title":
        # Use H1 only for the very top title; later we can dedupe
        return f"# {text}"
    if c == "section-header":
        return f"## {text}"
    if c == "page-header":
        # Headers/footers get muted (kept but italicized) so chunker can drop them
        return f"_{text}_"
    if c == "page-footer":
        return f"_{text}_"
    if c == "footnote":
        return f"> {text}"
    if c == "caption":
        return f"_Caption: {text}_"
    if c == "list-item":
        # Strip leading bullets the model already added
        cleaned = re.sub(r"^[-*•]\s*", "", text)
        return f"- {cleaned}"
    if c == "formula":
        # Already in LaTeX per the prompt
        return f"$$\n{text}\n$$"
    if c == "table":
        # dots.mocr returns table as markdown/HTML already
        return text
    if c == "picture":
        return ""  # Picture text is omitted per prompt rules
    # Default = plain Text
    return text
