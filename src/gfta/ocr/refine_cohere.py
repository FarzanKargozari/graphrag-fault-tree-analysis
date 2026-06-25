"""Targeted refiner: for pages with broken Cohere classifications, re-call
Cohere ONLY for the affected images and patch the existing JSON in place.

DOES NOT re-run dots.mocr layout, OCR, or any image extraction.
Just hits Cohere for image_classify._stage2_cohere on broken records.

Skips pages whose images are already healthy (image_type != 'unknown').
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from pathlib import Path
from typing import Optional

import fitz

from gfta.ocr.cohere_pool import CohereKeyPool, CohereExhaustedError
from gfta.ocr.image_classify import (
    classify_image, _stage2_cohere, COHERE_CLASSIFY_PROMPT,
    _strip_watermark_phrases,
)
from gfta.ocr.client import DotsMOCRClient
from gfta.ocr.dashboard import MassRunDashboard, discover_manuals
from gfta.ocr.notifier import notifier
from gfta.ocr.json_safe import parse_first_json
from gfta.ocr.image_classify import ImageType


ROOT = Path(__file__).resolve().parents[3]
log = logging.getLogger("refine")


def is_image_broken(img: dict) -> bool:
    """An image is broken if Cohere never wrote anything to it."""
    if img.get("image_type") != "unknown":
        return False
    if img.get("caption") and img["caption"].strip():
        return False
    if img.get("context_aware_caption") and img["context_aware_caption"].strip():
        return False
    fc = img.get("figure_content") or {}
    if fc.get("summary") or fc.get("key_values") or fc.get("labels"):
        return False
    return True


def page_needs_refinement(page_json_path: Path) -> tuple[bool, list[int]]:
    """Returns (needs_refinement, list_of_broken_image_indices)."""
    d = json.loads(page_json_path.read_text())
    images = d.get("images", [])
    broken = [i for i, img in enumerate(images) if is_image_broken(img)]
    return (len(broken) > 0, broken)


def reconstruct_page_context(d: dict) -> str:
    """Build the page context string we pass to Cohere — uses the existing
    text_blocks (already extracted by dots.mocr, no need to re-run)."""
    blocks = d.get("text_blocks", []) or []
    text_parts = []
    for b in blocks:
        if b.get("role") in ("body", "title", "header", "caption"):
            t = (b.get("text") or "").strip()
            if t:
                text_parts.append(t)
    return "\n".join(text_parts)[:3000]


async def refine_one_image(
    client: DotsMOCRClient,
    image_record: dict,
    context_text: str,
) -> Optional[dict]:
    """Re-classify one image. Returns dict of fields to merge back into JSON."""
    # Build classify_image's expected record shape from the JSON image
    record = {
        "image_id":  image_record["image_id"],
        "page":      image_record["page"],
        "bbox":      image_record["bbox"],
        "path":      image_record["path"],
        "sha1":      image_record.get("sha1", ""),
        "width":     image_record.get("width", 800),
        "height":    image_record.get("height", 600),
    }
    # If path is relative, make absolute
    p = Path(record["path"])
    if not p.is_absolute():
        p = ROOT / p
    if not p.exists():
        # Try alternate location
        for alt in [
            ROOT / "data/processed/ocr_images" / image_record.get("path", ""),
            ROOT / image_record.get("path", ""),
        ]:
            if alt.exists():
                p = alt
                break
    if not p.exists():
        log.warning("Image file missing: %s", record["path"])
        return None
    record["path"] = str(p)

    try:
        artifact = await classify_image(client, record, context_text=context_text)
    except CohereExhaustedError:
        raise
    except Exception as e:
        log.warning("classify_image failed for %s: %s",
                    image_record["image_id"], e)
        return None

    # Validate it actually got something
    if artifact.image_type == ImageType.UNKNOWN and not artifact.caption.strip():
        # Cohere call returned empty — don't write garbage back
        return None

    return {
        "image_type":            artifact.image_type.value,
        "caption":               artifact.caption,
        "context_aware_caption": artifact.context_aware_caption,
        "ocr_text_in_image":     artifact.ocr_text_in_image,
        "relevance_score":       artifact.relevance_score,
    }


async def refine_one_page(
    client: DotsMOCRClient,
    page_json_path: Path,
) -> tuple[int, int]:
    """Refine a single page. Returns (n_refined, n_failed)."""
    d = json.loads(page_json_path.read_text())
    images = d.get("images", [])
    if not images:
        return (0, 0)

    context_text = reconstruct_page_context(d)
    n_refined = 0
    n_failed = 0

    for img in images:
        if not is_image_broken(img):
            continue
        try:
            updates = await refine_one_image(client, img, context_text)
        except CohereExhaustedError:
            raise
        if updates is None:
            n_failed += 1
            continue
        # Merge updates in-place
        img.update(updates)
        # Strip watermarks again on the new captions
        for k in ("caption", "context_aware_caption", "ocr_text_in_image"):
            if k in img:
                img[k] = _strip_watermark_phrases(img[k])
        n_refined += 1

    if n_refined > 0:
        # Atomic write
        tmp = page_json_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False))
        tmp.replace(page_json_path)

        # Also regenerate the .md file from the updated JSON
        md_path = page_json_path.with_suffix(".md")
        if md_path.exists():
            try:
                from gfta.ocr.markdown_render import render_page_markdown
                md_text = render_page_markdown(d)
                md_path.write_text(md_text)
            except ImportError:
                # markdown_render module name differs; skip md regeneration
                # (the JSON is the source of truth anyway)
                pass

    return (n_refined, n_failed)


async def _worker(
    work_q: asyncio.Queue,
    dash: MassRunDashboard,
    stop_event: asyncio.Event,
    client: DotsMOCRClient,
):
    while True:
        if stop_event.is_set():
            try:
                work_q.get_nowait()
                work_q.task_done()
                continue
            except asyncio.QueueEmpty:
                return
        item = await work_q.get()
        if item is None:
            work_q.task_done()
            return
        manual_id, page_num, page_path = item
        dash.start_page(manual_id, page_num)
        notifier().notify_page_started(manual_id, page_num)
        t0 = time.time()
        try:
            n_ref, n_fail = await refine_one_page(client, page_path)
            elapsed = time.time() - t0
            ok = n_ref > 0 or n_fail == 0
            err_str = f"{n_fail} images failed" if n_fail else ""
            dash.record_page(manual_id, page_num, ok=ok, time_s=elapsed,
                             error=err_str, needs_cohere_retry=False)
            notifier().notify_page_done(
                manual_id, page_num, time_s=elapsed,
                n_text=0, n_images=n_ref, n_tables=0,
                n_kvs=0, n_labels=0,
                success=ok, error=err_str,
            )
        except CohereExhaustedError as e:
            elapsed = time.time() - t0
            dash.event(f"FATAL: Cohere exhausted on {manual_id} p{page_num}",
                       kind="fail")
            dash.record_page(manual_id, page_num, ok=False, time_s=elapsed,
                             error="cohere_exhausted", needs_cohere_retry=True)
            notifier().notify_pool_exhausted(CohereKeyPool().status_lines())
            stop_event.set()
            log.error("Cohere exhausted; halting refine: %s", e)
        except Exception as e:
            elapsed = time.time() - t0
            err_str = f"{type(e).__name__}: {e}"[:200]
            dash.record_page(manual_id, page_num, ok=False, time_s=elapsed,
                             error=err_str, needs_cohere_retry=False)
            log.exception("Refine failed for %s p%d", manual_id, page_num)
        finally:
            work_q.task_done()


async def _run(manual_filter: Optional[list[str]] = None,
               concurrency: int = 4):
    pool = CohereKeyPool()
    if pool.n_available() == 0:
        print("❌ FATAL: No Cohere keys available")
        return
    print(f"🔑 {pool.n_available()}/{len(pool.keys)} Cohere keys available")

    manuals = discover_manuals(ROOT)
    if manual_filter:
        manuals = [m for m in manuals if m["clean_id"] in manual_filter]

    # Scan for broken pages
    print("Scanning for broken pages...")
    work = []
    for m in manuals:
        mid = m["clean_id"]
        out_dir = ROOT / "data/processed/ocr_pages" / mid
        if not out_dir.exists():
            continue
        for jf in sorted(out_dir.glob("page_*.json")):
            page_num = int(jf.stem.split("_")[1])
            needs, broken_indices = page_needs_refinement(jf)
            if needs:
                work.append((mid, page_num, jf, len(broken_indices)))

    if not work:
        print("✅ No broken pages found — nothing to refine.")
        return

    total_imgs = sum(w[3] for w in work)
    print(f"▶ {len(work)} pages with {total_imgs} broken images to refine")
    print(f"  Concurrency: {concurrency}")
    print(f"  Estimated wall-clock: ~{int(total_imgs * 4 / concurrency / 60)} min")
    print()

    dash = MassRunDashboard(manuals)
    work_q: asyncio.Queue = asyncio.Queue()
    for mid, pg, jf, _ in work:
        await work_q.put((mid, pg, jf))

    notifier().notify_run_started(
        n_pages=len(work), n_manuals=len(set(w[0] for w in work)),
        concurrency=concurrency,
    )

    stop_event = asyncio.Event()
    run_start = time.time()
    async with DotsMOCRClient() as client:
        with dash.live():
            workers = [
                asyncio.create_task(_worker(work_q, dash, stop_event, client))
                for _ in range(concurrency)
            ]
            await work_q.join()
            for _ in workers:
                await work_q.put(None)
            await asyncio.gather(*workers)

    halted = stop_event.is_set()
    elapsed = time.time() - run_start
    notifier().notify_run_complete(
        n_success=dash.successes_now, n_failed=dash.failures_seen,
        elapsed_s=elapsed, halted=halted,
    )
    print()
    print("=" * 60)
    print("REFINE " + ("HALTED" if halted else "COMPLETE"))
    print("=" * 60)
    print(f"  Pages refined: {dash.successes_now}")
    print(f"  Failures: {dash.failures_seen}")


def main():
    logging.basicConfig(level=logging.WARNING)
    ap = argparse.ArgumentParser()
    ap.add_argument("--manuals", type=str, default="")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--scan-only", action="store_true",
                    help="Just count broken pages, don't call Cohere")
    args = ap.parse_args()

    if args.scan_only:
        from collections import Counter
        from pathlib import Path as _P
        root = _P("data/processed/ocr_pages")
        per_manual = Counter()
        total = 0; broken_pages = 0; broken_imgs = 0
        for jf in sorted(root.rglob("page_*.json")):
            total += 1
            needs, indices = page_needs_refinement(jf)
            if needs:
                broken_pages += 1
                broken_imgs += len(indices)
                per_manual[jf.parent.name] += 1
        print(f"Total pages:        {total}")
        print(f"Pages needing recall: {broken_pages}")
        print(f"Images needing recall: {broken_imgs}")
        print()
        print("By manual:")
        for mid, n in sorted(per_manual.items()):
            print(f"  {mid:<48} {n:>4} pages")
        return
    manual_filter = [m.strip() for m in args.manuals.split(",") if m.strip()] or None
    asyncio.run(_run(manual_filter, args.concurrency))


if __name__ == "__main__":
    main()
