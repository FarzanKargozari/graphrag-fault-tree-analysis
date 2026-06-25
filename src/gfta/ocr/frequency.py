"""Frequency-cue extraction (Upgrade 6).

Mines probability hints from text blocks to feed Phase 2's prior_probability
field on FaultNode. Pure regex pass — fast, deterministic, no API calls.
"""
from __future__ import annotations

import re
from typing import Iterable

from gfta.ocr.schemas import FrequencyCue, TextBlock


# Pattern → (cue_type, weight)
PATTERNS: list[tuple[re.Pattern, str, float]] = [
    (re.compile(r"\b(most\s+(?:often|commonly)|typically|usually|in\s+most\s+cases)\b", re.I), "high", 0.85),
    (re.compile(r"\b(commonly|frequently|often)\b", re.I), "medium", 0.65),
    (re.compile(r"\b(sometimes|occasionally|may\s+(?:also|cause))\b", re.I), "low", 0.35),
    (re.compile(r"\b(rare(?:ly)?|seldom|unlikely|in\s+rare\s+cases)\b", re.I), "rare", 0.10),
    (re.compile(r"\b(?:first|begin\s+by|start\s+by|check\s+first)\b", re.I), "first_check", 0.90),
    (re.compile(r"\b(?:if\s+.{0,40}\s+(?:then|check|verify))\b", re.I), "conditional", 0.50),
]


def extract_frequency_cues(blocks: Iterable[TextBlock], page: int) -> list[FrequencyCue]:
    cues: list[FrequencyCue] = []
    seq = 0
    for blk in blocks:
        for pat, cue_type, weight in PATTERNS:
            for m in pat.finditer(blk.text):
                seq += 1
                # Capture surrounding sentence (best-effort)
                start = max(0, m.start() - 80)
                end   = min(len(blk.text), m.end() + 80)
                ctx = blk.text[start:end].strip()
                cues.append(FrequencyCue(
                    cue_id=f"p{page:04d}_fc{seq:03d}",
                    page=page,
                    bbox=blk.bbox,
                    text_span=m.group(0),
                    cue_type=cue_type,
                    weight=weight,
                    context=ctx,
                ))
    return cues
