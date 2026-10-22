import pytest

from ledger.ai.swahili_numbers import parse_at


@pytest.mark.parametrize("words,value", [
    ("nne na nusu", 4.5), ("kumi na mbili", 12), ("mia tatu", 300), ("mia tatu sitini", 360),
    ("mia mbili hamsini", 250), ("elfu moja mia nane", 1800), ("saba", 7), ("watatu", 3), ("12.5", 12.5),
])
def test_parse(words, value):
    got = parse_at(words.split(), 0)
    assert got is not None and got[0] == value


def test_not_a_number():
    assert parse_at(["mashua"], 0) is None
