"""Loads the reference data in data/reference: species glossary, gear, vessel codes, BMUs and FishBase species."""
from __future__ import annotations

import json
from functools import lru_cache

from .ai.swahili_numbers import is_number_word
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
def vessels() -> dict:
    """Vessel types, propulsion modes and size classes from the Kenya Fisheries Service CAS form."""
    return json.loads((DATA_DIR / "reference" / "vessels.json").read_text(encoding="utf-8"))


@lru_cache
def bmus() -> dict[str, dict]:
    rows = json.loads((DATA_DIR / "reference" / "bmus.json").read_text(encoding="utf-8"))
    return {r["id"]: r for r in rows}


def pilot_bmus() -> dict[str, dict]:
    """BMUs with collectors in the pilot (the others are reference only)."""
    return {k: b for k, b in bmus().items() if b.get("collectors")}


def landing_sites(bmu: str | None = None) -> list[str]:
    """Landing sites of one BMU, or every distinct landing site in the county list."""
    rows = [bmus()[bmu]] if bmu else bmus().values()
    return list(dict.fromkeys(s for b in rows for s in b["landing_sites"]))


@lru_cache
def fishbase() -> dict:
    """FishBase / SeaLifeBase species recorded in Kenya (built by scripts/fetch_fishbase.py). Empty if not generated."""
    path = DATA_DIR / "reference" / "fishbase_kenya.json"
    if not path.exists():
        return {"source": None, "groups": {}, "species": {}}
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["species"] = {s["id"]: s for s in doc["species"]}
    return doc


def fishbase_profile(key: str) -> dict | None:
    """Reference species (with photo) for a glossary key, plus how many Kenyan species the group covers."""
    fb = fishbase()
    g = fb["groups"].get(key)
    if not g or not g["representative"]:
        return None
    return {**fb["species"][g["representative"]], "group_taxon": g["taxon"], "group_rank": g["rank"], "group_size": len(g["members"])}


def fishbase_group(key: str) -> list[dict]:
    fb = fishbase()
    return [fb["species"][i] for i in fb["groups"].get(key, {}).get("members", [])]


def normalise_species(name: str | None) -> str | None:
    """Map a Swahili key or English name/alias to the Swahili species key."""
    if not name:
        return None
    n = name.strip().lower()
    for key, sp in species().items():
        if n == key or n == sp["english"].lower() or n in sp["aliases"]:
            return key
    return None


def species_terms() -> dict[str, str]:
    """Every word or phrase collectors use for a species (key, English name, aliases), mapped to the species key."""
    sp = species()
    return {k: k for k in sp} | {a: k for k, s in sp.items() for a in s["aliases"] + [s["english"].lower()]}


def ambiguous_words() -> set[str]:
    """Species words that are also everyday Swahili ('una', 'kaa', 'taa'): counted only next to a quantity."""
    return {w for s in species().values() for w in s.get("ambiguous_words", [])}


def gear_terms() -> dict[str, str]:
    return {t.lower(): k for k, g in gear().items() for t in [k, *g["swahili"], *g.get("english", [])]}


def normalise_gear(name: str | None) -> str | None:
    if not name:
        return None
    n = name.strip().lower()
    by_code = {g["code"].lower(): k for k, g in gear().items() if g.get("code")}
    return gear_terms().get(n) or by_code.get(n)


# Landing-site names that are also everyday words in reports ('mida' = times, 'vuma' = blow).
COMMON_WORD_SITES = {"mida", "vuma", "mooring"}


def site_terms(skip_common_words: bool = False) -> dict[str, str]:
    """Lower-case landing-site name -> its spelling in the county list. For free text, optionally leave out names
    that are also Swahili number or common words ('Sita' is a Watamu landing site and the word for six)."""
    return {s.lower(): s for s in landing_sites()
            if not (skip_common_words and (is_number_word(s.lower()) or s.lower() in COMMON_WORD_SITES))}


def canonical_site(site: str | None) -> str | None:
    return site_terms().get(site.strip().lower()) if site else None


def bmu_for_site(site: str | None, prefer: str | None = None) -> dict | None:
    """The BMU a landing site belongs to. A few names are shared by two BMUs (Kivukoni, Vitanga Viwili):
    `prefer` (the collector's BMU) wins when it has that site, otherwise the first BMU in the county list."""
    if not site:
        return None
    s = site.strip().lower()
    hits = [b for b in bmus().values() if s in (x.lower() for x in b["landing_sites"])]
    return next((b for b in hits if b["id"] == prefer), hits[0] if hits else None)


def glossary_text() -> str:
    """One-line glossary used inside prompts."""
    return "; ".join(f"{k} = {v['english']}" + (f" ({v['scientific']})" if v["scientific"] else "") for k, v in species().items())
