"""Robust JSON extraction from LLM outputs.

LLMs sometimes append a second object after the first, or emit fenced JSON,
or include trailing prose. We use json.JSONDecoder.raw_decode() which stops
at the end of the first valid JSON value — handling all of these gracefully.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional


_FENCE_START = re.compile(r"^\s*```[a-zA-Z]*\s*", re.M)
_FENCE_END   = re.compile(r"\s*```\s*$", re.M)


def _strip_fences(s: str) -> str:
    s = _FENCE_START.sub("", s, count=1)
    s = _FENCE_END.sub("", s, count=1)
    return s.strip()


def parse_first_json(raw: str, expect: str = "any") -> Optional[Any]:
    """Return the FIRST valid JSON value in `raw`, or None.

    `expect`: "object" | "array" | "any"
    """
    if not raw:
        return None
    s = _strip_fences(raw.strip())
    decoder = json.JSONDecoder()

    # Find candidate starting characters
    targets = []
    if expect in ("object", "any"):
        targets.append("{")
    if expect in ("array", "any"):
        targets.append("[")

    for i, ch in enumerate(s):
        if ch in targets:
            try:
                obj, _ = decoder.raw_decode(s[i:])
                return obj
            except json.JSONDecodeError:
                continue
    return None


def parse_all_json_objects(raw: str) -> list[dict]:
    """Return all top-level JSON objects in raw text (for multi-object outputs)."""
    if not raw:
        return []
    s = _strip_fences(raw.strip())
    decoder = json.JSONDecoder()
    out: list[dict] = []
    i = 0
    while i < len(s):
        if s[i] == "{":
            try:
                obj, end = decoder.raw_decode(s[i:])
                if isinstance(obj, dict):
                    out.append(obj)
                i += end
                continue
            except json.JSONDecodeError:
                pass
        i += 1
    return out
