"""Post-OCR polish pass.

Runs once on every PageArtifact at the END of process_page().

Fixes:
  1. ImageArtifact.image_type lags figure_content.figure_type → upgrade.
  2. key_values still contain "(N pcs)" glued onto values → strip + space.
  3. inner_tables that 1:1 duplicate key_values → drop.
  4. labels[] also need quantity-merge + space-inject cleanup.
  5. Promote name/value patterns from labels[] into key_values[] so they
     reach the rendered markdown (Cohere sometimes puts them in labels only).
"""
from __future__ import annotations

import re

from gfta.ocr.schemas import (
    PageArtifact, ImageArtifact, ImageType, FigureContentInline,
)
from gfta.ocr.token_boundary import fix_quantity_merge


_QTY_GLUED_RX = re.compile(
    r"(\w)(\(\d+\s*(?:pcs|pieces|pc|x|×)\b\.?\))",
    re.I,
)


def _inject_qty_space(text: str) -> str:
    """Insert a space between a word char and immediately-glued '(N pcs)'."""
    if not text:
        return text
    return _QTY_GLUED_RX.sub(r"\1 \2", text)


def _clean(text: str) -> str:
    """Apply both fix_quantity_merge then _inject_qty_space."""
    if not text:
        return text
    cleaned, _ = fix_quantity_merge(text)
    return _inject_qty_space(cleaned)


_FIGURE_TYPE_TO_IMAGE_TYPE = {
    "device_photo":        ImageType.DEVICE_PHOTO,
    "schematic":           ImageType.SCHEMATIC,
    "wiring_diagram":      ImageType.WIRING_DIAGRAM,
    "hydraulic_diagram":   ImageType.HYDRAULIC,
    "pneumatic_diagram":   ImageType.PNEUMATIC,
    "table_image":         ImageType.TABLE_IMAGE,
    "chart":               ImageType.CHART,
    "flowchart":           ImageType.FLOWCHART,
    "screenshot_hmi":      ImageType.SCREENSHOT,
    "error_code_list":     ImageType.ERROR_CODE,
    "icon_or_warning":     ImageType.ICON,
    "logo":                ImageType.LOGO,
    "unknown":             ImageType.UNKNOWN,
}
for _name, _key in (
    ("ASSEMBLY",    "assembly_drawing"),
    ("DIMENSIONAL", "dimensional_drawing"),
    ("EXPLODED",    "exploded_view"),
):
    if hasattr(ImageType, _name):
        _FIGURE_TYPE_TO_IMAGE_TYPE[_key] = getattr(ImageType, _name)


# Patterns to extract name/value from a single-line label
# Examples:
#   "J1-axis 0°"                       -> ("J1-axis", "0°")
#   "Forklift capacity Max:300kg"      -> ("Forklift capacity", "Max:300kg")
#   "Forklift capacity: 300kg"         -> ("Forklift capacity", "300kg")
#   "Bracket A290-7216-X271 (2 pcs)"   -> ("Bracket", "A290-7216-X271 (2 pcs)")
#   "Bolt with washer M12X35 (4 pcs)"  -> ("Bolt with washer", "M12X35 (4 pcs)")
_LABEL_NV_PATTERNS = [
    # "J1-axis 0°"  /  "J6-axis -0°"  — strict: name has no digits before the value
    re.compile(r"^\s*([A-Z][a-zA-Z][\w\-]{0,30})\s+(-?\d+(?:\.\d+)?\s*(?:°|deg|kg|mm|cm|m|N|Nm|Pa|V|A|W|Hz|s|rpm))\s*$",
               re.I),
    # "Forklift capacity: 300kg"  — strict: colon-separated
    re.compile(r"^\s*([A-Z][\w\- ]{2,40}):\s*(.{1,80})\s*$"),
]


def _extract_name_value(label_text: str) -> tuple[str, str] | None:
    """Try to parse a label into (name, value). Returns None if no good match."""
    if not label_text or len(label_text) > 200:
        return None
    text = label_text.strip()
    for rx in _LABEL_NV_PATTERNS:
        m = rx.match(text)
        if m:
            name = m.group(1).strip()
            value = m.group(2).strip()
            # Sanity: name shouldn't be a pure number, value shouldn't be empty
            if name and value and not name.replace("-", "").replace(".", "").isdigit():
                return (name, value)
    return None


_VALUE_LIKE_RX = re.compile(
    r"^(?:[A-Z][A-Z0-9\-:]*\d+|"            # part number: A290-7216-X271
    r"M\d+X\d+|"                              # bolt spec: M12X35
    r"\d+(?:\.\d+)?\s*(?:°|deg|kg|mm|cm|m|N|Nm|Pa|V|A|W|Hz|s|rpm|pcs)|"
    r"[+-]?\d+(?:\.\d+)?°?)"                # numeric with unit or angle
    r".*$"
)
_NAME_LIKE_RX = re.compile(
    r"^[A-Z][a-zA-Z][\w\- ]{2,40}$"          # starts with capital, letters mostly
)


def _is_value_like(text: str) -> bool:
    """True if text looks like a value (contains a number/code, not a sentence)."""
    if not text or len(text) > 100:
        return False
    return bool(_VALUE_LIKE_RX.match(text.strip()))


def _is_name_like(text: str) -> bool:
    """True if text looks like a label name (capitalized words, no number)."""
    if not text or len(text) > 60:
        return False
    s = text.strip()
    if any(c.isdigit() for c in s):
        return False
    return bool(_NAME_LIKE_RX.match(s))


def _promote_labels_to_kvs(labels: list, existing_kvs: list[dict]) -> list[dict]:
    """Promote name/value patterns from labels into key_values.

    Two strategies:
      A) Single-label pattern: "J1-axis 0°"  → ("J1-axis", "0°")
      B) Adjacent labels: ["Bracket", "A290-7216-X271 (2 pcs)"]
                        → ("Bracket", "A290-7216-X271 (2 pcs)")
    """
    existing_keys = {kv.get("name", "").strip().lower() for kv in existing_kvs}
    promoted = list(existing_kvs)

    # Normalize label texts
    label_texts = [
        (lbl.get("text", "") if isinstance(lbl, dict) else getattr(lbl, "text", "")).strip()
        for lbl in labels
    ]

    # Pass 1: single-label patterns
    consumed = set()
    for i, text in enumerate(label_texts):
        nv = _extract_name_value(text)
        if nv is None:
            continue
        name, value = nv
        if name.lower() in existing_keys:
            continue
        promoted.append({"name": name, "value": value})
        existing_keys.add(name.lower())
        consumed.add(i)

    # Pass 2: adjacent-label pairing (skip already-consumed)
    i = 0
    while i < len(label_texts) - 1:
        if i in consumed:
            i += 1
            continue
        text_a = label_texts[i]
        text_b = label_texts[i + 1]
        if (text_a and text_b
            and _is_name_like(text_a)
            and _is_value_like(text_b)
            and text_a.lower() not in existing_keys):
            promoted.append({"name": text_a, "value": text_b})
            existing_keys.add(text_a.lower())
            consumed.add(i)
            consumed.add(i + 1)
            i += 2
            continue
        i += 1

    return promoted


def _polish_image(img: ImageArtifact) -> ImageArtifact:
    fc = img.figure_content
    if fc is None:
        return img

    # FIX 4: clean labels[] text
    cleaned_labels: list[dict] = []
    for lbl in fc.labels:
        if isinstance(lbl, dict):
            text = _clean(lbl.get("text", ""))
            bbox = lbl.get("bbox_in_figure", [0, 0, 0, 0])
        else:
            text = _clean(getattr(lbl, "text", ""))
            bbox = getattr(lbl, "bbox_in_figure", [0, 0, 0, 0])
        if text:
            cleaned_labels.append({"text": text, "bbox_in_figure": list(bbox)})

    # FIX 2: clean key_values
    cleaned_kvs: list[dict] = []
    for kv in fc.key_values:
        name  = kv.get("name", "") if isinstance(kv, dict) else ""
        value = kv.get("value", "") if isinstance(kv, dict) else ""
        cleaned_kvs.append({"name": _clean(name), "value": _clean(value)})

    # FIX 5: promote name/value patterns from labels to key_values
    cleaned_kvs = _promote_labels_to_kvs(cleaned_labels, cleaned_kvs)

    # FIX 3: drop inner_tables that 1:1 duplicate key_values
    kv_set = {(kv["name"].strip().lower(), kv["value"].strip().lower())
              for kv in cleaned_kvs}
    kept_tables: list[dict] = []
    for t in fc.inner_tables:
        rows = t.get("rows") or [] if isinstance(t, dict) else []
        if rows and all(isinstance(r, list) and len(r) == 2 for r in rows):
            row_set = {(str(r[0]).strip().lower(),
                        str(r[1]).strip().lower()) for r in rows}
            if row_set.issubset(kv_set):
                continue
        kept_tables.append(t)

    img.figure_content = FigureContentInline(
        figure_type=fc.figure_type,
        title_or_caption=fc.title_or_caption,
        summary=fc.summary,
        labels=cleaned_labels,
        inner_tables=kept_tables,
        key_values=cleaned_kvs,
    )

    # FIX 1: upgrade image_type from figure_type
    better = _FIGURE_TYPE_TO_IMAGE_TYPE.get(fc.figure_type)
    if better is not None and better != ImageType.UNKNOWN:
        img.image_type = better

    return img


def polish_page(artifact: PageArtifact) -> PageArtifact:
    artifact.images = [_polish_image(img) for img in artifact.images]
    return artifact
