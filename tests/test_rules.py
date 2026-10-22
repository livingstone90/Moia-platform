import json

import pytest

from ledger.ai.rules import rule_extract
from ledger.config import DATA_DIR
from ledger.evaluation import field_accuracy

VOICE = json.loads((DATA_DIR / "samples" / "voice_notes.json").read_text(encoding="utf-8"))
TEXT = json.loads((DATA_DIR / "samples" / "text_messages.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sample", VOICE, ids=lambda s: s["id"])
def test_voice_transcripts(sample):
    preds = [r.model_dump() for r in rule_extract(sample["transcript_sw"])]
    assert field_accuracy(preds, sample["expected"])["accuracy"] == 1.0


@pytest.mark.parametrize("sample", TEXT, ids=lambda s: s["id"])
def test_text_messages(sample):
    preds = [r.model_dump() for r in rule_extract(sample["text"])]
    assert field_accuracy(preds, sample["expected"])["accuracy"] == 1.0


def test_no_species_gives_empty_draft():
    recs = rule_extract("Habari za asubuhi")
    assert len(recs) == 1 and recs[0].species_local is None
