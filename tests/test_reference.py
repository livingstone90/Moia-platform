"""Reference data from the Kilifi County lists: species names, landing sites and the words that clash with everyday Swahili."""
from ledger import reference
from ledger.ai.document_parser import parse_catch_sheet
from ledger.ai.rules import rule_extract


def test_county_species_and_bmus_loaded():
    assert len(reference.species()) == 43 and len(reference.bmus()) == 16
    assert set(reference.pilot_bmus()) == {"takaungu", "kuruwitu", "kilifi_central"}
    assert reference.bmus()["kilifi_central"]["members"]["total"] == 506


def test_kamba_is_prawns_and_kamba_mawe_is_lobster():
    assert reference.normalise_species("kamba") == "kamba"
    assert reference.species()["kamba"]["english"] == "Prawn"
    assert reference.normalise_species("lobster") == "kamba mawe"
    assert [r.species_local for r in rule_extract("Kamba mawe kilo 3 bei 1200, Kamba kilo 5 bei 700")] == ["kamba mawe", "kamba"]


def test_local_spellings_map_to_one_species():
    assert {reference.normalise_species(n) for n in ("una", "mbono", "Little mackerel")} == {"una"}
    assert reference.normalise_species("mizia") == "mzio"


def test_everyday_words_need_a_quantity():
    # 'una' is also 'you have'; it only counts as mackerel when a quantity follows
    assert [r.species_local for r in rule_extract("Una habari? Tafi kilo 4 bei 300")] == ["tafi"]
    assert [r.species_local for r in rule_extract("Una kilo 40 bei 250")] == ["una"]


def test_landing_sites_belong_to_their_bmu():
    assert reference.bmu_for_site("Vipingo")["id"] == "kuruwitu"
    assert reference.bmu_for_site("vitanga viwili", prefer="kilifi_central")["id"] == "kilifi_central"
    assert reference.canonical_site("old ferry") == "Old Ferry"


def test_multi_word_site_and_number_word_site():
    assert rule_extract("Old Ferry, boti Neema, wavuvi 3. Tafi kilo 6 bei 300")[0].landing_site == "Old Ferry"
    # 'sita' is a Watamu landing site and the number six: free text never reads it as a site
    assert rule_extract("Wavuvi sita, tafi kilo 6 bei 300")[0].landing_site is None


def test_catch_sheet_with_multi_word_names():
    recs = parse_catch_sheet("05/11/26  Old Ferry  Baraka  3  beach seine  Kamba mawe 2  1400")
    assert [(r.landing_site, r.vessel, r.gear, r.species_local, r.weight_kg, r.price_kes_per_kg) for r in recs] == \
        [("Old Ferry", "Baraka", "beach seine", "kamba mawe", 2.0, 1400.0)]


def test_cas_gear_codes():
    assert reference.normalise_gear("GN") == "gillnet" and reference.normalise_gear("nyavu") == "gillnet"
    assert [v["code"] for v in reference.vessels()["vessel_types"]][:5] == ["NG", "MT", "MS", "HR", "DA"]
