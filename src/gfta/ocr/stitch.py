"""Cross-page section stitching.

Runs AFTER the per-page pipeline finishes. Walks through all page artifacts
of a manual, groups them into logical sections using H1/H2 markdown headings
found in reconciled_markdown, then emits SectionArtifact files into
data/processed/ocr_sections/<manual>/.

H3/H4 content is folded into the current section (no new section break).
Pages with no headings are appended to the active section.

Phase 2's chunker consumes these section artifacts (not raw pages).

Usage:
    uv run python -m gfta.ocr.stitch --manual <clean_id>
    uv run python -m gfta.ocr.stitch --all
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from gfta.ocr.schemas import PageArtifact, SectionArtifact


ROOT = Path(__file__).resolve().parents[3]
PAGES_DIR    = ROOT / "data/processed/ocr_pages"
SECTIONS_DIR = ROOT / "data/processed/ocr_sections"

# Only H1 (##) and H2 (##) create new sections; deeper headings fold in.
SECTION_HEADING_RE = re.compile(r'^(#{1,2})\s+(.+)$', re.MULTILINE)


def _slug(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.lower()).strip("_")
    return s[:max_len] or "section"


def stitch_manual(manual_id: str) -> int:
    """Stitch pages for one manual into section artifacts. Returns section count."""
    in_dir  = PAGES_DIR / manual_id
    out_dir = SECTIONS_DIR / manual_id
    out_dir.mkdir(parents=True, exist_ok=True)

    page_files = sorted(in_dir.glob("page_*.json"))
    if not page_files:
        return 0

    sections: list[SectionArtifact] = []
    current: SectionArtifact | None = None
    section_counter = 0

    def _flush():
        nonlocal current
        if current is not None:
            sections.append(current)
            current = None

    def _new_section(title: str, level: int, page_num: int, heading_md: str) -> SectionArtifact:
        nonlocal section_counter
        section_counter += 1
        return SectionArtifact(
            section_id=f"{manual_id}_s{section_counter:04d}_{_slug(title)}",
            manual_id=manual_id,
            title=title,
            level=level,
            pages=[page_num],
            markdown=heading_md + "\n\n",
        )

    for pf in page_files:
        try:
            page = PageArtifact.model_validate_json(pf.read_text())
        except Exception:
            continue

        md = page.reconciled_markdown
        if not md.strip():
            continue

        # Find H1/H2 heading positions in this page's markdown
        heading_matches = list(SECTION_HEADING_RE.finditer(md))

        if not heading_matches:
            # No section-level headings — append entire page to current section
            if current is None:
                section_counter += 1
                current = SectionArtifact(
                    section_id=f"{manual_id}_s{section_counter:04d}_preamble",
                    manual_id=manual_id,
                    title="(preamble)",
                    level=1,
                    pages=[page.page],
                )
            if page.page not in current.pages:
                current.pages.append(page.page)
            current.markdown += md + "\n\n"
            current.n_text_blocks += md.count("\n\n")
            current.n_images += len(page.images)
            current.n_tables += len(page.tables)
            continue

        # Split page markdown around H1/H2 headings
        pos = 0
        for m in heading_matches:
            # Content before this heading → append to current section
            pre = md[pos:m.start()].strip()
            if pre and current is not None:
                if page.page not in current.pages:
                    current.pages.append(page.page)
                current.markdown += pre + "\n\n"
                current.n_text_blocks += pre.count("\n\n")

            # Start new section at this heading
            _flush()
            level = len(m.group(1))
            title = m.group(2).strip()
            heading_md = m.group(0)
            current = _new_section(title, level, page.page, heading_md)
            pos = m.end()

        # Remaining content after last heading on this page
        tail = md[pos:].strip()
        if tail and current is not None:
            if page.page not in current.pages:
                current.pages.append(page.page)
            current.markdown += tail + "\n\n"
            current.n_text_blocks += tail.count("\n\n")
            current.n_images += len(page.images)
            current.n_tables += len(page.tables)

    _flush()

    # Persist
    for s in sections:
        (out_dir / f"{s.section_id}.md").write_text(
            f"---\nmanual: {s.manual_id}\nsection_id: {s.section_id}\n"
            f"title: {s.title}\nlevel: {s.level}\npages: {s.pages}\n"
            f"n_text_blocks: {s.n_text_blocks}\nn_images: {s.n_images}\n"
            f"n_tables: {s.n_tables}\n---\n\n" + s.markdown
        )
        (out_dir / f"{s.section_id}.json").write_text(s.model_dump_json(indent=2))

    return len(sections)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", type=str)
    ap.add_argument("--all", action="store_true")
    args = ap.parse_args()
    if not (args.manual or args.all):
        ap.error("pick --manual <id> or --all")

    manifest = json.loads((ROOT / "data/processed/manifest.json").read_text())
    targets = manifest["documents"]
    if args.manual:
        targets = [d for d in targets if d["clean_id"] == args.manual]

    total = 0
    for doc in targets:
        n = stitch_manual(doc["clean_id"])
        print(f"  {doc['clean_id']}: {n} sections")
        total += n
    print(f"\n✅ Total sections produced: {total}")


if __name__ == "__main__":
    main()
