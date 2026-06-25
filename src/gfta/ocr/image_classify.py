"""Image classification + context-aware captioning (TWO-STAGE).

Stage 1: dots.mocr extracts layout+text from the image (native prompt).
Stage 2: Cohere Command-A classifies + captions based on extracted text
         and surrounding page context.

Trade-off: image_type is inferred from text content (no pure-vision step).
For industrial manuals this works because figures usually have rich text labels.
If pure-vision classification is later needed, swap Stage 2 for a vision API.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from gfta.ocr.client import DotsMOCRClient
from gfta.ocr.cohere_pool import chat as cohere_chat, CohereExhaustedError
from gfta.ocr.json_safe import parse_first_json
from gfta.ocr.prompts import DOTS_LAYOUT_FULL_EN
from gfta.ocr.schemas import ImageArtifact, ImageType



import re as _re_wmk

from gfta.ocr.watermarks import strip_watermark_phrases as _strip_known_watermarks


def _strip_watermark_phrases(text: str) -> str:
    # Watermark fragments come from the shared, config-driven blocklist
    # (gfta.ocr.watermarks → watermark_patterns.json). No hardcoded strings.
    if not text:
        return text
    cleaned = _strip_known_watermarks(text)
    cleaned = _re_wmk.sub(r"\s{2,}", " ", cleaned)
    cleaned = _re_wmk.sub(r"\s+([,.;:])", r"\1", cleaned)
    cleaned = _re_wmk.sub(r"\bfor\s+(?:the\s+)?(?:\.\.\.|model)\.?\b", "", cleaned, flags=_re_wmk.I)
    return cleaned.strip()


COHERE_CLASSIFY_PROMPT = """\
You are analyzing an IMAGE extracted from an industrial machine manual (English).

You are given:
  1. Text content found INSIDE the image (extracted by layout OCR).
  2. Surrounding page context (text near the image on the same page).
  3. The image's dimensions in pixels.

Produce a SINGLE JSON object with these keys (no commentary, no fences):
{{
  "image_type": one of [
    "device_photo", "schematic", "wiring_diagram", "hydraulic_diagram",
    "pneumatic_diagram", "table_image", "chart", "flowchart",
    "screenshot_hmi", "error_code_list", "icon_or_warning", "logo", "unknown"
  ],
  "caption": "1-2 sentence generic description",
  "context_aware_caption": "2-3 sentence richer caption integrating the surrounding page context. Mention machine model, component, fault context if applicable. This is what powers retrieval — be specific.",
  "ocr_text_in_image": "comma-separated readable labels/text from inside the image, or empty string",
  "relevance_score": float between 0.0 and 1.0 — fault-diagnosis utility (logos/decorative=0.1, generic photos=0.4, schematics/wiring=0.9, error tables=0.95)
}}

# Image dimensions
{w}x{h} pixels

# Text inside the image (layout-detected)
{layout_json}

# Surrounding page context
{page_context}

Rules:
- English only. No CJK characters.
- Infer image_type from the text patterns (table headers → table_image, wiring
  labels like K17/F4 → wiring_diagram, button text → screenshot_hmi, etc.)
- If text inside the image is essentially empty AND dimensions are tiny (<150px
  on a side), it's likely an icon_or_warning or logo.
- Never invent. If you can't tell, use "unknown" and a generic caption.
- Output ONLY the JSON object."""


async def _stage1_layout(client: DotsMOCRClient, image_bytes: bytes) -> list[dict]:
    try:
        raw = await client.chat_image(image_bytes, DOTS_LAYOUT_FULL_EN,
                                       max_tokens=3072)
    except Exception:
        return []
    parsed = parse_first_json(raw, expect="array")
    return parsed if isinstance(parsed, list) else []


def _stage2_cohere(layout: list[dict], page_context: str, w: int, h: int) -> dict:
    prompt = COHERE_CLASSIFY_PROMPT.format(
        w=w, h=h,
        layout_json=json.dumps(layout, ensure_ascii=False)[:6000] or "(empty)",
        page_context=(page_context or "(none)").strip()[:2000],
    )
    text = cohere_chat(
        model="command-a-03-2025",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
    )
    if text is None:
        # Pool returned None means a single transient error; not exhausted.
        # CohereExhaustedError would have been raised if pool fully dead.
        return {}
    parsed = parse_first_json(text, expect="object")
    return parsed if isinstance(parsed, dict) else {}


async def classify_image(
    client: DotsMOCRClient,
    record: dict,
    context_text: str = "",
    fallback_type: ImageType = ImageType.UNKNOWN,
) -> ImageArtifact:
    img_bytes = Path(record["path"]).read_bytes()

    # Stage 1 — get text inside the image
    layout = await _stage1_layout(client, img_bytes)

    # Quick text extract for ocr_text_in_image (concat all layout text)
    inner_text = " | ".join(
        (e.get("text") or "").strip()
        for e in layout if isinstance(e, dict) and e.get("text")
    )[:2000]

    # Stage 2 — classify + caption via Cohere
    parsed = _stage2_cohere(layout, context_text, record["width"], record["height"])

    try:
        itype = ImageType(parsed.get("image_type", fallback_type.value))
    except ValueError:
        itype = fallback_type

    caption = str(parsed.get("caption", "")).strip()[:1000]
    ctx_caption = str(parsed.get("context_aware_caption", caption)).strip()[:2000]
    ocr_text = str(parsed.get("ocr_text_in_image", inner_text)).strip()[:2000]
    try:
        relevance = float(parsed.get("relevance_score", 0.5))
        relevance = max(0.0, min(1.0, relevance))
    except (TypeError, ValueError):
        relevance = 0.5

    return ImageArtifact(
        image_id=record["image_id"],
        page=record["page"],
        bbox=record["bbox"],
        path=record["path"],
        sha1=record["sha1"],
        width=record["width"],
        height=record["height"],
        image_type=itype,
        caption=_strip_watermark_phrases(caption),
        context_aware_caption=_strip_watermark_phrases(ctx_caption),
        ocr_text_in_image=_strip_watermark_phrases(ocr_text),
        relevance_score=relevance,
        sub_regions=[],
    )
