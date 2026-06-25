"""End-to-end per-page OCR pipeline (v2 — bbox-grounded, multi-stage).

Stages per page:
  1. PyMuPDF text layer  → raw text + bbox blocks
  2. Render 300-DPI PNG  → on disk for Phase 2 / viz
  3. Render 200-DPI PNG  → for OCR call (token-budget friendly)
  4. dots.mocr layout    → list[LayoutBox]
  5. Per-region reconcile → list[TextBlock] with bbox provenance
  6. Image extract+classify (context-aware captions)
  7. Structured table extract (re-prompt per Table bbox)
  8. Frequency-cue mining
  9. Render reconciled_markdown from blocks + images + tables
 10. Persist .md + .json + status

CLI:
  uv run python -m gfta.ocr.pipeline --health
  uv run python -m gfta.ocr.pipeline --manual <id> --page N
  uv run python -m gfta.ocr.pipeline --manual <id>
  uv run python -m gfta.ocr.pipeline --all
"""
from __future__ import annotations

from dotenv import load_dotenv
load_dotenv()

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Optional

import fitz
from PIL import Image
import io
from rich.console import Console
from rich.progress import Progress, BarColumn, TextColumn, TimeRemainingColumn

from gfta.ocr.client import DotsMOCRClient
from gfta.ocr.dots_parser import parse_layout
from gfta.ocr.frequency import extract_frequency_cues
from gfta.ocr.image_classify import classify_image
from gfta.ocr.figure_decompose import decompose_figure
from gfta.ocr.image_extract import (
    extract_images_from_page,
    extract_images_from_layout,
    merge_image_records,
)
from gfta.ocr.image_utils import render_page_for_ocr
from gfta.ocr.overlay import render_overlay
from gfta.ocr.prompts import DOTS_LAYOUT_FULL_EN
from gfta.ocr.reconciler import reconcile_per_region, blocks_to_markdown
from gfta.ocr.polish import polish_page
from gfta.ocr.render import extract_text_layer, render_page_png
from gfta.ocr.schemas import LayoutBox, PageArtifact
from gfta.ocr.tables import extract_table

console = Console()
ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = ROOT / "data/processed/manifest.json"


def _page_paths(manual_id: str, page: int) -> dict[str, Path]:
    base_md  = ROOT / "data/processed/ocr_pages"  / manual_id
    base_img = ROOT / "data/processed/ocr_images" / manual_id
    base_tab = ROOT / "data/processed/ocr_tables" / manual_id
    base_st  = ROOT / "data/processed/ocr_pages"  / manual_id / "_status"
    for d in (base_md, base_img, base_tab, base_st):
        d.mkdir(parents=True, exist_ok=True)
    return {
        "md":       base_md / f"page_{page:04d}.md",
        "json":     base_md / f"page_{page:04d}.json",
        "image":    base_img / f"page_{page:04d}.png",
        "img_dir":  base_img,
        "tab_dir":  base_tab,
        "status":   base_st / f"page_{page:04d}.json",
    }


def _is_done(manual_id: str, page: int) -> bool:
    return _page_paths(manual_id, page)["md"].exists()


def _page_context_for_image(blocks: list, image_bbox: tuple) -> str:
    """Collect text blocks vertically near the image to use as caption context."""
    nearby = []
    iy = (image_bbox[1] + image_bbox[3]) / 2
    for b in blocks:
        by = (b.bbox[1] + b.bbox[3]) / 2
        if abs(by - iy) < 400 and b.role in ("body", "title", "header", "caption"):
            nearby.append(b.text)
    return "\n".join(nearby)[:3000]


async def process_page(
    client: DotsMOCRClient,
    pdf: fitz.Document,
    manual_id: str,
    page_num: int,
    seen_hashes: dict,
    skip_if_done: bool = True,
) -> PageArtifact:
    paths = _page_paths(manual_id, page_num)
    if skip_if_done and _is_done(manual_id, page_num):
        return PageArtifact.model_validate_json(paths["json"].read_text())

    t0 = time.time()
    page = pdf[page_num - 1]
    artifact = PageArtifact(manual_id=manual_id, page=page_num)

    # 1. PyMuPDF text layer
    text, wc = extract_text_layer(page)
    artifact.pymupdf_text = text
    artifact.pymupdf_word_count = wc

    # 2. Render 300-DPI PNG (persisted)
    render_page_png(page, paths["image"], dpi=300)
    artifact.page_image_path = str(paths["image"].relative_to(ROOT))

    # 3. Render 200-DPI PNG for OCR call
    page_png_bytes_200 = render_page_for_ocr(page, dpi=200)
    img_200 = Image.open(io.BytesIO(page_png_bytes_200))
    image_size_200 = img_200.size  # (w, h)

    # 4. dots.mocr layout
    try:
        dots_raw = await client.chat_image(page_png_bytes_200, DOTS_LAYOUT_FULL_EN,
                                           max_tokens=16384)
        boxes, rendered_md = parse_layout(dots_raw)
        artifact.dots_mocr_layout = boxes
        artifact.dots_mocr_markdown = rendered_md if rendered_md else dots_raw
    except Exception as e:
        artifact.errors.append(f"dots_mocr_layout_failed: {e}")
        boxes = []

    # 5. Per-region reconciliation → bbox-grounded TextBlocks
    try:
        artifact.text_blocks = reconcile_per_region(
            manual_id=manual_id, page_num=page_num, page=page,
            dots_layout=boxes, image_size=image_size_200,
        )
    except Exception as e:
        artifact.errors.append(f"reconcile_per_region_failed: {e}")

    # 6. Image extract — TWO paths combined:
    #    (a) embedded raster images via PyMuPDF.get_images()
    #    (b) layout-detected Picture bboxes from dots.mocr (cropped from page PNG)
    #    Path (b) is the primary path for vector figures (AXIOM, Nova, etc.)
    raster_records = extract_images_from_page(
        page, page_num, paths["img_dir"], seen_hashes=seen_hashes
    )
    layout_records = extract_images_from_layout(
        page_png_bytes_200, boxes, page_num, paths["img_dir"], seen_hashes=seen_hashes
    )
    img_records = merge_image_records(raster_records, layout_records)
    for rec in img_records:
        try:
            ctx = _page_context_for_image(artifact.text_blocks, rec["bbox"])
            ia = await classify_image(client, rec, context_text=ctx)

            # Recursive figure decomposition: only for content-rich figures.
            # Skip logos / icons / tiny images to save GPU time.
            if ia.image_type.value not in ("logo", "icon_or_warning") and                ia.relevance_score >= 0.3 and                (ia.width * ia.height) >= 200 * 200:
                try:
                    fc = await decompose_figure(client, ia.path, page_context=ctx)
                    if fc is not None:
                        from gfta.ocr.schemas import FigureContentInline
                        ia.figure_content = FigureContentInline(
                            figure_type=fc.figure_type,
                            title_or_caption=fc.title_or_caption,
                            summary=fc.summary,
                            labels=[l.model_dump() for l in fc.labels],
                            inner_tables=[t.model_dump() for t in fc.inner_tables],
                            key_values=[kv.model_dump() for kv in fc.key_values],
                        )
                except Exception as e:
                    artifact.errors.append(f"figure_decompose_failed[{rec['image_id']}]: {e}")

            artifact.images.append(ia)
        except Exception as e:
            artifact.errors.append(f"image_classify_failed[{rec['image_id']}]: {e}")

    # 7. Structured table extraction
    table_boxes = [b for b in boxes if b.kind == "table"]
    for k, tb in enumerate(table_boxes):
        table_id = f"p{page_num:04d}_t{k:02d}"
        try:
            tart = await extract_table(client, page_png_bytes_200, tb,
                                        table_id=table_id, page=page_num)
            if tart:
                artifact.tables.append(tart)
                (paths["tab_dir"] / f"{table_id}.json").write_text(
                    tart.model_dump_json(indent=2)
                )
        except Exception as e:
            artifact.errors.append(f"table_extract_failed[{table_id}]: {e}")

    # 8. Frequency cues
    try:
        artifact.frequency_cues = extract_frequency_cues(
            artifact.text_blocks, page=page_num
        )
    except Exception as e:
        artifact.errors.append(f"frequency_cues_failed: {e}")

    # 8b. POLISH PASS — clean key_values, upgrade image_type, dedupe tables
    polish_page(artifact)

    # 9. Render final markdown
    artifact.reconciled_markdown = blocks_to_markdown(
        artifact.text_blocks, artifact.images, artifact.tables,
    )

    artifact.reconciliation_trace = {
        "n_text_blocks": len(artifact.text_blocks),
        "n_blocks_dots_mocr": sum(1 for b in artifact.text_blocks if b.source == "dots_mocr"),
        "n_blocks_pymupdf":  sum(1 for b in artifact.text_blocks if b.source == "pymupdf"),
        "n_images": len(artifact.images),
        "n_tables": len(artifact.tables),
        "n_frequency_cues": len(artifact.frequency_cues),
        "image_size_200dpi": image_size_200,
    }
    artifact.processing_time_s = round(time.time() - t0, 2)

    # 10. Persist
    paths["md"].write_text(artifact.to_markdown_with_frontmatter())
    paths["json"].write_text(artifact.model_dump_json(indent=2))
    paths["status"].write_text(json.dumps({
        "page": page_num,
        "ok": not bool(artifact.errors),
        "errors": artifact.errors,
        "time_s": artifact.processing_time_s,
    }))

    # Auto-render bbox overlay (best-effort; never fails the page)
    try:
        render_overlay(paths["json"])
    except Exception as e:
        artifact.errors.append(f"overlay_render_failed: {e}")

    return artifact


async def process_manual(client: DotsMOCRClient, doc_entry: dict,
                         only_page: Optional[int] = None) -> None:
    manual_id = doc_entry["clean_id"]
    pdf = fitz.open(ROOT / doc_entry["source_path"])
    n_pages = pdf.page_count
    seen_hashes: dict = {}
    pages = [only_page] if only_page else list(range(1, n_pages + 1))

    with Progress(
        TextColumn(f"[bold cyan]{manual_id}"),
        BarColumn(), TextColumn("{task.completed}/{task.total}"),
        TimeRemainingColumn(),
        console=console,
    ) as prog:
        task = prog.add_task("ocr", total=len(pages))
        for p in pages:
            try:
                await process_page(client, pdf, manual_id, p, seen_hashes)
            except Exception as e:
                console.print(f"[red]page {p} failed: {e}")
            prog.advance(task)
    pdf.close()


async def amain(args):
    async with DotsMOCRClient() as client:
        if args.health:
            ok = await client.health()
            console.print(f"vLLM dots.mocr health: {'✅' if ok else '❌'}")
            return
        if not await client.health():
            console.print("[red]vLLM not reachable. Start: docker compose up -d dots_mocr")
            return

        manifest = json.loads(MANIFEST_PATH.read_text())
        targets = manifest["documents"]
        if args.manual:
            targets = [d for d in targets if d["clean_id"] == args.manual]
            if not targets:
                console.print(f"[red]Manual '{args.manual}' not in manifest")
                return
        for doc in targets:
            await process_manual(client, doc, only_page=args.page)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--manual", type=str)
    ap.add_argument("--page", type=int)
    ap.add_argument("--health", action="store_true")
    args = ap.parse_args()
    if not (args.all or args.manual or args.health):
        ap.error("pick --all, --manual <id>, or --health")
    asyncio.run(amain(args))


if __name__ == "__main__":
    main()