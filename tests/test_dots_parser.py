"""Unit tests for dots.mocr layout JSON parsing."""
import json
from gfta.ocr.dots_parser import parse_layout


SAMPLE = json.dumps([
    {"bbox": [951, 1215, 2263, 1519],
     "category": "Title",
     "text": "MECHANICAL UNIT\nOPERATOR'S MANUAL"},
    {"bbox": [176, 411, 2263, 996],
     "category": "Text",
     "text": "AXIOM Robot Arc-Series 120\nAXIOM Robot AR-500/20"},
    {"bbox": [912, 3241, 1568, 3292],
     "category": "Page-footer",
     "text": "© AXIOM CORPORATION, 2021"},
    {"bbox": [100, 200, 300, 400],
     "category": "Picture",
     "text": ""},
])


def test_parses_basic_layout():
    boxes, md = parse_layout(SAMPLE)

    # All 4 elements parsed
    assert len(boxes) == 4

    # Kinds are correctly mapped (regardless of order)
    kinds = sorted(b.kind for b in boxes)
    assert kinds == ["image", "text", "text", "text"]

    # Top-to-bottom sort: Picture y0=200 < Text y0=411 < Title y0=1215 < Footer y0=3241
    ys = [b.bbox[1] for b in boxes]
    assert ys == sorted(ys), f"boxes not sorted top-to-bottom: {ys}"

    # Markdown contains key content from each non-image element
    assert "MECHANICAL UNIT" in md
    assert "OPERATOR'S MANUAL" in md
    assert "AXIOM Robot AR-500/20" in md
    assert "© AXIOM CORPORATION, 2021" in md
    # Picture text is omitted per prompt rules
    # (no assertion possible — there was no text)

    # Title rendered as H1, Footer as italic
    assert "# MECHANICAL UNIT" in md
    assert "_© AXIOM CORPORATION, 2021_" in md


def test_handles_fenced_response():
    fenced = "```json\n" + SAMPLE + "\n```"
    boxes, md = parse_layout(fenced)
    assert len(boxes) == 4
    assert "AXIOM Robot AR-500/20" in md


def test_handles_garbage_input():
    boxes, md = parse_layout("not json at all")
    assert boxes == []
    assert md == "not json at all"


def test_handles_empty_input():
    boxes, md = parse_layout("")
    assert boxes == []
    assert md == ""


def test_section_header_renders_as_h2():
    sample = json.dumps([
        {"bbox": [0, 0, 100, 50], "category": "Section-header", "text": "Safety"}
    ])
    _, md = parse_layout(sample)
    assert md == "## Safety"


def test_list_item_dedupes_bullets():
    sample = json.dumps([
        {"bbox": [0, 0, 100, 50], "category": "List-item", "text": "• Already bulleted"}
    ])
    _, md = parse_layout(sample)
    assert md == "- Already bulleted"


def test_formula_wraps_in_dollars():
    sample = json.dumps([
        {"bbox": [0, 0, 100, 50], "category": "Formula", "text": "E = mc^2"}
    ])
    _, md = parse_layout(sample)
    assert "$$" in md and "E = mc^2" in md
