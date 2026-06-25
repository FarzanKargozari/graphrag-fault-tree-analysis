"""Query specificity classifier → depth window for Qdrant filter.

Maps a free-text query to one of three Specificity tiers and a corresponding
depth range. Depth=1 are top-level PROBLEM nodes; depth 2+ are SUB_PROBLEM.
All matchable nodes have depth >= 1.
"""
from __future__ import annotations

import re

from gfta.schemas.node import Specificity

# Alarm / error codes common in industrial manuals
_CODE_RE = re.compile(
    r'\b([A-Z]{1,4}[-_]\d{3,6}|\d{4,6}|0x[0-9A-Fa-f]+)\b'
)

_SPECIFIC_KEYWORDS = frozenset([
    "alarm", "error code", "fault code", "fault number",
    "parameter", "encoder", "axis", "servo", "overload",
    "overcurrent", "overheat", "overvoltage", "bleeding",
    "pressure drop", "voltage", "current", "pid",
])


def classify_query(query: str) -> tuple[Specificity, int, int]:
    """Return (specificity, min_depth, max_depth) for the given query string."""
    q_lower = query.lower()
    tokens = query.strip().split()
    n_tokens = len(tokens)

    has_code = bool(_CODE_RE.search(query))
    has_specific_kw = any(kw in q_lower for kw in _SPECIFIC_KEYWORDS)

    if has_code or n_tokens >= 12:
        return Specificity.SPECIFIC, 2, 10
    elif n_tokens >= 5 or has_specific_kw:
        return Specificity.SYMPTOMATIC, 1, 5
    else:
        return Specificity.VAGUE, 1, 3
