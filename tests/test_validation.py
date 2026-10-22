from ledger.schemas import DraftRecord
from ledger.validation import validate


def ok_draft(**kw):
    base = dict(landing_site="Vipingo", vessel="Baraka", crew=3, gear="handline",
                species_local="tafi", weight_kg=4.5, price_kes_per_kg=300)
    base.update(kw)
    return DraftRecord(**base)


def test_clean_draft_passes():
    assert validate(ok_draft()).flags == {}


def test_price_outside_range_is_flagged():
    assert "price_kes_per_kg" in validate(ok_draft(species_local="pono", price_kes_per_kg=900)).flags


def test_missing_crew_and_unknown_site():
    flags = validate(ok_draft(crew=None, landing_site="Mombasa")).flags
    assert flags["crew"] == "Missing" and "landing_site" in flags


def test_english_species_name_is_normalised():
    c = validate(ok_draft(species_local="Rabbitfish"))
    assert c.draft.species_local == "tafi" and "species_local" not in c.flags


def test_ai_uncertainty_is_surfaced():
    assert "weight_kg" in validate(ok_draft(uncertain=["weight_kg"])).flags
