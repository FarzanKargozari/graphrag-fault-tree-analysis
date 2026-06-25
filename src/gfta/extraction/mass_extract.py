"""Async mass extraction runner: sections → extracted_nodes JSON files.

Mirrors the structure of ocr/mass_run.py:
  - Async worker pool
  - Idempotent (skips already-extracted sections)
  - CohereExhaustedError → hard stop, no partial writes
  - Atomic file writes (tmp + rename) — safe for mid-run interruption
  - Section boundary overlap: last N chars of previous section appended
    to the next section's markdown to prevent cross-boundary splits
  - --retry flag reprocesses any sections missing output

Usage:
    uv run python -m gfta.extraction.mass_extract --manual <clean_id>
    uv run python -m gfta.extraction.mass_extract --all [--concurrency 4]
    uv run python -m gfta.extraction.mass_extract --retry
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
from pathlib import Path

from gfta.extraction.extractor import SectionExtraction, extract_section
from gfta.extraction.instructor_pool import StructuredPool
from gfta.ocr.cohere_pool import CohereExhaustedError, CohereKeyPool
from gfta.ocr.schemas import SectionArtifact

log = logging.getLogger("mass_extract")

ROOT = Path(__file__).resolve().parents[3]
SECTIONS_DIR = ROOT / "data/processed/ocr_sections"
EXTRACTED_DIR = ROOT / "data/processed/extracted_nodes"
MANIFEST_PATH = ROOT / "data/processed/manifest.json"

OVERLAP_CHARS = 800  # tail chars from previous section injected as boundary context


def _load_doc_metas() -> dict[str, dict]:
    manifest = json.loads(MANIFEST_PATH.read_text())
    return {d["clean_id"]: d for d in manifest["documents"]}


def _discover_sections(manual_id: str) -> list[Path]:
    in_dir = SECTIONS_DIR / manual_id
    if not in_dir.exists():
        return []

    out_dir = EXTRACTED_DIR / manual_id
    sections = sorted(in_dir.glob("*.json"))
    return [s for s in sections if not (out_dir / s.name).exists()]


def _apply_section_overlap(section: SectionArtifact, prev_tail: str) -> SectionArtifact:
    """Prepend the tail of the previous section to catch cross-boundary fault descriptions."""
    if not prev_tail:
        return section
    overlap_block = (
        f"\n<!-- CONTEXT FROM PREVIOUS SECTION (boundary overlap) -->\n"
        f"{prev_tail}\n"
        f"<!-- END BOUNDARY CONTEXT -->\n\n"
    )
    return SectionArtifact(
        section_id=section.section_id,
        manual_id=section.manual_id,
        title=section.title,
        level=section.level,
        pages=section.pages,
        markdown=overlap_block + section.markdown,
        n_text_blocks=section.n_text_blocks,
        n_images=section.n_images,
        n_tables=section.n_tables,
    )


def _atomic_write(path: Path, content: str) -> None:
    """Write content atomically: write to .tmp then rename."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(content)
    tmp.rename(path)


async def _worker(
    work_q: asyncio.Queue,
    stop_event: asyncio.Event,
    pool: StructuredPool,
    doc_metas: dict[str, dict],
    results: dict,
):
    while True:
        if stop_event.is_set():
            try:
                item = work_q.get_nowait()
                work_q.task_done()
            except asyncio.QueueEmpty:
                return
            continue

        item = await work_q.get()
        if item is None:
            work_q.task_done()
            return

        manual_id, section_path, prev_tail = item
        t0 = time.time()

        try:
            section = SectionArtifact.model_validate_json(section_path.read_text())
            section = _apply_section_overlap(section, prev_tail)
            doc_meta = doc_metas[manual_id]

            extraction: SectionExtraction = await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: extract_section(section, doc_meta, pool),
            )

            out_dir = EXTRACTED_DIR / manual_id
            out_dir.mkdir(parents=True, exist_ok=True)
            _atomic_write(out_dir / section_path.name, extraction.model_dump_json(indent=2))

            elapsed = time.time() - t0
            results["ok"] += 1
            log.info(
                "✅ %s/%s  nodes=%d  %.1fs",
                manual_id, section_path.stem, len(extraction.nodes), elapsed,
            )

        except CohereExhaustedError as exc:
            results["failed"] += 1
            log.error("FATAL: Cohere exhausted on %s/%s — halting: %s",
                      manual_id, section_path.stem, exc)
            stop_event.set()

        except Exception as exc:
            results["failed"] += 1
            log.exception("Failed %s/%s: %s", manual_id, section_path.stem, exc)
            if CohereKeyPool().all_exhausted():
                log.error("FATAL: all Cohere keys dead — halting")
                stop_event.set()

        finally:
            work_q.task_done()


async def _run(
    manual_filter: list[str] | None = None,
    concurrency: int = 4,
    retry: bool = False,  # kept for CLI compat; behavior is always idempotent (skips existing)
):
    doc_metas = _load_doc_metas()
    targets = list(doc_metas.keys())
    if manual_filter:
        targets = [m for m in targets if m in manual_filter]

    pool = StructuredPool()
    if not CohereKeyPool().keys:
        print("❌ No Cohere keys configured.")
        return

    # Build work queue with per-manual section ordering + overlap context
    work: list[tuple[str, Path, str]] = []
    for mid in targets:
        sections = _discover_sections(mid)
        prev_tail = ""
        for s in sections:
            work.append((mid, s, prev_tail))
            # Compute tail for next section (read markdown from section file)
            try:
                sec = SectionArtifact.model_validate_json(s.read_text())
                prev_tail = sec.markdown[-OVERLAP_CHARS:] if sec.markdown else ""
            except Exception:
                prev_tail = ""

    if not work:
        print("✅ Nothing to extract (all sections done). Use --retry to reprocess.")
        return

    print(f"Extracting {len(work)} sections across {len(targets)} manual(s)  "
          f"(concurrency={concurrency})")

    q: asyncio.Queue = asyncio.Queue()
    for item in work:
        await q.put(item)
    for _ in range(concurrency):
        await q.put(None)

    stop_event = asyncio.Event()
    results = {"ok": 0, "failed": 0}

    workers = [
        asyncio.create_task(_worker(q, stop_event, pool, doc_metas, results))
        for _ in range(concurrency)
    ]
    await asyncio.gather(*workers)

    print(f"\n✅ Done: {results['ok']} ok  ❌ {results['failed']} failed")
    if stop_event.is_set():
        print("⚠️  Run halted early (Cohere exhausted). Run with --retry after topping up keys.")


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    )
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", type=str)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--retry", action="store_true")
    args = ap.parse_args()

    if not (args.manual or args.all or args.retry):
        ap.error("pick --manual <id>, --all, or --retry")

    manual_filter = [args.manual] if args.manual else None
    asyncio.run(_run(manual_filter=manual_filter, concurrency=args.concurrency, retry=args.retry))


if __name__ == "__main__":
    main()
