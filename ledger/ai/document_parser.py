"""Turn OCR text from a printed catch sheet into draft records (used with Tesseract).

Each data line starts with a date, then site, boat, crew, gear, species with weight,
and the price per kg, e.g.:

    14/10/26  Takaungu  Upendo  4  gillnet  Pweza 7.0  400
    14/10/26  Takaungu  Subira  3  basket trap  Tafi 12 / Pono 6  320 / 250

Handwriting is not handled here: use the vision LLM OCR engine for handwritten pages.
"""
from __future__ import annotations

import re

from .. import reference
from ..schemas import DraftRecord
from .rules import merge_phrases

DATE = re.compile(r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})")
NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def parse_catch_sheet(text: str) -> list[DraftRecord]:
    alias = reference.species_terms()
    sites = reference.site_terms()
    site_re = re.compile(r"\b(" + "|".join(re.escape(s) for s in sorted(sites, key=len, reverse=True)) + r")\b")
    gear_phrases = sorted((t for t, k in reference.gear_terms().items() if k != "other"), key=len, reverse=True)
    out: list[DraftRecord] = []
    row_no = 0
    for raw in text.splitlines():
        m = DATE.search(raw)
        if not m:
            continue
        row_no += 1
        date = m.group(1).replace(".", "/").replace("-", "/")
        line = raw[m.end():]
        low = line.lower()
        uncertain: list[str] = []
        m_site = site_re.search(low)
        site = sites[m_site.group(1)] if m_site else None
        g_hit = next((g for g in gear_phrases if re.search(rf"\b{re.escape(g)}\b", low)), None)
        gear = reference.normalise_gear(g_hit)
        # boat = first capitalised word after the site that is not a species
        words = re.findall(r"[A-Za-z]+", line)
        vessel = None
        last = re.findall(r"[A-Za-z]+", site)[-1] if site else None    # 'Old Ferry' -> 'Ferry'
        if last and last in words:
            for w in words[words.index(last) + 1:]:
                if w.lower() not in alias and w[0].isupper():
                    vessel = w
                    break
        # crew = first standalone small integer before the gear/species part
        crew = None
        head = low.split(g_hit)[0] if g_hit else low
        ints = [int(x) for x in re.findall(r"(?<![\d.])\d{1,2}(?![\d.])", head)]
        if ints:
            crew = ints[-1]
        # species with their weights, then prices
        tokens = merge_phrases(re.findall(r"[a-z]+|\d+(?:[.,]\d+)?", low), alias)
        pairs: list[tuple[str, float | None]] = []
        last_idx = -1
        for i, t in enumerate(tokens):
            if t in alias:
                w = _num(tokens[i + 1]) if i + 1 < len(tokens) and NUM.fullmatch(tokens[i + 1]) else None
                pairs.append((alias[t], w))
                last_idx = i + 1
        prices = [_num(t) for t in tokens[last_idx + 1:] if NUM.fullmatch(t)] if last_idx >= 0 else []
        if not pairs:
            out.append(DraftRecord(date=date, row=row_no, landing_site=site, vessel=vessel, crew=crew, gear=gear,
                                   uncertain=["species_local"], note="Species not read; check the page"))
            continue
        for j, (sp, w) in enumerate(pairs):
            price = prices[j] if j < len(prices) else None
            u = list(uncertain) + (["weight_kg"] if w is None else []) + (["price_kes_per_kg"] if price is None else [])
            out.append(DraftRecord(date=date, row=row_no, landing_site=site, vessel=vessel, crew=crew, gear=gear,
                                   species_local=sp, weight_kg=w, price_kes_per_kg=price, uncertain=u,
                                   note="Read by OCR + sheet parser"))
    return out
