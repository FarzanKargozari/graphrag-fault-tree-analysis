"""Extract embedded raster images from a PDF page and save them.

Dedupes by SHA1 across the manual so logos appearing on every page are stored
once but referenced by all pages.
"""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Iterable

import fitz
from PIL import Image


def _sha1(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()


def extract_images_from_page(
    page: fitz.Page,
    page_idx: int,
    out_dir: Path,
    seen_hashes: dict | None = None,
    min_dim: int = 32,
) -> list[dict]:
    """Save each embedded image to disk and return metadata records.

    Skips images smaller than `min_dim` on either side (likely decorative bullets).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    seen_hashes = seen_hashes if seen_hashes is not None else {}
    records: list[dict] = []

    img_list = page.get_images(full=True)
    for k, info in enumerate(img_list):
        xref = info[0]
        try:
            base = page.parent.extract_image(xref)
        except Exception:
            continue
        img_bytes = base["image"]
        ext = base.get("ext", "png")
        sha = _sha1(img_bytes)

        # Open with Pillow for dimensions + normalize to PNG
        try:
            pil = Image.open(io.BytesIO(img_bytes))
        except Exception:
            continue
        if pil.width < min_dim or pil.height < min_dim:
            continue

        # Bbox on the page (best effort)
        bbox = (0.0, 0.0, float(pil.width), float(pil.height))
        try:
            rects = page.get_image_rects(xref)
            if rects:
                r = rects[0]
                bbox = (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
        except Exception:
            pass

        # Dedupe: same content reused → reuse the existing path
        if sha in seen_hashes:
            path = seen_hashes[sha]
        else:
            fname = f"page_{page_idx:04d}_img_{k:02d}.png"
            path = out_dir / fname
            if pil.mode != "RGB":
                pil = pil.convert("RGB")
            pil.save(path, format="PNG", optimize=True)
            seen_hashes[sha] = path

        records.append({
            "image_id": f"p{page_idx:04d}_i{k:02d}",
            "page": page_idx,
            "bbox": bbox,
            "path": str(path),
            "sha1": sha,
            "width": pil.width,
            "height": pil.height,
            "ext": ext,
        })

    return records



def extract_images_from_layout(
    page_image_bytes: bytes,
    layout: list,
    page_idx: int,
    out_dir: Path,
    seen_hashes: dict | None = None,
    min_dim: int = 60,
) -> list[dict]:
    """Crop dots.mocr-detected Picture regions from the rendered page image.

    This is the primary path for VECTOR figures (AXIOM, Nova, etc.) where
    PyMuPDF.get_images() returns nothing because there are no embedded
    rasters. dots.mocr saw the figure visually; we crop the rendered PNG
    at its bbox and save that crop as an image artifact.

    Bboxes are in the same coordinate space as `page_image_bytes` (i.e. the
    200-DPI render used for dots.mocr).
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    seen_hashes = seen_hashes if seen_hashes is not None else {}
    records: list[dict] = []

    page_img = Image.open(io.BytesIO(page_image_bytes))
    pic_boxes = [b for b in layout if getattr(b, "kind", None) == "image"]

    for k, lb in enumerate(pic_boxes):
        bbox = lb.bbox
        x1, y1, x2, y2 = (max(0, int(v)) for v in bbox)
        x2 = min(page_img.width, x2)
        y2 = min(page_img.height, y2)
        if x2 - x1 < min_dim or y2 - y1 < min_dim:
            continue

        crop = page_img.crop((x1, y1, x2, y2))
        if crop.mode != "RGB":
            crop = crop.convert("RGB")
        buf = io.BytesIO()
        crop.save(buf, format="PNG", optimize=True)
        png_bytes = buf.getvalue()
        sha = hashlib.sha1(png_bytes).hexdigest()

        if sha in seen_hashes:
            path = seen_hashes[sha]
        else:
            fname = f"page_{page_idx:04d}_layout_{k:02d}.png"
            path = out_dir / fname
            path.write_bytes(png_bytes)
            seen_hashes[sha] = path

        records.append({
            "image_id": f"p{page_idx:04d}_L{k:02d}",
            "page": page_idx,
            "bbox": tuple(float(v) for v in bbox),
            "path": str(path),
            "sha1": sha,
            "width": crop.width,
            "height": crop.height,
            "ext": "png",
            "source": "layout_crop",
        })

    return records


def merge_image_records(*lists: list[dict]) -> list[dict]:
    """Combine records from multiple sources, deduping by sha1 + bbox overlap."""
    out: list[dict] = []
    seen_sha = set()
    seen_bbox: list[tuple] = []
    def _bbox_overlap(a, b, thr=0.7):
        ax1, ay1, ax2, ay2 = a
        bx1, by1, bx2, by2 = b
        ix1, iy1 = max(ax1, bx1), max(ay1, by1)
        ix2, iy2 = min(ax2, bx2), min(ay2, by2)
        iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
        inter = iw * ih
        if inter == 0: return False
        amin = min((ax2-ax1)*(ay2-ay1), (bx2-bx1)*(by2-by1))
        return inter / max(1, amin) >= thr

    for lst in lists:
        for rec in lst:
            if rec["sha1"] in seen_sha:
                continue
            dup = any(_bbox_overlap(rec["bbox"], b) for b in seen_bbox)
            if dup:
                continue
            out.append(rec)
            seen_sha.add(rec["sha1"])
            seen_bbox.append(rec["bbox"])
    return out
