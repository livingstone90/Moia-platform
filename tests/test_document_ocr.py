import json
import shutil

import pytest

from ledger.ai.document_parser import parse_catch_sheet
from ledger.ai.registry import ModelRegistry
from ledger.config import DATA_DIR, Settings
from ledger.evaluation import field_accuracy
from ledger.pipeline import Pipeline

TRUTH = json.loads((DATA_DIR / "samples" / "catch_sheet_printed_truth.json").read_text())["expected_records"]


def test_parser_on_clean_text():
    text = "14/10/26 Takaungu Subira 3 basket trap Tafi 12 / Pono 6 320 / 250"
    recs = [r.model_dump() for r in parse_catch_sheet(text)]
    assert [(r["species_local"], r["weight_kg"], r["price_kes_per_kg"]) for r in recs] == [("tafi", 12, 320), ("pono", 6, 250)]
    assert recs[0]["vessel"] == "Subira" and recs[0]["crew"] == 3 and recs[0]["gear"] == "basket trap"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
def test_tesseract_reads_printed_sheet():
    p = Pipeline(ModelRegistry(Settings(ocr_engine="tesseract")))
    res = p.process_document((DATA_DIR / "samples" / "catch_sheet_printed.png").read_bytes(), "image/png")
    acc = field_accuracy([c.draft.model_dump() for c in res.drafts], TRUTH)
    assert acc["accuracy"] >= 0.95
