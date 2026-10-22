"""Rule-based extraction: the default extractor, and the fallback when the LLM is unavailable.

It is deliberately simple and conservative: it handles the common report
pattern (site, boat, crew, gear, then species with weight and price) and
marks anything it could not find as missing, so the collector fills it in.
"""
from __future__ import annotations

import re

from .. import reference
from ..schemas import DraftRecord
from .swahili_numbers import PEOPLE, parse_at

GEAR_WORDS = {"mshipi": "handline", "nyavu": "gillnet", "jarife": "gillnet", "bunduki": "speargun",
              "dema": "basket trap", "malema": "basket trap", "handline": "handline", "gillnet": "gillnet",
              "speargun": "speargun"}
WEIGHT_WORDS = {"kg", "kilo", "kilos", "kgs"}
PRICE_WORDS = {"bei", "price", "@", "shilingi", "kes", "ksh"}
CREW_WORDS = {"crew", "wavuvi", "watu", "fishers", "fishermen"}


def tokenize(text: str) -> list[str]:
    t = text.lower()
    t = re.sub(r"(\d+(?:\.\d+)?)\s*kg\b", r"\1 kg", t)
    t = re.sub(r"(\d+(?:\.\d+)?)/kg", r"\1 /kg", t)
    return re.findall(r"\d+(?:\.\d+)?|@|[a-z]+", t)


def _numbers(tokens: list[str]) -> list[tuple[int, int, float]]:
    """All numbers in the token list as (start, end, value)."""
    out, i = [], 0
    while i < len(tokens):
        got = parse_at(tokens, i)
        if got:
            out.append((i, got[1], got[0]))
            i = got[1]
        else:
            i += 1
    return out


def rule_extract(text: str) -> list[DraftRecord]:
    toks = tokenize(text)
    nums = _numbers(toks)
    species = reference.species()
    alias = {k: k for k in species} | {a: k for k, s in species.items() for a in s["aliases"] + [s["english"].lower()]}

    site = next((b["landing_site"] for b in reference.bmus().values() if b["landing_site"].lower() in toks), None)
    m = re.search(r"(?i:boat|boti|mashua)\s+([A-Z][a-z]+)", text)
    vessel = m.group(1) if m else None
    if not vessel:   # "Takaungu leo: Furaha, ..." -> a capitalised word right after a colon
        m = re.search(r":\s*([A-Z][a-z]+)", text)
        vessel = m.group(1) if m else None
    gear = next((GEAR_WORDS[t] for t in toks if t in GEAR_WORDS), None)
    if "ring" in toks and "net" in toks:
        gear = "ring net"
    elif "basket" in toks and "trap" in toks:
        gear = "basket trap"

    crew = None
    for s, e, v in nums:
        before, after = toks[max(0, s - 1)], toks[e] if e < len(toks) else ""
        if before in CREW_WORDS or after in CREW_WORDS:
            crew = int(v)
            break
    if crew is None:
        crew = next((PEOPLE[t] for t in toks if t in PEOPLE and t.startswith("w")), None)

    # Species mentions split the report into segments; each segment holds that species' weight and price.
    mentions = [(i, alias[t]) for i, t in enumerate(toks) if t in alias]
    records: list[DraftRecord] = []
    for n, (pos, key) in enumerate(mentions):
        if any(r.species_local == key for r in records):
            continue
        end = mentions[n + 1][0] if n + 1 < len(mentions) else len(toks)
        seg_nums = [x for x in nums if pos <= x[0] < end]
        weight = price = None
        for s, e, v in seg_nums:
            prev, nxt = toks[s - 1] if s else "", toks[e] if e < len(toks) else ""
            if weight is None and (prev in WEIGHT_WORDS or nxt in WEIGHT_WORDS):
                weight = v
            elif price is None and (prev in PRICE_WORDS or nxt == "kwa" or "/kg" in nxt):
                price = v
        if price is None:   # "... kilo 4, bei 900" pattern where 'bei' precedes a number later
            rest = [v for s, e, v in seg_nums if v != weight]
            price = rest[0] if rest else None
        records.append(DraftRecord(landing_site=site, vessel=vessel, crew=crew, gear=gear,
                                   species_local=key, weight_kg=weight, price_kes_per_kg=price,
                                   note="Rule-based fallback extraction"))
    if not records:
        records.append(DraftRecord(landing_site=site, vessel=vessel, crew=crew, gear=gear,
                                   uncertain=["species_local"], note="No species found; collector to complete"))
    return records
