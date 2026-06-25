"""Tests for watermark detection."""
from gfta.ocr.watermarks import is_watermark


def test_company_watermark():
    assert is_watermark("ACME TRAINING SYSTEMS INC").is_watermark
    assert is_watermark("CME TRAINING SYSTEMS INC").is_watermark


def test_stamp_watermark():
    assert is_watermark("ZEPHYRMARKM").is_watermark
    assert is_watermark("ZEPHYRMARK").is_watermark


def test_clean_text_not_watermark():
    assert not is_watermark("AXIOM Robot AR-500 Operator's Manual").is_watermark
    assert not is_watermark("J1-axis 0°").is_watermark


def test_empty_not_watermark():
    assert not is_watermark("").is_watermark
    assert not is_watermark("   ").is_watermark
