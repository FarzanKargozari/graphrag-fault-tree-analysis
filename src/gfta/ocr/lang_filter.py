"""Language sanity filters.

For our 5 manuals (all English), any text block dominated by CJK characters
is almost certainly garbage from:
  - PyMuPDF mis-decoding CID-keyed fonts (AXIOM manuals are notorious for this)
  - dots.mocr hallucinating on low-confidence visual regions

Per-manual language is read from data/processed/machine_registry.json
(field 'language' if present; defaults to 'en').
"""
from __future__ import annotations

import json
import re
from pathlib import Path

# Unicode ranges
_CJK_RX = re.compile(
    r"["
    r"\u3000-\u303f"     # CJK punctuation
    r"\u3040-\u309f"     # Hiragana
    r"\u30a0-\u30ff"     # Katakana
    r"\u3400-\u4dbf"     # CJK ext A
    r"\u4e00-\u9fff"     # CJK unified
    r"\uac00-\ud7af"     # Hangul
    r"\uf900-\ufaff"     # CJK compat
    r"\uff00-\uffef"     # Halfwidth/fullwidth
    r"]"
)

# Garbled CID-decoded sequences often look like long runs of unassigned chars
_PRIVATE_USE_RX = re.compile(r"[\ue000-\uf8ff]")


def cjk_ratio(text: str) -> float:
    if not text:
        return 0.0
    n = len(_CJK_RX.findall(text)) + len(_PRIVATE_USE_RX.findall(text))
    return n / len(text)


def is_likely_garbage(text: str, manual_language: str = "en",
                      cjk_threshold: float = 0.05) -> bool:
    """For an English manual, >5% CJK characters means the text is garbage."""
    if manual_language != "en":
        return False
    return cjk_ratio(text) > cjk_threshold


def strip_cjk(text: str) -> str:
    """Remove CJK runs from a string (use on PyMuPDF output for EN manuals)."""
    return _CJK_RX.sub("", _PRIVATE_USE_RX.sub("", text))


def manual_language(manual_id: str) -> str:
    """Look up language from machine_registry.json; default 'en'."""
    try:
        registry_path = Path(__file__).resolve().parents[3] / \
                        "data/processed/machine_registry.json"
        registry = json.loads(registry_path.read_text())
        for entry in registry:
            if entry.get("clean_id") == manual_id:
                return entry.get("language", "en")
    except Exception:
        pass
    return "en"
