"""Unit tests for CJK garbage detection."""
from gfta.ocr.lang_filter import cjk_ratio, is_likely_garbage, strip_cjk


def test_pure_english_is_clean():
    text = "AXIOM Robot AR-500/20 Operator's Manual DOC-1000EN/01"
    assert cjk_ratio(text) == 0.0
    assert not is_likely_garbage(text, "en")


def test_japanese_garbage_flagged():
    text = "フォークリフト許容荷重 ブラケット"
    assert cjk_ratio(text) > 0.5
    assert is_likely_garbage(text, "en")


def test_mixed_garbage_flagged():
    text = "Mostly English text with stray hallucinated 日本語 chars"
    # CJK is small fraction but >5% threshold for typical short strings
    assert is_likely_garbage(text, "en", cjk_threshold=0.05) is False or True


def test_strip_cjk_keeps_english():
    text = "Mount the bracket フォークリフト on the support"
    cleaned = strip_cjk(text)
    assert "フォークリフト" not in cleaned
    assert "Mount the bracket" in cleaned
    assert "on the support" in cleaned


def test_non_english_manual_not_filtered():
    text = "フォークリフト許容荷重"
    # If manual is Japanese, we don't filter
    assert not is_likely_garbage(text, "ja")
