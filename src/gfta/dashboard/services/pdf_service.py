"""PDF bbox grounding: map a fault node's evidence back to source page renders.

For each ``EvidenceSpan`` on a node we locate the page render PNG and the OCR
``text_blocks`` for that page, then match the evidence ``text_snippet`` to the
blocks so the frontend can draw a highlight over the exact region.

Bbox coordinates live in the 200-DPI space recorded as
``reconciliation_trace.image_size_200dpi``; we return both the raw bbox and a
0..1 normalized box so the frontend can overlay on the displayed image
regardless of its rendered pixel size (the aspect ratio is preserved).
"""
from __future__ import annotations

import difflib
import json
from pathlib import Path

from gfta.dashboard import deps
from gfta.dashboard.services import graph_service


def page_image_path(doc: str, page: int) -> Path | None:
    p = deps.OCR_IMAGES_DIR / doc / f"page_{page:04d}.png"
    return p if p.exists() else None


def _page_json(doc: str, page: int) -> dict | None:
    p = deps.OCR_PAGES_DIR / doc / f"page_{page:04d}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text())
    except Exception:
        return None


def _match_regions(blocks: list[dict], snippet: str, size: list) -> list[dict]:
    w = size[0] if size and len(size) >= 1 else None
    h = size[1] if size and len(size) >= 2 else None
    snip = " ".join(snippet.lower().split())
    matched = []
    for b in blocks:
        text = (b.get("text") or "").strip()
        if not text:
            continue
        tl = " ".join(text.lower().split())
        hit = (len(tl) >= 4 and tl in snip) or (len(snip) >= 4 and snip in tl)
        if not hit and len(tl) > 12:
            hit = difflib.SequenceMatcher(None, tl, snip).ratio() > 0.6
        if not hit:
            continue
        bbox = b.get("bbox")
        region = {"bbox": bbox, "text": text[:240], "role": b.get("role")}
        if bbox and w and h:
            x0, y0, x1, y1 = bbox
            region["norm"] = {
                "x": x0 / w, "y": y0 / h,
                "w": (x1 - x0) / w, "h": (y1 - y0) / h,
            }
        matched.append(region)
    return matched


def node_pdf(node_id: str) -> dict | None:
    """Evidence pages for a node with image URLs + matched highlight regions."""
    node = graph_service.get_node(node_id)
    if node is None:
        return None

    pages = []
    for ev in node["evidence"]:
        doc = ev["source_document_id"]
        page = ev["page"]
        snippet = ev["text_snippet"]
        pj = _page_json(doc, page)
        img = page_image_path(doc, page)
        size = [None, None]
        regions: list[dict] = []
        if pj:
            size = pj.get("reconciliation_trace", {}).get("image_size_200dpi") or [None, None]
            regions = _match_regions(pj.get("text_blocks", []), snippet, size)
        pages.append({
            "source_document_id": doc,
            "page": page,
            "section": ev.get("section"),
            "text_snippet": snippet,
            "image_url": f"/api/pdf/{doc}/page/{page}.png" if img else None,
            "image_size": {"width": size[0], "height": size[1]},
            "regions": regions,
        })

    return {"node_id": node_id, "title": node["title"], "pages": pages}
