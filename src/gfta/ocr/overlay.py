"""Dashboard-grade overlay with collision-aware smart label placement."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Optional

from PIL import Image, ImageDraw, ImageFont


ROOT = Path(__file__).resolve().parents[3]


# ============================================================================
# Palette
# ============================================================================

def _hex(h: str, a: int = 255) -> tuple[int, int, int, int]:
    h = h.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a)


PALETTE = {
    "title":       _hex("#e11d48"),
    "header":      _hex("#ea580c"),
    "page-header": _hex("#f59e0b"),
    "footer":      _hex("#64748b"),
    "caption":     _hex("#7c3aed"),
    "body":        _hex("#0284c7"),
    "list":        _hex("#0891b2"),
    "formula":     _hex("#db2777"),
    "image":       _hex("#f59e0b"),
    "table":       _hex("#059669"),
}
COLOR_FALLBACK = _hex("#475569")

SOURCE_COLOR = {
    "dots_mocr": _hex("#22c55e"),
    "pymupdf":   _hex("#3b82f6"),
    "merged":    _hex("#a855f7"),
}
SOURCE_LETTER = {"dots_mocr": "D", "pymupdf": "P", "merged": "M"}

HEADER_BG     = _hex("#0f172a")
HEADER_TEXT   = _hex("#f1f5f9")
HEADER_MUTED  = _hex("#94a3b8")
HEADER_DIVIDER = _hex("#334155")
INK_DARK      = _hex("#0f172a", 235)
SHADOW        = _hex("#000000", 95)


# ============================================================================
# Sizing
# ============================================================================

HEADER_H            = 140
HEADER_PAD          = 28

FONT_TITLE          = 38
FONT_SUBTITLE       = 22
FONT_LEGEND         = 20
FONT_LABEL          = 26
FONT_LABEL_SMALL    = 18
FONT_BADGE_NUM      = 38
FONT_PAGE_BADGE     = 28
FONT_SOURCE         = 18

LABEL_PAD_X         = 12
LABEL_PAD_Y         = 7
LABEL_RADIUS        = 10

TEXT_BORDER_WIDTH   = 2
TEXT_STRIPE_WIDTH   = 10
TEXT_FILL_ALPHA     = 14

IMG_BORDER_WIDTH    = 4
IMG_BRACKET_LEN     = 60
IMG_BRACKET_WIDTH   = 7
IMG_FILL_ALPHA      = 16
IMG_BADGE_RADIUS    = 44

TABLE_BORDER_WIDTH  = 4
TABLE_FILL_ALPHA    = 16

LABEL_MARGIN        = 6   # min gap between labels


# ============================================================================
# Fonts
# ============================================================================

def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    bold_paths = [
        "/usr/share/fonts/truetype/inter/Inter-Bold.ttf",
        "/usr/share/fonts/truetype/inter/Inter-SemiBold.ttf",
        "/usr/share/fonts/truetype/roboto/Roboto-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    reg_paths = [
        "/usr/share/fonts/truetype/inter/Inter-Medium.ttf",
        "/usr/share/fonts/truetype/inter/Inter-Regular.ttf",
        "/usr/share/fonts/truetype/roboto/Roboto-Medium.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in (bold_paths if bold else reg_paths):
        try:
            return ImageFont.truetype(p, size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


# ============================================================================
# Drawing primitives
# ============================================================================

def _safe_rrect(draw: ImageDraw.ImageDraw, xy, radius, **kwargs):
    try:
        draw.rounded_rectangle(xy, radius=radius, **kwargs)
    except (AttributeError, TypeError):
        draw.rectangle(xy, **kwargs)


def _label_size(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont,
                pad_x: int = LABEL_PAD_X, pad_y: int = LABEL_PAD_Y) -> tuple[int, int]:
    tw = draw.textlength(text, font=font)
    th = font.size
    return (int(tw + 2 * pad_x), int(th + 2 * pad_y))


def _draw_pill(
    draw: ImageDraw.ImageDraw,
    pos: tuple[float, float],
    text: str,
    fill_color: tuple,
    font: ImageFont.FreeTypeFont,
    pad_x: int = LABEL_PAD_X,
    pad_y: int = LABEL_PAD_Y,
    radius: int = LABEL_RADIUS,
    shadow: bool = True,
) -> tuple[float, float]:
    x, y = pos
    w, h = _label_size(draw, text, font, pad_x, pad_y)
    if shadow:
        _safe_rrect(draw, (x + 2, y + 3, x + w + 2, y + h + 3),
                    radius=radius, fill=SHADOW)
    _safe_rrect(draw, (x, y, x + w, y + h), radius=radius, fill=fill_color)
    draw.text((x + pad_x, y + pad_y - 2), text, fill=(255, 255, 255, 255), font=font)
    return (w, h)


def _draw_corner_brackets(draw: ImageDraw.ImageDraw, bbox: tuple,
                          color: tuple, length: int = IMG_BRACKET_LEN,
                          width: int = IMG_BRACKET_WIDTH):
    x1, y1, x2, y2 = (float(v) for v in bbox)
    L = min(length, (x2 - x1) / 3, (y2 - y1) / 3)
    draw.line([(x1, y1 + L), (x1, y1), (x1 + L, y1)], fill=color, width=width)
    draw.line([(x2 - L, y1), (x2, y1), (x2, y1 + L)], fill=color, width=width)
    draw.line([(x1, y2 - L), (x1, y2), (x1 + L, y2)], fill=color, width=width)
    draw.line([(x2 - L, y2), (x2, y2), (x2, y2 - L)], fill=color, width=width)


def _draw_numbered_badge(draw: ImageDraw.ImageDraw, center: tuple,
                         number: int, color: tuple,
                         font: ImageFont.FreeTypeFont,
                         radius: int = IMG_BADGE_RADIUS):
    cx, cy = center
    draw.ellipse((cx - radius + 2, cy - radius + 3,
                  cx + radius + 2, cy + radius + 3), fill=SHADOW)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 fill=(255, 255, 255, 255))
    inner = radius - 5
    draw.ellipse((cx - inner, cy - inner, cx + inner, cy + inner), fill=color)
    text = f"#{number}"
    tw = draw.textlength(text, font=font)
    th = font.size
    draw.text((cx - tw / 2, cy - th / 2 - 2), text,
              fill=(255, 255, 255, 255), font=font)


def _draw_source_indicator(draw: ImageDraw.ImageDraw, center: tuple,
                           source: str, font: ImageFont.FreeTypeFont,
                           radius: int = 14):
    if source not in SOURCE_COLOR:
        return
    cx, cy = center
    color = SOURCE_COLOR[source]
    letter = SOURCE_LETTER.get(source, "?")
    draw.ellipse((cx - radius + 1, cy - radius + 2,
                  cx + radius + 1, cy + radius + 2), fill=SHADOW)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=color)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius),
                 outline=(255, 255, 255, 255), width=2)
    tw = draw.textlength(letter, font=font)
    th = font.size
    draw.text((cx - tw / 2, cy - th / 2 - 1), letter,
              fill=(255, 255, 255, 255), font=font)


# ============================================================================
# Collision-aware label placement
# ============================================================================

def _rect_overlap(a: tuple, b: tuple, margin: int = 0) -> bool:
    """True if rectangles a, b overlap (with optional margin around a)."""
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    return not (ax2 + margin < bx1 or bx2 < ax1 - margin
                or ay2 + margin < by1 or by2 < ay1 - margin)


def _candidate_positions(
    bbox: tuple[float, float, float, float],
    label_w: float, label_h: float,
    page_w: int, page_h: int, header_h: int,
    gap: int = 6,
) -> list[tuple[str, float, float]]:
    """Generate candidate label positions for a given bbox, in priority order.

    Returns list of (descriptor, x, y) tuples.
    """
    x1, y1, x2, y2 = bbox
    cands = []

    # 1. Above-left  (label sits just above box, left-aligned with box left)
    cands.append(("above-left",  x1,                    y1 - label_h - gap))
    # 2. Above-right
    cands.append(("above-right", x2 - label_w,          y1 - label_h - gap))
    # 3. Below-left
    cands.append(("below-left",  x1,                    y2 + gap))
    # 4. Below-right
    cands.append(("below-right", x2 - label_w,          y2 + gap))
    # 5. Inside-top-left
    cands.append(("in-tl",       x1 + 4,                y1 + 4))
    # 6. Inside-top-right
    cands.append(("in-tr",       x2 - label_w - 4,      y1 + 4))
    # 7. Inside-bottom-left
    cands.append(("in-bl",       x1 + 4,                y2 - label_h - 4))
    # 8. Inside-bottom-right
    cands.append(("in-br",       x2 - label_w - 4,      y2 - label_h - 4))
    # 9. Left of box (vertical)
    cands.append(("left",        x1 - label_w - gap,    y1))
    # 10. Right of box
    cands.append(("right",       x2 + gap,              y1))

    out = []
    for desc, lx, ly in cands:
        # Reject if outside canvas or in header strip
        if lx < 2 or ly < header_h + 2:
            if desc not in ("in-tl", "in-tr", "in-bl", "in-br"):
                continue
            # Inside placements: only reject if outside the box itself
            if (lx < x1 + 2 or ly < y1 + 2
                or lx + label_w > x2 - 2 or ly + label_h > y2 - 2):
                continue
        if lx + label_w > page_w - 2 or ly + label_h > page_h - 2:
            continue
        out.append((desc, lx, ly))
    return out


def _place_label(
    draw: ImageDraw.ImageDraw,
    bbox: tuple,
    text: str,
    color: tuple,
    placed_rects: list[tuple],
    other_box_rects: list[tuple],
    page_w: int, page_h: int, header_h: int,
    font_primary: ImageFont.FreeTypeFont,
    font_fallback: ImageFont.FreeTypeFont,
    source: Optional[str] = None,
    font_source: Optional[ImageFont.FreeTypeFont] = None,
) -> tuple[float, float, float, float]:
    """Draw a label intelligently. Returns the rect occupied (for collision tracking).

    Tries primary font first; if no candidate position works, falls back to
    smaller font; if STILL no position, places at box top-left (overlapping
    if needed — guarantees at least some label is visible).
    """
    # Reserve room for source indicator if present
    src_extra = 36 if source in SOURCE_COLOR else 0

    for font in (font_primary, font_fallback):
        lw, lh = _label_size(draw, text, font)
        full_w = lw + src_extra

        cands = _candidate_positions(bbox, full_w, lh, page_w, page_h, header_h)

        for _desc, lx, ly in cands:
            cand_rect = (lx, ly, lx + full_w, ly + lh)

            # Don't overlap previously placed labels
            if any(_rect_overlap(cand_rect, r, LABEL_MARGIN) for r in placed_rects):
                continue
            # Avoid overlapping the borders of OTHER boxes (but it's OK to be
            # over our own box, in particular for inside-* placements)
            blocked = False
            for ob in other_box_rects:
                if ob == bbox:
                    continue
                if _rect_overlap(cand_rect, ob, 0):
                    blocked = True
                    break
            if blocked:
                continue

            # Place it
            _draw_pill(draw, (lx, ly), text, color, font)
            if source in SOURCE_COLOR and font_source is not None:
                sx = lx + lw + 10
                sy = ly + lh // 2
                _draw_source_indicator(draw, (sx, sy), source, font_source, radius=13)
            return cand_rect

    # Fallback: place at top-left of bbox with smaller font, even if it overlaps
    font = font_fallback
    lw, lh = _label_size(draw, text, font, pad_x=8, pad_y=4)
    x1, y1, x2, y2 = bbox
    lx = max(2, x1 + 2)
    ly = max(header_h + 2, y1 + 2)
    _draw_pill(draw, (lx, ly), text, color, font, pad_x=8, pad_y=4)
    return (lx, ly, lx + lw, ly + lh)


# ============================================================================
# Element drawers (now JUST draw the box; labels deferred to second pass)
# ============================================================================

def _draw_text_box_only(overlay, bbox, role):
    draw = ImageDraw.Draw(overlay, "RGBA")
    x1, y1, x2, y2 = (float(v) for v in bbox)
    if x2 <= x1 or y2 <= y1:
        return
    color = PALETTE.get(role, COLOR_FALLBACK)
    fill_color = (color[0], color[1], color[2], TEXT_FILL_ALPHA)
    _safe_rrect(draw, (x1, y1, x2, y2), radius=8,
                fill=fill_color, outline=color, width=TEXT_BORDER_WIDTH)
    _safe_rrect(draw, (x1, y1, x1 + TEXT_STRIPE_WIDTH, y2),
                radius=4, fill=color)


def _draw_image_box_only(overlay, bbox, index, font_badge):
    draw = ImageDraw.Draw(overlay, "RGBA")
    x1, y1, x2, y2 = (float(v) for v in bbox)
    if x2 <= x1 or y2 <= y1:
        return
    color = PALETTE["image"]
    fill_color = (color[0], color[1], color[2], IMG_FILL_ALPHA)
    _safe_rrect(draw, (x1, y1, x2, y2), radius=12, fill=fill_color)
    _safe_rrect(draw, (x1, y1, x2, y2), radius=12,
                outline=color, width=IMG_BORDER_WIDTH)
    _draw_corner_brackets(draw, (x1, y1, x2, y2), color)
    badge_cx = x2 - IMG_BADGE_RADIUS - 14
    badge_cy = y1 + IMG_BADGE_RADIUS + 14
    _draw_numbered_badge(draw, (badge_cx, badge_cy), index, color, font_badge,
                         radius=IMG_BADGE_RADIUS)


def _draw_table_box_only(overlay, bbox, index, font_badge):
    draw = ImageDraw.Draw(overlay, "RGBA")
    x1, y1, x2, y2 = (float(v) for v in bbox)
    if x2 <= x1 or y2 <= y1:
        return
    color = PALETTE["table"]
    fill_color = (color[0], color[1], color[2], TABLE_FILL_ALPHA)
    _safe_rrect(draw, (x1, y1, x2, y2), radius=10,
                fill=fill_color, outline=color, width=TABLE_BORDER_WIDTH)
    _draw_corner_brackets(draw, (x1, y1, x2, y2), color, length=50, width=6)
    badge_cx = x2 - IMG_BADGE_RADIUS - 14
    badge_cy = y1 + IMG_BADGE_RADIUS + 14
    _draw_numbered_badge(draw, (badge_cx, badge_cy), index, color, font_badge,
                         radius=IMG_BADGE_RADIUS)


# ============================================================================
# Header strip
# ============================================================================

def _draw_header_strip(canvas, manual_id, page_num, stats, fonts):
    draw = ImageDraw.Draw(canvas, "RGBA")
    bw, _ = canvas.size
    draw.rectangle((0, 0, bw, HEADER_H), fill=HEADER_BG)
    draw.rectangle((0, HEADER_H - 1, bw, HEADER_H + 1), fill=HEADER_DIVIDER)

    title = manual_id if len(manual_id) <= 64 else manual_id[:61] + "…"
    draw.text((HEADER_PAD, 22), title, fill=HEADER_TEXT, font=fonts["title"])
    draw.text((HEADER_PAD, 22 + FONT_TITLE + 6), f"Page {page_num}",
              fill=HEADER_MUTED, font=fonts["sub"])

    stats_x = HEADER_PAD + 760
    stats_pairs = [
        ("Text",   stats.get("n_text_blocks", 0)),
        ("Images", stats.get("n_images", 0)),
        ("Tables", stats.get("n_tables", 0)),
        ("Cues",   stats.get("n_frequency_cues", 0)),
    ]
    sx = stats_x
    for label, val in stats_pairs:
        text_n = str(val)
        tn_w = draw.textlength(text_n, font=fonts["stats_num"])
        draw.text((sx, 26), text_n, fill=HEADER_TEXT, font=fonts["stats_num"])
        draw.text((sx, 26 + FONT_TITLE + 4), label,
                  fill=HEADER_MUTED, font=fonts["legend"])
        sx += max(int(tn_w) + 24, 90)

    legend_items = [
        ("Title", PALETTE["title"]), ("Header", PALETTE["header"]),
        ("Body", PALETTE["body"]),   ("List", PALETTE["list"]),
        ("Caption", PALETTE["caption"]),
        ("Image", PALETTE["image"]), ("Table", PALETTE["table"]),
    ]
    source_items = [
        ("dots.mocr", SOURCE_COLOR["dots_mocr"]),
        ("PyMuPDF",   SOURCE_COLOR["pymupdf"]),
        ("Merged",    SOURCE_COLOR["merged"]),
    ]
    legend_font = fonts["legend"]
    swatch = 22
    gap_in_item = 10
    gap_between = 22
    total_w = 0
    for name, _ in legend_items:
        total_w += swatch + gap_in_item + draw.textlength(name, font=legend_font) + gap_between
    total_w += 30
    for name, _ in source_items:
        total_w += swatch + gap_in_item + draw.textlength(name, font=legend_font) + gap_between

    lx = bw - HEADER_PAD - int(total_w)
    ly_top = 30
    ly_bot = ly_top + 40
    cx = lx
    for name, color in legend_items:
        draw.rectangle((cx, ly_top, cx + swatch, ly_top + swatch), fill=color)
        tw = draw.textlength(name, font=legend_font)
        draw.text((cx + swatch + gap_in_item, ly_top + 1),
                  name, fill=HEADER_TEXT, font=legend_font)
        cx += swatch + gap_in_item + int(tw) + gap_between
    cx = lx
    for name, color in source_items:
        r = swatch // 2
        ccx, ccy = cx + r, ly_bot + r
        draw.ellipse((ccx - r, ccy - r, ccx + r, ccy + r), fill=color)
        tw = draw.textlength(name, font=legend_font)
        draw.text((cx + swatch + gap_in_item, ly_bot + 1),
                  name, fill=HEADER_TEXT, font=legend_font)
        cx += swatch + gap_in_item + int(tw) + gap_between


def _draw_page_badge(canvas, text, font, margin=24):
    draw = ImageDraw.Draw(canvas, "RGBA")
    bw, bh = canvas.size
    pad_x, pad_y = 18, 10
    tw = draw.textlength(text, font=font)
    th = font.size
    w = tw + 2 * pad_x
    h = th + 2 * pad_y
    bx = bw - w - margin
    by = bh - h - margin
    _safe_rrect(draw, (bx + 2, by + 3, bx + w + 2, by + h + 3),
                radius=16, fill=SHADOW)
    _safe_rrect(draw, (bx, by, bx + w, by + h), radius=16, fill=INK_DARK)
    draw.text((bx + pad_x, by + pad_y - 2), text,
              fill=(255, 255, 255), font=font)


# ============================================================================
# Main render
# ============================================================================

def render_overlay(
    page_json_path: Path | str,
    out_path: Optional[Path | str] = None,
    with_text: bool = False,
) -> Path:
    page_json_path = Path(page_json_path)
    data = json.loads(page_json_path.read_text())
    manual_id = data["manual_id"]
    page_num  = data["page"]

    page_img_rel = data.get("page_image_path", "")
    if not page_img_rel:
        raise FileNotFoundError(f"No page_image_path in {page_json_path}")
    page_img_path = ROOT / page_img_rel
    if not page_img_path.exists():
        raise FileNotFoundError(f"Page image missing: {page_img_path}")

    base = Image.open(page_img_path).convert("RGBA")
    bw, bh = base.size

    trace = data.get("reconciliation_trace") or {}
    src_size = trace.get("image_size_200dpi") or trace.get("ocr_image_size") or None
    if src_size and isinstance(src_size, (list, tuple)) and len(src_size) == 2:
        sw, sh = src_size
        scale_x, scale_y = bw / float(sw), bh / float(sh)
    else:
        scale_x = scale_y = 1.0

    canvas = Image.new("RGBA", (bw, bh + HEADER_H), (255, 255, 255, 255))
    canvas.paste(base, (0, HEADER_H))

    fonts = {
        "title":      _load_font(FONT_TITLE, bold=True),
        "sub":        _load_font(FONT_SUBTITLE, bold=False),
        "stats_num":  _load_font(FONT_TITLE, bold=True),
        "legend":     _load_font(FONT_LEGEND, bold=False),
        "label":      _load_font(FONT_LABEL, bold=True),
        "label_sm":   _load_font(FONT_LABEL_SMALL, bold=True),
        "badge_num":  _load_font(FONT_BADGE_NUM, bold=True),
        "page_badge": _load_font(FONT_PAGE_BADGE, bold=True),
        "source":     _load_font(FONT_SOURCE, bold=True),
    }

    _draw_header_strip(canvas, manual_id, page_num, {
        "n_text_blocks":    len(data.get("text_blocks") or []),
        "n_images":         len(data.get("images") or []),
        "n_tables":         len(data.get("tables") or []),
        "n_frequency_cues": len(data.get("frequency_cues") or []),
    }, fonts)

    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))

    def _scale(b: tuple) -> tuple:
        return (b[0]*scale_x, b[1]*scale_y + HEADER_H,
                b[2]*scale_x, b[3]*scale_y + HEADER_H)

    # --- PASS 1: draw all boxes ----
    tables = data.get("tables") or []
    images = data.get("images") or []
    blocks = data.get("text_blocks") or []

    table_recs = [(_scale(t["bbox"]), t) for t in tables if t.get("bbox")]
    image_recs = [(_scale(i["bbox"]), i) for i in images if i.get("bbox")]
    block_recs = [(_scale(b["bbox"]), b) for b in blocks if b.get("bbox")]

    for bbox, _ in table_recs:
        pass  # drawn next
    for k, (bbox, t) in enumerate(table_recs):
        _draw_table_box_only(overlay, bbox, k+1, fonts["badge_num"])
    for k, (bbox, i) in enumerate(image_recs):
        _draw_image_box_only(overlay, bbox, k+1, fonts["badge_num"])
    for bbox, b in block_recs:
        _draw_text_box_only(overlay, bbox, b.get("role", "body"))

    # --- PASS 2: place all labels with collision avoidance ----
    draw = ImageDraw.Draw(overlay, "RGBA")
    placed_rects: list[tuple] = []
    all_box_rects = [r for r, _ in table_recs] + \
                    [r for r, _ in image_recs] + \
                    [r for r, _ in block_recs]

    # Place labels for largest-first (less likely to be displaced)
    all_items: list[tuple] = []
    for k, (bbox, t) in enumerate(table_recs):
        all_items.append(("table", bbox, k+1, t))
    for k, (bbox, i) in enumerate(image_recs):
        all_items.append(("image", bbox, k+1, i))
    for bbox, b in block_recs:
        all_items.append(("text", bbox, 0, b))

    def _area(b):
        return max(0, (b[2]-b[0])*(b[3]-b[1]))
    all_items.sort(key=lambda it: -_area(it[1]))

    for kind, bbox, idx, payload in all_items:
        if kind == "table":
            label = f"Table  ·  {payload.get('n_rows',0)}×{payload.get('n_cols',0)}"
            color = PALETTE["table"]
            source = None
        elif kind == "image":
            itype = payload.get("image_type", "image")
            relev = payload.get("relevance_score", 0.0)
            label = f"{itype}  ·  r={relev:.2f}"
            color = PALETTE["image"]
            source = None
        else:
            role = payload.get("role", "body")
            label = role.replace("-", " ")
            color = PALETTE.get(role, COLOR_FALLBACK)
            source = payload.get("source", "merged")

        rect = _place_label(
            draw, bbox, label, color,
            placed_rects=placed_rects,
            other_box_rects=all_box_rects,
            page_w=bw, page_h=bh + HEADER_H, header_h=HEADER_H,
            font_primary=fonts["label"],
            font_fallback=fonts["label_sm"],
            source=source,
            font_source=fonts["source"],
        )
        placed_rects.append(rect)

    if with_text:
        small = _load_font(14, bold=False)
        for bbox, b in block_recs:
            txt = (b.get("text") or "").replace("\n", " ")[:80]
            if txt:
                draw.text((bbox[0] + 14, bbox[3] - 22), txt,
                          fill=(0, 0, 0, 200), font=small)

    composite = Image.alpha_composite(canvas, overlay)
    _draw_page_badge(composite, f"{manual_id}  ·  page {page_num}",
                     fonts["page_badge"])
    composite = composite.convert("RGB")

    if out_path is None:
        out_path = ROOT / "data/processed/ocr_overlays" / manual_id / f"page_{page_num:04d}.png"
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    composite.save(out_path, format="PNG", optimize=True)
    return out_path


# ============================================================================
# CLI (unchanged)
# ============================================================================

def _process_manual(manual_id: str, with_text: bool = False) -> tuple[int, int]:
    in_dir = ROOT / "data/processed/ocr_pages" / manual_id
    json_files = sorted(in_dir.glob("page_*.json"))
    ok, fail = 0, 0
    for jf in json_files:
        try:
            render_overlay(jf, with_text=with_text)
            ok += 1
        except Exception as e:
            print(f"  ✗ {jf.name}: {e}")
            fail += 1
    return ok, fail


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", type=str)
    ap.add_argument("--page", type=int)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--with-text", action="store_true")
    args = ap.parse_args()

    if args.page and not args.manual:
        ap.error("--page requires --manual")

    if args.manual and args.page:
        jpath = ROOT / "data/processed/ocr_pages" / args.manual / f"page_{args.page:04d}.json"
        if not jpath.exists():
            print(f"❌ Not found: {jpath}")
            return
        out = render_overlay(jpath, with_text=args.with_text)
        print(f"✅ {out}")
        return

    if args.manual:
        ok, fail = _process_manual(args.manual, with_text=args.with_text)
        print(f"\n{args.manual}: {ok} rendered, {fail} failed")
        return

    if args.all:
        manifest = json.loads((ROOT / "data/processed/manifest.json").read_text())
        grand_ok, grand_fail = 0, 0
        for doc in manifest["documents"]:
            ok, fail = _process_manual(doc["clean_id"], with_text=args.with_text)
            print(f"  {doc['clean_id']}: {ok} ok, {fail} failed")
            grand_ok += ok
            grand_fail += fail
        print(f"\nTotal: {grand_ok} rendered, {grand_fail} failed")
        return

    ap.error("pick --manual <id> [--page N], or --all")


if __name__ == "__main__":
    main()
