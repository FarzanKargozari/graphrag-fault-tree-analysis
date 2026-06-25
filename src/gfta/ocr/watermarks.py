"""Watermark / stamp detection and suppression.

Two strategies, applied in order:

1. STATIC blocklist: known watermark fragments, loaded from a config file
   (``watermark_patterns.json`` next to this module, overridable with the
   ``WATERMARK_PATTERNS`` env var). The shipped file contains INVENTED EXAMPLES
   only — populate it with the watermark strings observed in your own corpus.
   Easy, deterministic.

2. STATISTICAL detection: after a manual is fully OCR'd, find text blocks that
   appear on >= MIN_REPEAT_RATIO of pages in similar bbox positions.
   These are watermarks/page-headers/footers.

For the per-page pipeline we use only strategy (1). Strategy (2) runs
post-OCR as part of the section-stitching pass to flag any newly-discovered
watermarks for the next run.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_CONFIG = Path(__file__).with_name("watermark_patterns.json")


def load_patterns(path: str | os.PathLike | None = None) -> list[str]:
    """Load watermark regex fragments from the JSON config.

    Ships with invented examples; returns an empty list if the file is missing
    or malformed so the pipeline degrades gracefully (no watermark stripping).
    """
    cfg = Path(path or os.getenv("WATERMARK_PATTERNS", _DEFAULT_CONFIG))
    try:
        return list(json.loads(cfg.read_text()).get("patterns", []))
    except Exception:
        return []


KNOWN_WATERMARK_PATTERNS = load_patterns()
_WATERMARK_RX = (
    re.compile("|".join(KNOWN_WATERMARK_PATTERNS), re.I)
    if KNOWN_WATERMARK_PATTERNS
    else None
)


@dataclass
class WatermarkCheck:
    is_watermark: bool
    matched_pattern: str = ""


def is_watermark(text: str, manual_id: str = "") -> WatermarkCheck:
    """Return True if the text is a known watermark/stamp."""
    if not text or not text.strip() or _WATERMARK_RX is None:
        return WatermarkCheck(False)
    m = _WATERMARK_RX.search(text)
    if m:
        return WatermarkCheck(True, m.group(0))
    return WatermarkCheck(False)


def strip_watermark_phrases(text: str) -> str:
    """Remove any watermark substrings from a block of text."""
    if not text or _WATERMARK_RX is None:
        return text
    return _WATERMARK_RX.sub("", text)


def filter_watermarks(blocks, manual_id: str = "") -> tuple[list, list[str]]:
    """Return (kept_blocks, removed_texts)."""
    kept, removed = [], []
    for b in blocks:
        text = b.text if hasattr(b, "text") else b.get("text", "")
        check = is_watermark(text, manual_id=manual_id)
        if check.is_watermark:
            removed.append(text[:80])
        else:
            kept.append(b)
    return kept, removed
