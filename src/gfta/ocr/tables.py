"""Structured table extraction (Upgrade 3).

For every dots.mocr 'Table' region, crop the page image to that bbox and
re-prompt dots.mocr to emit table JSON (headers + rows + per-cell text).
"""
from __future__ import annotations

import io
import json
import re
from pathlib import Path
from typing import Optional

from PIL import Image

from gfta.ocr.client import DotsMOCRClient
from gfta.ocr.json_safe import parse_first_json
from gfta.ocr.schemas import LayoutBox, TableArtifact, TableCell


TABLE_JSON_PROMPT = """\
Extract this table as a JSON object with this exact schema:
{
  "headers": [...],
  "rows": [[...], [...], ...],
  "caption": "short description if any title/caption is visible, else empty"
}
Rules:
- Use the visible column headers as the "headers" array.
- Each row is a list of cell strings in column order.
- Preserve all numbers, codes, units exactly as shown.
- If a cell is empty or merged, use "" or the merged value.
- Output ONLY the JSON object. No prose, no fences."""


_JSON_RX = re.compile(r"\{.*\}", re.S)


def _crop(image_bytes: bytes, bbox: tuple[float, float, float, float],
          target_size: Optional[tuple[int, int]] = None) -> bytes:
    """Crop a PNG to the given bbox (in image-pixel coordinates)."""
    img = Image.open(io.BytesIO(image_bytes))
    x1, y1, x2, y2 = (max(0, int(v)) for v in bbox)
    x2 = min(img.width, x2)
    y2 = min(img.height, y2)
    if x2 <= x1 or y2 <= y1:
        return image_bytes
    crop = img.crop((x1, y1, x2, y2))
    if crop.mode != "RGB":
        crop = crop.convert("RGB")
    buf = io.BytesIO()
    crop.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


async def extract_table(
    client: DotsMOCRClient,
    page_image_bytes: bytes,
    layout_box: LayoutBox,
    table_id: str,
    page: int,
) -> Optional[TableArtifact]:
    """Re-prompt dots.mocr on a cropped table region; return structured artifact."""
    crop_bytes = _crop(page_image_bytes, layout_box.bbox)
    try:
        raw = await client.chat_image(crop_bytes, TABLE_JSON_PROMPT, max_tokens=3072)
    except Exception:
        return None

    data = parse_first_json(raw, expect="object")
    if not isinstance(data, dict):
        return None

    headers = [str(h) for h in (data.get("headers") or [])]
    rows = [[str(c) for c in r] for r in (data.get("rows") or [])]
    caption = str(data.get("caption") or "")

    cells: list[TableCell] = []
    for r_idx, row in enumerate(rows):
        for c_idx, cell_text in enumerate(row):
            cells.append(TableCell(row=r_idx, col=c_idx, text=cell_text))

    md_lines = []
    if headers:
        md_lines.append("| " + " | ".join(headers) + " |")
        md_lines.append("|" + "|".join(["---"] * len(headers)) + "|")
    for row in rows:
        md_lines.append("| " + " | ".join(row) + " |")
    markdown = "\n".join(md_lines)

    return TableArtifact(
        table_id=table_id,
        page=page,
        bbox=layout_box.bbox,
        caption=caption,
        headers=headers,
        rows=rows,
        cells=cells,
        markdown=markdown,
        n_rows=len(rows),
        n_cols=len(headers) or (len(rows[0]) if rows else 0),
    )
