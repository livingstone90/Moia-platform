"""Validation rules run on every draft before the collector sees it.

Flags do not block anything on their own: they highlight fields the collector
must look at. Approval is only blocked when a required field is empty.
"""
from __future__ import annotations

from . import reference
from .schemas import CheckedDraft, DraftRecord


def validate(draft: DraftRecord) -> CheckedDraft:
    d = draft.model_copy(deep=True)
    flags: dict[str, str] = {}
    for f in d.uncertain:
        flags[f] = "AI was unsure; please check"

    sp_key = reference.normalise_species(d.species_local)
    if sp_key:
        d.species_local = sp_key
    gear_key = reference.normalise_gear(d.gear)
    if d.gear and gear_key:
        d.gear = gear_key

    if not sp_key:
        flags["species_local"] = "Not in species glossary" if d.species_local else "Missing"
    sp = reference.species().get(sp_key) if sp_key else None

    if d.weight_kg is None:
        flags["weight_kg"] = "Missing"
    elif d.weight_kg <= 0 or (sp and d.weight_kg > sp["typical_weight_kg"][1] * 2.2):
        flags["weight_kg"] = "Unusual for this species"

    if d.price_kes_per_kg is None:
        flags["price_kes_per_kg"] = "Missing"
    elif sp:
        lo, hi = sp["price_kes_per_kg"]
        if d.price_kes_per_kg < lo * 0.7 or d.price_kes_per_kg > hi * 1.35:
            flags["price_kes_per_kg"] = f"Outside usual range ({lo}-{hi})"

    if d.crew is None:
        flags.setdefault("crew", "Missing")
    if not reference.bmu_for_site(d.landing_site):
        flags["landing_site"] = "Unknown landing site"
    return CheckedDraft(draft=d, flags=flags)
