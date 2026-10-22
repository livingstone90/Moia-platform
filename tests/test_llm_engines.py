from ledger.ai.llm_client import OpenAICompatibleClient, parse_json
from ledger.ai.registry import ModelRegistry
from ledger.config import Settings
from ledger.pipeline import Pipeline

from .conftest import fake_llm_transport

LLM_SETTINGS = Settings(extractor="llm", ocr_engine="vision_llm", species_engine="vision_llm")


def registry(transport):
    return ModelRegistry(LLM_SETTINGS, client=OpenAICompatibleClient("http://llm/v1", transport=transport))


def test_parse_json_handles_think_and_fences():
    assert parse_json('<think>hmm</think>```json\n{"a": 1}\n```') == {"a": 1}


def test_llm_extraction_used_when_server_answers():
    reply = {"records": [{"landing_site": "Vipingo", "vessel": "Baraka", "crew": 3, "species_local": "tafi",
                          "weight_kg": 4.5, "price_kes_per_kg": 300, "uncertain": []}]}
    res = Pipeline(registry(fake_llm_transport(reply))).process_text("any text")
    assert res.engine == "extract:llm" and res.drafts[0].draft.species_local == "tafi"


def test_falls_back_to_rules_when_llm_fails():
    res = Pipeline(registry(fake_llm_transport(fail=True))).process_text("Vipingo, boat Tumaini, 3 crew, handline. Kolekole 8kg @ 350/kg")
    assert res.engine == "extract:rules(fallback)" and res.drafts[0].draft.species_local == "kolekole"


def test_vision_ocr_and_species():
    reply = {"records": [{"row": 1, "date": "14/03/24", "landing_site": "Takaungu", "species_local": "pweza", "weight_kg": 7,
                          "price_kes_per_kg": 400, "crew": 4, "uncertain": []}]}
    p = Pipeline(registry(fake_llm_transport(reply)))
    assert p.process_document(b"img", "image/png").drafts[0].draft.row == 1
    p2 = Pipeline(registry(fake_llm_transport({"species_local": "Parrotfish", "confidence": 0.9, "note": ""})))
    d = p2.process_photo(b"img", "image/jpeg", "Takaungu").drafts[0].draft
    assert d.species_local == "pono" and "species_local" not in d.uncertain


def test_models_endpoint_reports_open_source_engines():
    info = registry(fake_llm_transport({})).info()
    assert {i.stage for i in info} >= {"speech_to_text", "extraction", "ocr", "species_from_photo"}
    assert all(i.open_source for i in info)
