import pytest
from fastapi.testclient import TestClient

from ledger.ai.llm_client import OpenAICompatibleClient
from ledger.ai.registry import ModelRegistry
from ledger.api.main import create_app
from ledger.basket import clean_composition, correction_factors, net_weight, split_basket
from ledger.config import Settings
from ledger.pipeline import Pipeline

from .conftest import fake_llm_transport

TOP_LAYER = [{"species_local": "una", "visible_count": 40, "share": 0.8, "confidence": 0.8},
             {"species_local": "Trevally", "visible_count": 6, "share": 0.15, "confidence": 0.6},
             {"species_local": "mzio", "visible_count": 1, "share": 0.05, "confidence": 0.5}]


def test_net_weight_checks():
    assert net_weight(32.5, 2.5) == 30.0
    with pytest.raises(ValueError):
        net_weight(2.0, 2.5)
    with pytest.raises(ValueError):
        net_weight(0)


def test_clean_composition_names_and_counts():
    rows = clean_composition([{"species_local": "Little mackerel", "visible_count": 30},
                              {"species_local": "una", "visible_count": 10}, {"species_local": "???", "visible_count": 10}])
    assert rows[0]["species_local"] == "una" and rows[0]["share"] == pytest.approx(0.8)
    assert rows[1]["species_local"] is None          # unknown name kept for the collector to name


def test_split_main_species_and_minor_folded():
    b = split_basket(TOP_LAYER, gross_kg=32.0, tare_kg=2.0)
    assert b.net_kg == 30.0 and b.label == "main: una" and b.main_species == "una"
    kg = {line.species_local: line.weight_kg for line in b.lines}
    assert kg == {"una": 24.0, "kolekole": 4.5, "other pelagics": 1.5}     # mzio (5%) folded into other pelagics
    assert sum(kg.values()) == pytest.approx(30.0)


def test_split_mixed_and_unidentified():
    mixed = split_basket([{"species_local": "una", "share": 0.5}, {"species_local": "kolekole", "share": 0.5}], 20)
    assert mixed.label == "mixed" and mixed.main_species is None
    empty = split_basket([], 20, 1)
    assert empty.label == "unidentified" and empty.lines[0].weight_kg == 19.0


def test_corrections_change_the_split():
    # Photos keep showing kolekole on top (30%) but sorting finds only 15% by weight
    calib = [{"estimated": {"una": 0.7, "kolekole": 0.3}, "sorted_kg": {"una": 17.0, "kolekole": 3.0}}] * 5
    f = correction_factors(calib)
    assert f["kolekole"]["ready"] and f["kolekole"]["factor"] == pytest.approx(0.5)
    assert correction_factors(calib[:2])["kolekole"]["factor"] == 1.0           # too few baskets yet
    b = split_basket([{"species_local": "una", "share": 0.7}, {"species_local": "kolekole", "share": 0.3}], 20,
                     corrections={k: v["factor"] for k, v in f.items()})
    assert b.corrected and {line.species_local: line.weight_kg for line in b.lines} == {"una": 17.0, "kolekole": 3.0}


def test_pipeline_basket_with_vision_model():
    reg = ModelRegistry(Settings(species_engine="vision_llm"),
                        client=OpenAICompatibleClient("http://llm/v1", transport=fake_llm_transport({"species": TOP_LAYER, "single_species": False})))
    res = Pipeline(reg).process_basket(b"img", "image/jpeg", "Old Ferry", 32, 2)
    drafts = [c.draft for c in res.drafts]
    assert [d.species_local for d in drafts] == ["una", "kolekole", "other pelagics"]
    assert "species_local" not in drafts[0].uncertain and "weight_kg" in drafts[1].uncertain
    assert res.basket["estimated"] == {"una": 0.8, "kolekole": 0.15, "mzio": 0.05}


def test_pipeline_basket_when_model_down():
    reg = ModelRegistry(Settings(species_engine="vision_llm"),
                        client=OpenAICompatibleClient("http://llm/v1", transport=fake_llm_transport(fail=True)))
    res = Pipeline(reg).process_basket(b"img", "image/jpeg", "Old Ferry", 25, 1)
    assert len(res.drafts) == 1 and res.drafts[0].draft.weight_kg == 24.0 and res.drafts[0].flags["species_local"]


def _post_basket(c, gross=32, tare=2):
    return c.post("/reports/basket", data={"collector": "Amina Said", "bmu": "kilifi_central", "gross_kg": gross, "tare_kg": tare},
                  files={"image": ("basket.jpg", b"\xff\xd8fakejpeg", "image/jpeg")})


def test_basket_api_and_calibration(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 't.db'}", media_dir=str(tmp_path / "media"), seed_synthetic=False,
                        species_engine="vision_llm")
    reg = ModelRegistry(settings, client=OpenAICompatibleClient("http://llm/v1", transport=fake_llm_transport({"species": TOP_LAYER})))
    with TestClient(create_app(settings, models=reg)) as c:
        r = _post_basket(c).json()
        assert r["kind"] == "basket" and r["basket"]["label"] == "main: una" and len(r["drafts"]) == 3
        assert r["drafts"][0]["draft"]["landing_site"] == "Old Ferry"
        bid = r["basket"]["basket_id"]
        assert _post_basket(c, gross=2, tare=2).status_code == 422

        cal = c.post(f"/baskets/{bid}/calibration", json={"sorted_kg": {"una": 26, "Trevally": 3, "mzio": 1}, "by": "Amina Said"})
        assert cal.status_code == 200 and cal.json()["sorted_kg"]["kolekole"] == 3
        assert c.post(f"/baskets/{bid}/calibration", json={"sorted_kg": {"una": 1}, "by": "x"}).status_code == 422
        assert c.post(f"/baskets/{bid}/calibration", json={"sorted_kg": {"dragon": 1}, "by": "x"}).status_code == 422
        corr = c.get("/baskets/corrections", params={"bmu": "kilifi_central"}).json()
        assert corr["species"]["una"]["baskets"] == 1 and not corr["species"]["una"]["ready"]
        assert c.get("/baskets").json()[0]["calibrated"]

        # approve one line: the collector adds the price
        did = r["drafts"][0]["draft_id"]
        a = c.post(f"/drafts/{did}/approve", json={"approved_by": "Amina Said", "fields": {"price_kes_per_kg": 250, "crew": 3}})
        assert a.status_code == 200
        assert c.get(f"/records/{a.json()['record_id']}").json()["source"] == "basket"


def test_basket_without_model(client):
    r = _post_basket(client).json()
    assert r["basket"]["label"] == "unidentified" and r["drafts"][0]["draft"]["weight_kg"] == 30.0
