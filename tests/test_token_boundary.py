"""Tests for token boundary fixing."""
from gfta.ocr.token_boundary import fix_quantity_merge


def test_fixes_part_number_with_4pcs():
    text = "M12X354 (4 pcs)"
    out, corr = fix_quantity_merge(text)
    assert "M12X35" in out
    assert len(corr) == 1
    assert "M12X354" in corr[0]
    assert "M12X35" in corr[0]


def test_fixes_part_number_with_2pcs():
    text = "Part A290-7216-X2712 (2 pcs)"
    out, corr = fix_quantity_merge(text)
    assert "A290-7216-X271" in out
    assert "A290-7216-X2712" not in out
    assert len(corr) == 1


def test_does_not_fix_when_no_match():
    text = "M12X35  (4 pcs)"  # already correct
    out, corr = fix_quantity_merge(text)
    # Last digit of M12X35 is 5, not 4, so no correction
    assert out == text
    assert corr == []


def test_does_not_fix_when_no_qty():
    text = "A290-7216-X2712 in stock"
    out, corr = fix_quantity_merge(text)
    assert out == text
    assert corr == []


def test_handles_multiple_parts_in_one_string():
    text = "Bolt M12X354 (4 pcs) and bracket A290-7216-X2712 (2 pcs)"
    out, corr = fix_quantity_merge(text)
    assert "M12X35" in out
    assert "A290-7216-X271" in out
    assert len(corr) == 2
