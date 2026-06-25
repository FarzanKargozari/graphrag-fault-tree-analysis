"""Token-boundary post-processor.

Detects and splits OCR concatenation errors where a parenthetical quantity
got merged into a preceding part number/code:

  M12X354         →  M12X35  (4 pcs)        # if "4 pcs" follows nearby
  A290-7216-X2712 →  A290-7216-X271 (2 pcs) # ditto

Strategy:
- Look for tokens ending in 1–2 digits whose immediate following text contains
  "(N pcs)" or "(N pieces)" or "(N x)" patterns
- If the trailing digits of the part match the parenthetical N, strip them
- Conservative: only apply when high confidence (digit match)
"""
from __future__ import annotations

import re


# Find a part-number-like token ending in digits, followed soon after by "(N pcs)"
_QTY_RX = re.compile(r"\((\d+)\s*(?:pcs|pieces|pc|x|×)\b\.?\)", re.I)
# Part-number-like: alphanumeric with at least one letter and one digit, optional dashes/colons
_PART_RX = re.compile(r"\b([A-Z][A-Z0-9\-:]*\d{2,5})\b")


def fix_quantity_merge(text: str) -> tuple[str, list[str]]:
    """Return (corrected_text, list_of_corrections_made)."""
    corrections: list[str] = []
    if not text:
        return text, corrections

    # Find all parenthetical quantities and their positions
    qty_matches = list(_QTY_RX.finditer(text))
    if not qty_matches:
        return text, corrections

    out = text
    for qm in qty_matches:
        qty_n = qm.group(1)              # the digit count, e.g. "4"
        qty_start = qm.start()

        # Look backwards within ~120 chars for a part-like token ending in qty_n
        lookback = max(0, qty_start - 120)
        window = out[lookback:qty_start]

        # Find the last part-like token in window
        part_matches = list(_PART_RX.finditer(window))
        if not part_matches:
            continue
        pm = part_matches[-1]
        part_token = pm.group(1)

        # Only fix if part token ends with the quantity digit(s) AND the part
        # is "longer than expected" — i.e., stripping gives a still-valid token
        if not part_token.endswith(qty_n):
            continue
        stripped = part_token[: -len(qty_n)]
        # Must leave a still-plausible token (>= 4 chars, ends in alnum)
        if len(stripped) < 4 or not stripped[-1].isalnum():
            continue

        # Patch: replace the part_token with the stripped form, preserving
        # the rest of the document. Use the absolute index.
        abs_pm_start = lookback + pm.start()
        abs_pm_end   = lookback + pm.end()
        out = out[:abs_pm_start] + stripped + out[abs_pm_end:]

        corrections.append(f"{part_token} → {stripped}  (qty={qty_n} merged in)")

    return out, corrections
