"""Stand-alone mass OCR runner with Rich dashboard + Cohere key rotation
+ Telegram notifications + hard-stop on Cohere exhaustion.

Resource model (mirrors pipeline.process_manual):
  - One DotsMOCRClient (shared across all workers, all manuals)
  - One fitz.Document per manual (held open while processing that manual)
  - One seen_hashes dict per manual (for image dedup state)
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

from gfta.ocr.dashboard import MassRunDashboard, discover_manuals
from gfta.ocr.cohere_pool import CohereKeyPool, CohereExhaustedError
from gfta.ocr.notifier import notifier
from gfta.ocr.client import DotsMOCRClient
from gfta.ocr.pipeline import process_page


ROOT = Path(__file__).resolve().parents[3]
log = logging.getLogger("mass_run")


# =============================================================================
# Worker — pulls (manual_id, page_num) tuples and processes them
# =============================================================================

async def _worker(
    work_q: asyncio.Queue,
    dash: MassRunDashboard,
    stop_event: asyncio.Event,
    client: DotsMOCRClient,
    pdfs: dict[str, fitz.Document],
    seen_hashes_per_manual: dict[str, dict],
    pdf_locks: dict[str, asyncio.Lock],
):
    """Process pages until queue drained or stop_event set.

    Resources:
      client          — shared HTTP client to dots.mocr (thread-safe via httpx)
      pdfs            — pre-opened fitz.Document per manual_id
      seen_hashes_per_manual — per-manual dedup state
      pdf_locks       — per-manual asyncio.Lock so we don't read-mutate one
                         fitz.Document concurrently from two workers
    """
    while True:
        if stop_event.is_set():
            try:
                item = work_q.get_nowait()
                work_q.task_done()
                continue
            except asyncio.QueueEmpty:
                return
        item = await work_q.get()
        if item is None:
            work_q.task_done()
            return

        manual_id, page_num = item
        dash.start_page(manual_id, page_num)
        notifier().notify_page_started(manual_id, page_num)
        t0 = time.time()

        try:
            pdf = pdfs[manual_id]
            seen_hashes = seen_hashes_per_manual[manual_id]
            lock = pdf_locks[manual_id]

            # fitz.Document is NOT safe for concurrent page-reads from the
            # same Document object. Serialize per-PDF access; concurrency
            # still holds across DIFFERENT PDFs.
            async with lock:
                artifact = await process_page(
                    client, pdf, manual_id, page_num, seen_hashes,
                )

            elapsed = time.time() - t0
            ok = not bool(artifact.errors)
            err_str = ", ".join(artifact.errors)[:200] if artifact.errors else ""
            cohere_dead = (CohereKeyPool().all_exhausted()
                           and any("cohere" in e.lower() for e in artifact.errors))
            dash.record_page(
                manual_id, page_num,
                ok=ok, time_s=elapsed, error=err_str,
                needs_cohere_retry=cohere_dead,
            )
            n_text = len(getattr(artifact, "text_blocks", []) or [])
            n_imgs = len(getattr(artifact, "images", []) or [])
            n_tbls = len(getattr(artifact, "tables", []) or [])
            n_kvs = sum(
                len(getattr(im.figure_content, "key_values", []) or [])
                for im in (getattr(artifact, "images", []) or [])
                if getattr(im, "figure_content", None) is not None
            )
            n_lbl = sum(
                len(getattr(im.figure_content, "labels", []) or [])
                for im in (getattr(artifact, "images", []) or [])
                if getattr(im, "figure_content", None) is not None
            )
            notifier().notify_page_done(
                manual_id, page_num, time_s=elapsed,
                n_text=n_text, n_images=n_imgs, n_tables=n_tbls,
                n_kvs=n_kvs, n_labels=n_lbl,
                success=ok, error=err_str,
            )

        except CohereExhaustedError as e:
            elapsed = time.time() - t0
            dash.event(
                f"FATAL: Cohere pool exhausted on {manual_id} p{page_num}",
                kind="fail",
            )
            dash.record_page(
                manual_id, page_num,
                ok=False, time_s=elapsed,
                error="cohere_exhausted (run halted)",
                needs_cohere_retry=True,
            )
            notifier().notify_pool_exhausted(CohereKeyPool().status_lines())
            notifier().notify_page_done(
                manual_id, page_num, time_s=elapsed,
                n_text=0, n_images=0, n_tables=0, n_kvs=0, n_labels=0,
                success=False, error="cohere_exhausted",
            )
            stop_event.set()
            log.error("Cohere fully exhausted; halting mass run: %s", e)

        except Exception as e:
            elapsed = time.time() - t0
            cohere_dead = CohereKeyPool().all_exhausted()
            err_str = f"{type(e).__name__}: {e}"[:200]
            dash.record_page(
                manual_id, page_num,
                ok=False, time_s=elapsed, error=err_str,
                needs_cohere_retry=cohere_dead,
            )
            notifier().notify_page_done(
                manual_id, page_num, time_s=elapsed,
                n_text=0, n_images=0, n_tables=0, n_kvs=0, n_labels=0,
                success=False, error=err_str,
            )
            log.exception("Page %s p%d failed", manual_id, page_num)
            if cohere_dead:
                dash.event("FATAL: Cohere pool fully dead, halting", kind="fail")
                stop_event.set()

        finally:
            work_q.task_done()


# =============================================================================
# Main runner
# =============================================================================

async def _run(
    manual_filter: Optional[list[str]] = None,
    concurrency: int = 4,
    pages_filter: Optional[list[int]] = None,
):
    manuals = discover_manuals(ROOT)
    if manual_filter:
        manuals = [m for m in manuals if m["clean_id"] in manual_filter]
    if not manuals:
        print("❌ No manuals match filter.")
        return

    # ---- Cohere pool sanity check -------------------------------------
    pool = CohereKeyPool()
    if not pool.keys:
        print("❌ FATAL: No Cohere keys configured.")
        print("   Set COHERE_API_KEY and optional COHERE_API_KEY_2, _3, ...")
        return
    n_active = pool.n_available()
    if n_active == 0:
        print("❌ FATAL: All Cohere keys exhausted/invalid.")
        for line in pool.status_lines():
            print(line)
        return
    print(f"🔑 {n_active}/{len(pool.keys)} Cohere keys available, starting mass run")

    # ---- Open all PDFs upfront ---------------------------------------
    manifest = json.loads((ROOT / "data/processed/manifest.json").read_text())
    docs_by_id = {d["clean_id"]: d for d in manifest["documents"]}

    pdfs: dict[str, fitz.Document] = {}
    pdf_locks: dict[str, asyncio.Lock] = {}
    seen_hashes_per_manual: dict[str, dict] = {}

    for m in manuals:
        mid = m["clean_id"]
        doc_entry = docs_by_id.get(mid)
        if not doc_entry:
            print(f"⚠ {mid} not found in manifest, skipping")
            continue
        pdf_path = ROOT / doc_entry["source_path"]
        if not pdf_path.exists():
            print(f"⚠ {mid}: PDF missing at {pdf_path}, skipping")
            continue
        try:
            pdfs[mid] = fitz.open(pdf_path)
            pdf_locks[mid] = asyncio.Lock()
            seen_hashes_per_manual[mid] = {}
        except Exception as e:
            print(f"⚠ {mid}: could not open PDF: {e}")
            continue

    if not pdfs:
        print("❌ No PDFs could be opened.")
        return

    # ---- Build retry queue path --------------------------------------
    retry_q_path = ROOT / "data/processed/ocr_pages/_retry_queue.json"
    dash = MassRunDashboard(manuals, retry_queue_path=retry_q_path)

    # ---- Build work queue (skipping done pages) ----------------------
    work_q: asyncio.Queue = asyncio.Queue()
    todo_count = 0
    for m in manuals:
        mid = m["clean_id"]
        if mid not in pdfs:
            continue
        out_dir = ROOT / "data/processed/ocr_pages" / mid
        for pg in range(1, m["total_pages"] + 1):
            if pages_filter and pg not in pages_filter:
                continue
            json_p = out_dir / f"page_{pg:04d}.json"
            if json_p.exists():
                continue
            await work_q.put((mid, pg))
            todo_count += 1

    if todo_count == 0:
        print("✅ Everything already done — nothing to do.")
        for pdf in pdfs.values():
            pdf.close()
        return

    print(f"▶ {todo_count} pages to process, concurrency={concurrency}")
    print()
    run_start = time.time()
    notifier().notify_run_started(
        n_pages=todo_count, n_manuals=len(pdfs), concurrency=concurrency,
    )

    # ---- Run with shared resources ------------------------------------
    stop_event = asyncio.Event()
    try:
        async with DotsMOCRClient() as client:
            with dash.live():
                workers = [
                    asyncio.create_task(_worker(
                        work_q, dash, stop_event,
                        client, pdfs, seen_hashes_per_manual, pdf_locks,
                    ))
                    for _ in range(concurrency)
                ]
                await work_q.join()
                for _ in workers:
                    await work_q.put(None)
                await asyncio.gather(*workers)
    finally:
        for pdf in pdfs.values():
            try:
                pdf.close()
            except Exception:
                pass

    # ---- Final summary ------------------------------------------------
    halted = stop_event.is_set()
    elapsed_total = time.time() - run_start
    notifier().notify_run_complete(
        n_success=dash.successes_now,
        n_failed=dash.failures_seen,
        elapsed_s=elapsed_total,
        halted=halted,
    )
    print()
    print("=" * 60)
    print("MASS RUN " + ("HALTED (Cohere exhausted)" if halted else "COMPLETE"))
    print("=" * 60)
    print(f"  Successes  : {dash.successes_now}")
    print(f"  Failures   : {dash.failures_seen}")
    print(f"  Retry-queue: {len(dash.retry_queue)}  ({retry_q_path})")
    print()
    print("Cohere key pool final state:")
    for line in pool.status_lines():
        print(line)


# =============================================================================
# CLI
# =============================================================================

def _parse_args():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manuals", type=str, default="",
                    help="Comma-separated clean_ids (default: all)")
    ap.add_argument("--concurrency", type=int, default=2,
                    help="Workers (L4 GPU: 2 is optimal; bigger GPUs use 4-8)")
    ap.add_argument("--pages", type=str, default="",
                    help="Comma-separated specific page numbers")
    ap.add_argument("--retry", action="store_true",
                    help="Process only pages from _retry_queue.json")
    return ap.parse_args()


def _load_retry_queue() -> tuple[Optional[list[str]], Optional[list[int]]]:
    p = ROOT / "data/processed/ocr_pages/_retry_queue.json"
    if not p.exists():
        return None, None
    try:
        items = json.loads(p.read_text())
    except Exception:
        return None, None
    manuals = sorted({i["manual_id"] for i in items})
    pages = sorted({i["page"] for i in items})
    return manuals, pages


def main():
    logging.basicConfig(
        level=logging.WARNING,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        filename=str(ROOT / "data/processed/mass_run.log"),
    )
    args = _parse_args()

    if args.retry:
        manuals, pages = _load_retry_queue()
        if not manuals:
            print("ℹ Retry queue is empty.")
            return
        print(f"▶ Retry mode: {len(manuals)} manuals, {len(pages)} pages")
        asyncio.run(_run(manuals, args.concurrency, pages))
        return

    manual_filter = [m.strip() for m in args.manuals.split(",") if m.strip()] or None
    pages_filter = [int(p) for p in args.pages.split(",") if p.strip()] or None
    asyncio.run(_run(manual_filter, args.concurrency, pages_filter))


if __name__ == "__main__":
    main()
