"""Recursive figure decomposition (TWO-STAGE, with TWO-PASS Stage 1).

Stage 1 — TWO PASSES against dots.mocr:
  Pass A: DOTS_LAYOUT_FULL_EN  → bboxes + categories (may have empty text fields
                                  for inner Picture regions of figures)
  Pass B: DOTS_OCR_FOR_FIGURES → pure-text extraction of EVERY label/annotation
                                  visible inside the figure

Stage 2 — Cohere Command-A:
  Consumes BOTH the layout JSON and the OCR text dump, producing structured
  output. Pass B compensates for the gap where Pass A misses inner labels.

Net effect: figure_content.labels[] now actually gets populated for vector
figures (engineering drawings, schematics) that previously came back empty.
"""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from gfta.ocr.client import DotsMOCRClient
from gfta.ocr.json_safe import parse_first_json
from gfta.ocr.prompts import DOTS_LAYOUT_FULL_EN


# Pure-text prompt tailored for figure crops (drawings, schematics with labels)
DOTS_OCR_FOR_FIGURES = """Extract ALL visible text from this figure crop, including:
- Every callout and annotation
- Every dimension number and unit
- Every part-number tag
- Every axis name, button label, indicator label
- Every arrow target text

Preserve the original text exactly. Do not translate. Do not invent.
Output one item per line. If no text, output an empty string."""


# ----- Pydantic shells -------------------------------------------------------

class InnerTable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    caption: str = ""
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)


class FigureLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    bbox_in_figure: tuple[float, float, float, float] = (0, 0, 0, 0)


class KeyValue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    value: str


class FigureContent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    figure_type: str = "unknown"
    title_or_caption: str = ""
    summary: str = ""
    labels: list[FigureLabel] = Field(default_factory=list)
    inner_tables: list[InnerTable] = Field(default_factory=list)
    key_values: list[KeyValue] = Field(default_factory=list)
    raw_response: str = ""


# ----- Stage 2 prompt (now consumes layout JSON + OCR text dump) -------------

STRUCTURE_PROMPT = """You are analyzing a FIGURE extracted from an industrial machine manual (English).

You are given THREE inputs:
  1. The layout-detected regions (JSON: bbox + category, sometimes with text).
  2. The full OCR text extracted from inside the figure (every visible label).
  3. The surrounding text from the same page (page context).

Produce a SINGLE structured JSON object describing the figure.

# Surrounding page context
{page_context}

# Layout regions (bbox + category, text may be empty)
{layout_json}

# Full OCR text from inside the figure (one item per line)
{ocr_text}

# Output schema (return ONLY this JSON object, no fences, no prose)
{{
  "figure_type": one of [
    "schematic", "wiring_diagram", "hydraulic_diagram", "pneumatic_diagram",
    "device_photo", "flowchart", "screenshot_hmi", "exploded_view",
    "assembly_drawing", "dimensional_drawing", "table_image", "chart",
    "error_code_list", "icon_or_warning", "logo", "unknown"
  ],
  // figure_type guidance:
  //   - assembly_drawing: components fitting together (mounting, shipping configs).
  //   - dimensional_drawing: orthographic views with measurements.
  //   - schematic / wiring / hydraulic / pneumatic: signal or fluid flow diagrams.
  //   - flowchart: decision boxes connected by arrows.
  //   - table_image: ONLY when the WHOLE figure is just a standalone table.
  //   - device_photo: a real photograph (not a drawing).
  //   When a figure has both a table AND a drawing, prefer the drawing type.
  "title_or_caption": "any visible figure title/caption (e.g. 'Fig. 10.1(d) ...'), else empty",
  "summary": "2-3 sentence technical summary of what the figure shows",
  "labels": [
    {{"text": "label text", "bbox_in_figure": [x1, y1, x2, y2]}}
    // POPULATE THIS ARRAY using the OCR text dump above. Include EVERY callout,
    // dimension annotation, axis label, part-number tag, button label, arrow
    // target. For bbox_in_figure, match each OCR text to the closest layout
    // region's bbox if you can; otherwise use [0,0,0,0]. Do NOT invent text —
    // only emit labels for text that actually appears in the OCR dump.
  ],
  "inner_tables": [
    {{
      "caption": "table caption if any, else empty",
      "headers": ["header1", "header2"],
      "rows": [["v1", "v2"], ["v3", "v4"]]
    }}
  ],
  "key_values": [
    {{"name": "Forklift capacity", "value": "300kg"}},
    {{"name": "J1-axis", "value": "0°"}}
  ]
}}

Rules:
- key_values: extract EVERY explicit "name → value" pair (axis angles, capacities,
  dimensions, part numbers, counts).
- labels: extract EVERY visible label/callout (even ones that don't pair with a value).
- inner_tables: only when there is genuine tabular structure (rows and columns).
- English only. Never invent. Empty arrays OK if absent.
- Output ONLY the JSON object."""


# ----- Stage 1: TWO passes against dots.mocr ---------------------------------

async def _stage1_dots_mocr(
    client: DotsMOCRClient, image_bytes: bytes, max_tokens: int = 8192,
) -> dict:
    """Two passes IN PARALLEL: layout JSON + pure OCR text dump."""
    import asyncio

    async def _layout_pass():
        try:
            raw = await client.chat_image(
                image_bytes, DOTS_LAYOUT_FULL_EN, max_tokens=max_tokens,
            )
            parsed = parse_first_json(raw, expect="array")
            return ([e for e in parsed if isinstance(e, dict)]
                    if isinstance(parsed, list) else [])
        except Exception:
            return []

    async def _ocr_pass():
        try:
            raw = await client.chat_image(
                image_bytes, DOTS_OCR_FOR_FIGURES, max_tokens=max_tokens,
            )
            return (raw or "").strip()
        except Exception:
            return ""

    layout, ocr_text = await asyncio.gather(_layout_pass(), _ocr_pass())
    return {"layout": layout, "ocr_text": ocr_text}


def _stage2_cohere(stage1: dict, page_context: str = "") -> Optional[dict]:
    """Structure layout + OCR text via Cohere Command-A."""
    layout = stage1.get("layout") or []
    ocr_text = stage1.get("ocr_text") or ""
    if not layout and not ocr_text:
        return None
    try:
        import cohere
        client = cohere.ClientV2(api_key=os.environ["COHERE_API_KEY"])
        prompt = STRUCTURE_PROMPT.format(
            page_context=(page_context or "(none)").strip()[:2000],
            layout_json=json.dumps(layout, ensure_ascii=False, indent=2)[:6000],
            ocr_text=ocr_text[:4000] or "(no text)",
        )
        resp = client.chat(
            model="command-a-03-2025",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.0,
        )
        text = resp.message.content[0].text
        parsed = parse_first_json(text, expect="object")
        return parsed if isinstance(parsed, dict) else None
    except Exception:
        return None




# ============================================================================
# Process-wide cache — keyed by SHA1 of image bytes.
# Skips redundant Cohere calls for repeated icons / logos / page-header chips
# that show up on dozens of pages. Bounded at 500 entries (LRU-ish).
# ============================================================================
import hashlib as _hashlib
import collections as _collections

_DECOMPOSE_CACHE: _collections.OrderedDict = _collections.OrderedDict()
_DECOMPOSE_CACHE_MAX = 500


def _cache_key(image_bytes: bytes) -> str:
    return _hashlib.sha1(image_bytes).hexdigest()


def _cache_get(key: str):
    if key in _DECOMPOSE_CACHE:
        # LRU: move to end
        _DECOMPOSE_CACHE.move_to_end(key)
        return _DECOMPOSE_CACHE[key]
    return None


def _cache_put(key: str, value) -> None:
    _DECOMPOSE_CACHE[key] = value
    _DECOMPOSE_CACHE.move_to_end(key)
    while len(_DECOMPOSE_CACHE) > _DECOMPOSE_CACHE_MAX:
        _DECOMPOSE_CACHE.popitem(last=False)


def cache_stats() -> dict:
    return {"size": len(_DECOMPOSE_CACHE), "max": _DECOMPOSE_CACHE_MAX}


async def decompose_figure(
    client: DotsMOCRClient,
    image_path: str | Path,
    page_context: str = "",
    max_tokens: int = 8192,
) -> Optional[FigureContent]:
    img_bytes = Path(image_path).read_bytes()

    # Cache hit? Identical figure crops (e.g. repeated icons across pages)
    # bypass dots.mocr + Cohere entirely. SHA1-keyed so safe.
    cache_key = _cache_key(img_bytes)
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached

    # Stage 1: TWO passes
    stage1 = await _stage1_dots_mocr(client, img_bytes, max_tokens=max_tokens)
    if not stage1.get("layout") and not stage1.get("ocr_text"):
        _decomp = FigureContent(raw_response="stage1_empty")
        _cache_put(cache_key, _decomp)
        return _decomp

    # Stage 2: Cohere structuring
    parsed = _stage2_cohere(stage1, page_context=page_context)
    if not parsed:
        _empty = FigureContent(
            raw_response=json.dumps(stage1, ensure_ascii=False)[:2000],
        )
        _cache_put(cache_key, _empty)
        return _empty

    try:
        _result = FigureContent(
            figure_type=str(parsed.get("figure_type", "unknown"))[:50],
            title_or_caption=str(parsed.get("title_or_caption", ""))[:500],
            summary=str(parsed.get("summary", ""))[:1500],
            labels=[
                FigureLabel(
                    text=str(l.get("text", ""))[:200],
                    bbox_in_figure=tuple((l.get("bbox_in_figure") or [0,0,0,0])[:4]),
                )
                for l in (parsed.get("labels") or [])
                if isinstance(l, dict) and l.get("text")
            ],
            inner_tables=[
                InnerTable(
                    caption=str(t.get("caption", ""))[:500],
                    headers=[str(h) for h in (t.get("headers") or [])],
                    rows=[[str(c) for c in r] for r in (t.get("rows") or [])
                          if isinstance(r, list)],
                )
                for t in (parsed.get("inner_tables") or [])
                if isinstance(t, dict)
            ],
            key_values=[
                KeyValue(
                    name=str(kv.get("name", ""))[:200],
                    value=str(kv.get("value", ""))[:500],
                )
                for kv in (parsed.get("key_values") or [])
                if isinstance(kv, dict) and kv.get("name")
            ],
            raw_response="",
        )
        _cache_put(cache_key, _result)
        return _result
    except Exception as e:
        _err = FigureContent(raw_response=f"(parse error: {e})")
        _cache_put(cache_key, _err)
        return _err
