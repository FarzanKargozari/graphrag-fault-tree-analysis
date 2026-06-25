"""Aggregate per-page FrequencyCue objects into per-manual JSON.

Phase 1 OCR mines frequency cues ("most often", "rarely") and stores them
inside each PageArtifact. This module collects and persists them as a
dedicated file per manual, consumed by Phase 2 assembler for probability hints.

Usage:
    uv run python -m gfta.extraction.freq_cues --manual <clean_id>
    uv run python -m gfta.extraction.freq_cues --all
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from gfta.ocr.schemas import FrequencyCue, PageArtifact

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]
PAGES_DIR = ROOT / "data/processed/ocr_pages"
CUES_DIR = ROOT / "data/processed/frequency_cues"
MANIFEST_PATH = ROOT / "data/processed/manifest.json"


def aggregate_freq_cues(manual_id: str) -> dict:
    """Read all page artifacts for a manual and aggregate frequency cues.

    Returns a summary dict and writes CUES_DIR/<manual_id>.json.
    """
    CUES_DIR.mkdir(parents=True, exist_ok=True)
    in_dir = PAGES_DIR / manual_id

    all_cues: list[dict] = []
    pages_read = 0

    for pf in sorted(in_dir.glob("page_*.json")):
        try:
            page = PageArtifact.model_validate_json(pf.read_text())
        except Exception as exc:
            log.warning("Skipping %s: %s", pf.name, exc)
            continue

        pages_read += 1
        for cue in page.frequency_cues:
            all_cues.append({
                "page": page.page,
                **cue.model_dump(),
            })

    out = {
        "manual_id": manual_id,
        "pages_read": pages_read,
        "n_cues": len(all_cues),
        "cues": all_cues,
    }
    out_path = CUES_DIR / f"{manual_id}.json"
    out_path.write_text(json.dumps(out, indent=2))

    log.info("%s: %d cues from %d pages → %s", manual_id, len(all_cues), pages_read, out_path)
    return out


def load_freq_cues(manual_id: str) -> list[dict]:
    """Return aggregated frequency cues for a manual (empty list if not yet produced)."""
    path = CUES_DIR / f"{manual_id}.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text()).get("cues", [])
    except Exception:
        return []


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", type=str)
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()

    if not (args.manual or args.all):
        ap.error("pick --manual <id> or --all")

    manifest = json.loads(MANIFEST_PATH.read_text())
    targets = manifest["documents"]
    if args.manual:
        targets = [d for d in targets if d["clean_id"] == args.manual]

    total_cues = 0
    for doc in targets:
        result = aggregate_freq_cues(doc["clean_id"])
        print(f"  {doc['clean_id']}: {result['n_cues']} cues ({result['pages_read']} pages)")
        total_cues += result["n_cues"]

    print(f"\n✅ Total frequency cues: {total_cues}")


if __name__ == "__main__":
    main()
