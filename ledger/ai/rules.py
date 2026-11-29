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

WEIGHT_WORDS = {"kg", "kilo", "kilos", "kgs"}
PRICE_WORDS = {"bei", "price", "@", "shilingi", "kes", "ksh"}
CREW_WORDS = {"crew", "wavuvi", "watu", "fishers", "fishermen"}


def tokenize(text: str) -> list[str]:
    t = text.lower()
    t = re.sub(r"(\d+(?:\.\d+)?)\s*kg\b", r"\1 kg", t)
    t = re.sub(r"(\d+(?:\.\d+)?)/kg", r"\1 /kg", t)
    return re.findall(r"\d+(?:\.\d+)?|@|[a-z']+", t)


def merge_phrases(tokens: list[str], phrases) -> list[str]:
    """Join tokens that spell a multi-word name ('kamba mawe', 'old ferry') into one token, longest match first."""
    multi = {p for p in phrases if " " in p}
    longest = max((p.count(" ") + 1 for p in multi), default=1)
    out, i = [], 0
    while i < len(tokens):
        for n in range(min(longest, len(tokens) - i), 1, -1):
            cand = " ".join(tokens[i:i + n])
            if cand in multi:
                out.append(cand)
                i += n
                break
        else:
            out.append(tokens[i])
            i += 1
    return out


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
    alias = reference.species_terms()
    gear_words = {t: k for t, k in reference.gear_terms().items() if k != "other"}
    sites = reference.site_terms(skip_common_words=True)
    toks = merge_phrases(tokenize(text), [*alias, *gear_words, *sites])
    nums = _numbers(toks)
    ambiguous = reference.ambiguous_words()

    site = next((sites[t] for t in toks if t in sites), None)
    m = re.search(r"(?i:boat|boti|mashua)\s+([A-Z][a-z]+)", text)
    vessel = m.group(1) if m else None
    if not vessel:   # "Takaungu leo: Furaha, ..." -> a capitalised word right after a colon
        m = re.search(r":\s*([A-Z][a-z]+)", text)
        vessel = m.group(1) if m else None
    gear = next((gear_words[t] for t in toks if t in gear_words), None)

    crew = None
    for s, e, v in nums:
        before, after = toks[max(0, s - 1)], toks[e] if e < len(toks) else ""
        if before in CREW_WORDS or after in CREW_WORDS:
            crew = int(v)
            break
    if crew is None:
        crew = next((PEOPLE[t] for t in toks if t in PEOPLE and t.startswith("w")), None)

    # Species mentions split the report into segments; each segment holds that species' weight and price.
    starts = {s for s, _, _ in nums}

    def quantity_follows(i: int) -> bool:
        return any(j in starts or (j < len(toks) and toks[j] in WEIGHT_WORDS) for j in (i + 1, i + 2))

    mentions = [(i, alias[t]) for i, t in enumerate(toks) if t in alias and (t not in ambiguous or quantity_follows(i))]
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
