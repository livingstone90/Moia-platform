"""Loads the reference data in data/reference: species glossary, gear and BMUs."""
from __future__ import annotations

import json
from functools import lru_cache

from .config import DATA_DIR


@lru_cache
def species() -> dict[str, dict]:
    rows = json.loads((DATA_DIR / "reference" / "species.json").read_text(encoding="utf-8"))
    return {r["key"]: r for r in rows}


@lru_cache
def gear() -> dict[str, dict]:
    rows = json.loads((DATA_DIR / "reference" / "gear.json").read_text(encoding="utf-8"))
    return {r["key"]: r for r in rows}


@lru_cache
def bmus() -> dict[str, dict]:
    rows = json.loads((DATA_DIR / "reference" / "bmus.json").read_text(encoding="utf-8"))
    return {r["id"]: r for r in rows}


def normalise_species(name: str | None) -> str | None:
    """Map a Swahili key or English name/alias to the Swahili species key."""
    if not name:
        return None
    n = name.strip().lower()
    for key, sp in species().items():
        if n == key or n == sp["english"].lower() or n in sp["aliases"]:
            return key
    return None


def normalise_gear(name: str | None) -> str | None:
    if not name:
        return None
    n = name.strip().lower()
    for key, g in gear().items():
        if n == key or n in g["swahili"]:
            return key
    return None


def bmu_for_site(site: str | None) -> dict | None:
    if not site:
        return None
    s = site.strip().lower()
    return next((b for b in bmus().values() if b["landing_site"].lower() == s), None)


def glossary_text() -> str:
    """One-line glossary used inside prompts."""
    return "; ".join(f"{k} = {v['english']} ({v['scientific']})" for k, v in species().items())
