"""Parse Swahili number words, e.g. "kilo nne na nusu" -> 4.5, "mia tatu sitini" -> 360.

Used by the rule-based fallback. The LLM handles this itself, but the fallback
must still work when no AI is available (offline, or no API key).
"""
from __future__ import annotations

UNITS = {"moja": 1, "mbili": 2, "tatu": 3, "nne": 4, "tano": 5, "sita": 6, "saba": 7, "nane": 8, "tisa": 9}
TENS = {"kumi": 10, "ishirini": 20, "thelathini": 30, "arobaini": 40, "hamsini": 50,
        "sitini": 60, "sabini": 70, "themanini": 80, "tisini": 90}
# Number words that agree with people (wavuvi watatu = three fishers).
PEOPLE = {"mmoja": 1, "wawili": 2, "watatu": 3, "wanne": 4, "watano": 5, "sita": 6, "saba": 7, "wanane": 8}


def is_number_word(tok: str) -> bool:
    return tok in UNITS or tok in TENS or tok in ("mia", "elfu", "nusu") or tok in PEOPLE


def parse_at(tokens: list[str], i: int) -> tuple[float, int] | None:
    """Parse a number starting at tokens[i]. Returns (value, index after) or None."""
    if i >= len(tokens):
        return None
    tok = tokens[i]
    try:
        return float(tok), i + 1
    except ValueError:
        pass
    if tok in PEOPLE and tok not in UNITS:
        return float(PEOPLE[tok]), i + 1
    total, j, seen = 0.0, i, False
    while j < len(tokens):
        t = tokens[j]
        if t in ("elfu", "mia"):
            mult = 1000 if t == "elfu" else 100
            unit = UNITS.get(tokens[j + 1], None) if j + 1 < len(tokens) else None
            total += mult * (unit or 1)
            j += 2 if unit else 1
            seen = True
        elif t in TENS:
            total += TENS[t]; j += 1; seen = True
        elif t in UNITS:
            total += UNITS[t]; j += 1; seen = True
        elif t == "nusu":
            total += 0.5; j += 1; seen = True
        elif t == "na" and seen and j + 1 < len(tokens) and (is_number_word(tokens[j + 1])):
            j += 1   # "kumi na mbili", "nne na nusu"
        else:
            break
    return (total, j) if seen else None
