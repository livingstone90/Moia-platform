"""Score the active processing models against the answer keys in data/samples.

Uses whatever engines are configured (env vars), so you can compare e.g. Tesseract
vs a vision LLM, or rules vs an LLM extractor:

    python scripts/evaluate_models.py
    LEDGER_EXTRACTOR=llm LEDGER_OCR_ENGINE=vision_llm python scripts/evaluate_models.py
"""
from __future__ import annotations

import json

from ledger.ai.registry import ModelRegistry
from ledger.config import DATA_DIR, get_settings
from ledger.evaluation import field_accuracy
from ledger.pipeline import Pipeline

S = DATA_DIR / "samples"


def main():
    models = ModelRegistry(get_settings())
    pipe = Pipeline(models)
    report = {"engines": {i.stage: f"{i.engine} ({i.model})" for i in models.info()}}
    for name, key in [("voice_notes.json", "transcript_sw"), ("text_messages.json", "text")]:
        preds, truth = [], []
        for item in json.loads((S / name).read_text(encoding="utf-8")):
            res = pipe.process_text(item[key])
            preds += [c.draft.model_dump() for c in res.drafts]
            truth += item["expected"]
        report[name.replace(".json", "")] = field_accuracy(preds, truth)
    for img, truth_file in [("catch_sheet_printed.png", "catch_sheet_printed_truth.json"),
                            ("log_page_handwritten.png", "log_page_handwritten_truth.json")]:
        res = pipe.process_document((S / img).read_bytes(), "image/png")
        truth = json.loads((S / truth_file).read_text(encoding="utf-8"))["expected_records"]
        report[img.replace(".png", "")] = field_accuracy([c.draft.model_dump() for c in res.drafts], truth)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
