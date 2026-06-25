"""Tests for the robust JSON parser."""
from gfta.ocr.json_safe import parse_first_json, parse_all_json_objects


def test_parses_clean_object():
    assert parse_first_json('{"a": 1}') == {"a": 1}


def test_parses_clean_array():
    assert parse_first_json('[1,2,3]', expect="array") == [1, 2, 3]


def test_parses_fenced_object():
    assert parse_first_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_handles_trailing_garbage():
    """The bug that caused 'Extra data: line 1 column 55'."""
    raw = '{"a": 1, "b": 2}{"a": 3, "b": 4}'
    assert parse_first_json(raw) == {"a": 1, "b": 2}


def test_handles_leading_garbage():
    raw = 'Here is the result:\n{"a": 1}'
    assert parse_first_json(raw) == {"a": 1}


def test_returns_none_on_garbage():
    assert parse_first_json("definitely not json") is None


def test_parse_all_objects():
    raw = '{"a":1}{"a":2}{"a":3}'
    assert parse_all_json_objects(raw) == [{"a": 1}, {"a": 2}, {"a": 3}]
