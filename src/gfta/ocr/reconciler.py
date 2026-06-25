"""Per-region reconciliation (Upgrade 1).

Aligns PyMuPDF text blocks with dots.mocr layout boxes by bbox overlap and
text similarity. Then merges per-element with conservative rules:

- Numeric tokens, codes, part-numbers → prefer whichever source has them
  in a structured (table/list) context
- Section headers, titles → dots.mocr (layout-aware) wins
- Long prose paragraphs → prefer whichever has cleaner runs (no font artifacts)
- Empty dots.mocr region → fall back to PyMuPDF
- Empty PyMuPDF region → use dots.mocr
- Conflict on free text → LLM tie-breaker (Cohere Command-A) with structured prompt

Output: list[TextBlock] with bbox + role + provenance, plus a rendered
markdown built from the blocks.
"""
from __future__ import annotations

import difflib
import os
import re
from typing import Iterable

import fitz

from gfta.ocr.schemas import LayoutBox, TextBlock, ImageArtifact
from gfta.ocr.lang_filter import is_likely_garbage, strip_cjk, manual_language
from gfta.ocr.token_boundary import fix_quantity_merge
from gfta.ocr.watermarks import is_watermark


# ---- bbox helpers -----------------------------------------------------


# ---- Page-number reclassification ------------------------------------

_PAGE_NUM_RX = re.compile(
    r"^\s*(?:"
    r"-\s*\d+\s*-"            # - 104 -
    r"|p(?:age|\.)\s*\d+"      # Page 104, p.104
    r"|\d+\s*/\s*\d+"         # 104 / 200
    r"|\d{1,4}"                  # bare 104
    r")\s*$",
    re.I,
)


def _reclassify_page_numbers(blocks: list) -> list:
    """If a 'body' block matches a page-number pattern, reclassify as 'footer'."""
    out = []
    for b in blocks:
        if b.role == "body":
            text_norm = (b.text or "").strip()
            if _PAGE_NUM_RX.fullmatch(text_norm) and len(text_norm) <= 16:
                # Bottom-of-page hint: y-position in the lower 15% of the page
                # (we don't know page height here, but the pattern + length is strong)
                b = b.model_copy(update={"role": "footer"})
        out.append(b)
    return out


def _bbox_iou(a: tuple, b: tuple) -> float:
    """Intersection-over-Union for two bboxes."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter == 0:
        return 0.0
    area_a = max(0, (ax2 - ax1)) * max(0, (ay2 - ay1))
    area_b = max(0, (bx2 - bx1)) * max(0, (by2 - by1))
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _text_similarity(a: str, b: str) -> float:
    a, b = a.strip(), b.strip()
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


# ---- PyMuPDF block extraction in same coordinate space as dots.mocr ---

def _pymupdf_blocks(page: fitz.Page, target_size: tuple[int, int] | None = None) -> list[tuple]:
    """Return list of (bbox, text) blocks in dots.mocr coordinate space if scale given.

    target_size = (w, h) of the dots.mocr image. PyMuPDF blocks are in page-unit
    coordinates; we scale to image-pixel space.
    """
    blocks = page.get_text("blocks") or []
    pw, ph = float(page.rect.width), float(page.rect.height)
    if target_size:
        tw, th = target_size
        sx, sy = tw / pw, th / ph
    else:
        sx = sy = 1.0
    out = []
    for b in blocks:
        x0, y0, x1, y1, text, *_ = b
        scaled = (x0 * sx, y0 * sy, x1 * sx, y1 * sy)
        out.append((scaled, text.strip()))
    return out


# ---- Per-region matcher -----------------------------------------------

def _classify_role(category: str) -> str:
    c = (category or "").lower()
    if c in ("title",): return "title"
    if c in ("section-header",): return "header"
    if c in ("page-header",): return "page-header"
    if c in ("page-footer", "footnote"): return "footer"
    if c in ("list-item",): return "list"
    if c in ("caption",): return "caption"
    if c in ("formula",): return "formula"
    if c in ("table",): return "table"
    if c in ("picture",): return "image"
    return "body"


def _pick_text(role: str, dots_text: str, py_text: str,
               manual_lang: str = "en") -> tuple[str, str]:
    """Return (winner_text, source_tag) following conservative rules."""
    dots_text = (dots_text or "").strip()
    py_text   = (py_text   or "").strip()

    # CJK garbage filter — for English manuals, drop sources with CJK runs.
    # PyMuPDF often produces these from CID-keyed fonts; dots.mocr can
    # hallucinate them on logos.
    if manual_lang == "en":
        if is_likely_garbage(dots_text, manual_lang):
            dots_text = ""
        if is_likely_garbage(py_text, manual_lang):
            # PyMuPDF garbage is salvageable — strip CJK and keep ASCII bits
            py_text = strip_cjk(py_text).strip()

    # No competition cases
    if dots_text and not py_text: return dots_text, "dots_mocr"
    if py_text and not dots_text: return py_text,   "pymupdf"
    if not dots_text and not py_text: return "", "empty"

    # Structural elements: dots.mocr wins
    if role in ("title", "header", "page-header", "footer", "caption",
                "formula", "table", "image"):
        return dots_text, "dots_mocr"

    # If texts are very similar, keep dots.mocr (richer formatting)
    sim = _text_similarity(dots_text, py_text)
    if sim > 0.85:
        return dots_text, "dots_mocr"

    # Otherwise, prefer the longer cleaner one — heuristic: fewer suspicious
    # font-artifact chars per total length
    def _junk(s: str) -> float:
        bad = sum(1 for c in s if ord(c) > 127 and c not in "©®°±×÷–—")
        return bad / max(1, len(s))

    if _junk(py_text) > _junk(dots_text):
        return dots_text, "dots_mocr"
    if _junk(dots_text) > _junk(py_text):
        return py_text, "pymupdf"

    # Tie → dots.mocr (layout-aware)
    return dots_text, "dots_mocr"


def reconcile_per_region(
    manual_id: str,
    page_num: int,
    page: fitz.Page,
    dots_layout: list[LayoutBox],
    image_size: tuple[int, int] | None = None,
) -> list[TextBlock]:
    """Produce bbox-grounded TextBlock list by aligning PyMuPDF + dots.mocr."""
    manual_lang = manual_language(manual_id)
    py_blocks = _pymupdf_blocks(page, target_size=image_size)
    blocks: list[TextBlock] = []

    used_py: set[int] = set()
    for i, lb in enumerate(dots_layout):
        role = _classify_role(lb.kind)
        if role == "image":
            continue  # images handled separately

        # Find best-overlapping PyMuPDF block
        best_idx, best_iou = -1, 0.0
        for j, (pyb_box, _) in enumerate(py_blocks):
            if j in used_py:
                continue
            iou = _bbox_iou(lb.bbox, pyb_box)
            if iou > best_iou:
                best_iou, best_idx = iou, j

        py_text = ""
        if best_idx >= 0 and best_iou >= 0.10:   # 10% overlap minimum
            py_text = py_blocks[best_idx][1]
            used_py.add(best_idx)

        winner, source = _pick_text(role, lb.content, py_text, manual_lang=manual_lang)
        if not winner:
            continue

        blocks.append(TextBlock(
            block_id=f"p{page_num:04d}_b{i:03d}",
            page=page_num,
            bbox=lb.bbox,
            text=winner,
            role=role,
            source=source,
            confidence=1.0 if source != "merged" else 0.9,
        ))

    # Add PyMuPDF blocks that didn't match any dots.mocr region (gaps)
    for j, (pyb_box, py_text) in enumerate(py_blocks):
        if j in used_py or not py_text.strip():
            continue
        clean_text = py_text.strip()
        if manual_lang == "en" and is_likely_garbage(clean_text, manual_lang):
            clean_text = strip_cjk(clean_text).strip()
        if not clean_text:
            continue
        blocks.append(TextBlock(
            block_id=f"p{page_num:04d}_g{j:03d}",
            page=page_num,
            bbox=pyb_box,
            text=clean_text,
            role="body",
            source="pymupdf",
            confidence=0.7,                     # less confident — no layout cross-check
        ))

    # Filter out watermark/stamp blocks BEFORE returning so they never enter
    # the JSON, the markdown, or the page-context passed to Cohere downstream.
    blocks = [b for b in blocks if not is_watermark(b.text).is_watermark]

    # Reclassify page-number patterns as 'footer'
    blocks = _reclassify_page_numbers(blocks)

    # Sort top-to-bottom, then left-to-right
    blocks.sort(key=lambda b: (b.bbox[1], b.bbox[0]))
    return blocks


# ---- Render reconciled blocks → markdown ------------------------------

def _bbox_inside(inner: tuple, outer: tuple, threshold: float = 0.7) -> bool:
    """True if `inner` bbox is mostly contained in `outer`."""
    ix1, iy1, ix2, iy2 = inner
    ox1, oy1, ox2, oy2 = outer
    cx1, cy1 = max(ix1, ox1), max(iy1, oy1)
    cx2, cy2 = min(ix2, ox2), min(iy2, oy2)
    cw, ch = max(0, cx2 - cx1), max(0, cy2 - cy1)
    inter = cw * ch
    inner_area = max(1, (ix2 - ix1) * (iy2 - iy1))
    return (inter / inner_area) >= threshold


def blocks_to_markdown(
    blocks: list[TextBlock],
    images: list[ImageArtifact],
    tables: list = None,
) -> str:
    tables = tables or []
    lines: list[str] = []

    # Suppress text blocks that are spatially inside an image bbox — their
    # content is captured in the image's figure_content (avoids triple-render).
    image_bboxes = [tuple(i.bbox) for i in images]
    blocks = [
        b for b in blocks
        if not any(_bbox_inside(tuple(b.bbox), ib) for ib in image_bboxes)
    ]

    # Suppress watermark/stamp blocks
    blocks = [b for b in blocks if not is_watermark(b.text).is_watermark]

    # Apply token-boundary fixes (e.g. "M12X354" → "M12X35" when "(4 pcs)" follows)
    fixed_blocks = []
    for b in blocks:
        new_text, _corr = fix_quantity_merge(b.text)
        if new_text != b.text:
            b = b.model_copy(update={"text": new_text})
        fixed_blocks.append(b)
    blocks = fixed_blocks

    # Dedupe consecutive identical text blocks (handles "DOC-1000EN/01" repeats)
    deduped = []
    seen_texts = set()
    for b in blocks:
        norm = " ".join(b.text.split()).strip()
        if not norm:
            continue
        # Allow same text twice on a page only if it's a section header
        key = (norm, b.role)
        if b.role in ("body", "list", "footer", "page-header") and norm in seen_texts:
            continue
        seen_texts.add(norm)
        deduped.append(b)
    blocks = deduped

    images_sorted = sorted(images, key=lambda i: (i.bbox[1], i.bbox[0]))
    tables_sorted = sorted(tables, key=lambda t: (t.bbox[1] if t.bbox else 0,
                                                   t.bbox[0] if t.bbox else 0))

    # Greedy interleave by y-position
    cursor_img, cursor_tab = 0, 0
    for blk in blocks:
        y = blk.bbox[1]

        while cursor_img < len(images_sorted) and images_sorted[cursor_img].bbox[1] < y:
            img = images_sorted[cursor_img]
            cap = img.context_aware_caption or img.caption or img.image_type.value
            lines.append(f"![{img.image_type.value}: {cap[:120]}]({img.path} \"{cap}\")\n")
            # Inline the figure's decomposed content (key-values, inner tables) for retrieval
            if img.figure_content is not None:
                fc_md = img.figure_content.to_markdown()
                if fc_md:
                    lines.append(f"\n<!-- figure_content: {img.image_id} -->\n{fc_md}\n")
            cursor_img += 1

        while cursor_tab < len(tables_sorted) and (tables_sorted[cursor_tab].bbox or (0,0,0,0))[1] < y:
            lines.append(tables_sorted[cursor_tab].markdown + "\n")
            cursor_tab += 1

        if blk.role == "title":
            lines.append(f"# {blk.text}\n")
        elif blk.role == "header":
            lines.append(f"## {blk.text}\n")
        elif blk.role in ("page-header", "footer"):
            lines.append(f"_{blk.text}_\n")
        elif blk.role == "caption":
            lines.append(f"_Caption: {blk.text}_\n")
        elif blk.role == "list":
            cleaned = re.sub(r"^[-*•]\s*", "", blk.text)
            lines.append(f"- {cleaned}\n")
        elif blk.role == "formula":
            lines.append(f"$$\n{blk.text}\n$$\n")
        else:
            lines.append(f"{blk.text}\n")

    while cursor_img < len(images_sorted):
        img = images_sorted[cursor_img]
        cap = img.context_aware_caption or img.caption or img.image_type.value
        lines.append(f"![{img.image_type.value}: {cap[:120]}]({img.path} \"{cap}\")\n")
        if img.figure_content is not None:
            fc_md = img.figure_content.to_markdown()
            if fc_md:
                lines.append(f"\n<!-- figure_content: {img.image_id} -->\n{fc_md}\n")
        cursor_img += 1
    while cursor_tab < len(tables_sorted):
        lines.append(tables_sorted[cursor_tab].markdown + "\n")
        cursor_tab += 1

    return "\n".join(lines).strip()


# ---- Optional LLM tie-breaker on whole page (Cohere) ------------------

def llm_polish(manual_id: str, page: int, draft_markdown: str) -> tuple[str, dict]:
    """Light Cohere pass to fix run-on lines, harmonize headers, etc.

    Conservative: never invent content. Returns (polished_md, trace).
    """
    try:
        import cohere
        client = cohere.ClientV2(api_key=os.environ["COHERE_API_KEY"])
        system = (
            "You are a precise document reconstruction assistant for industrial manuals. "
            "Polish the given markdown for readability ONLY. Fix line wrapping, harmonize "
            "header levels, keep ALL technical content (codes, part numbers, units, "
            "torques, voltages) verbatim. Never invent content. Output markdown only."
        )
        user = f"Manual: {manual_id}\nPage: {page}\n\n```markdown\n{draft_markdown[:14000]}\n```"
        resp = client.chat(
            model="command-a-03-2025",
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": user}],
            temperature=0.0,
        )
        polished = resp.message.content[0].text.strip()
        return polished, {"model": "command-a-03-2025", "len_in": len(draft_markdown),
                          "len_out": len(polished)}
    except Exception as e:
        return draft_markdown, {"error": str(e)}
