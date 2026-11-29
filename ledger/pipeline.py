"""Processing pipeline: capture -> (speech-to-text | OCR) -> extraction -> validation -> drafts.

Every input becomes one or more CheckedDrafts that a collector must approve.
If an AI model is unreachable, text falls back to the rule-based extractor, and
photos and documents open as empty drafts for manual entry, so field work never stops.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from .ai.llm_client import LLMError
from .ai.registry import ModelRegistry
from .basket import net_weight, split_basket
from .schemas import CheckedDraft, DraftRecord
from .validation import validate

log = logging.getLogger(__name__)


@dataclass
class PipelineResult:
    drafts: list[CheckedDraft]
    engine: str
    transcript: str | None = None
    ocr_text: str | None = None
    basket: dict | None = None


class Pipeline:
    def __init__(self, models: ModelRegistry):
        self.m = models

    def process_text(self, text: str) -> PipelineResult:
        try:
            recs = self.m.extractor.extract(text)
            if recs:
                return PipelineResult([validate(r) for r in recs], f"extract:{self.m.extractor.name}")
        except (LLMError, ValueError) as exc:
            log.warning("Extractor failed, using rules: %s", exc)
        recs = self.m.fallback_extractor.extract(text)
        return PipelineResult([validate(r) for r in recs], "extract:rules(fallback)")

    def process_voice(self, audio: bytes, filename: str) -> PipelineResult:
        transcript = self.m.stt.transcribe(audio, filename)
        res = self.process_text(transcript)
        res.engine = f"stt:{self.m.stt.name} + {res.engine}"
        res.transcript = transcript
        return res

    def process_photo(self, image: bytes, media_type: str, landing_site: str | None) -> PipelineResult:
        base = DraftRecord(landing_site=landing_site)
        try:
            s = self.m.species.suggest(image, media_type)
        except LLMError as exc:
            log.warning("Species model failed: %s", exc)
            s = {"species_local": None, "confidence": 0, "note": "Species model unavailable; collector selects it"}
        conf = float(s.get("confidence") or 0)
        base.species_local = s.get("species_local")
        base.uncertain = [] if base.species_local and conf >= 0.7 else ["species_local"]
        base.note = (f"Suggested {base.species_local} ({conf:.0%}). " if base.species_local else "") + (s.get("note") or "")
        base.note += " Weight and price are entered by the collector."
        return PipelineResult([validate(base)], f"species:{self.m.species.name}")

    def process_basket(self, image: bytes, media_type: str, landing_site: str | None, gross_kg: float, tare_kg: float = 0.0,
                       corrections: dict[str, float] | None = None, likely: list[str] | None = None) -> PipelineResult:
        """Photo of the top of a basket + its weighed total -> one draft per species with its share of the net weight."""
        net_weight(gross_kg, tare_kg)                       # reject impossible weights before calling a model
        try:
            comp = self.m.species.composition(image, media_type, likely)
        except LLMError as exc:
            log.warning("Species model failed on basket: %s", exc)
            comp = {"species": [], "note": "Species model unavailable; collector names the species"}
        split = split_basket(comp.get("species") or [], gross_kg, tare_kg, corrections)
        drafts = []
        for line in split.lines:
            d = DraftRecord(landing_site=landing_site, species_local=line.species_local, weight_kg=line.weight_kg)
            if not line.species_local or line.confidence < 0.7:
                d.uncertain.append("species_local")
            if split.label != f"main: {line.species_local}" and len(split.lines) > 1:
                d.uncertain.append("weight_kg")          # split weights are estimates; single-species baskets are weighed
            seen = f"{line.visible_count} visible, " if line.visible_count else ""
            merged = f" (includes {', '.join(line.merged)})" if line.merged else ""
            d.note = (f"Basket {split.net_kg} kg net ({split.label}). {line.species_local or 'Unnamed species'}{merged}: "
                      f"{seen}{line.share:.0%} of the weight" + (f", photo share {line.estimated_share:.0%} × factor {line.factor}"
                                                                if line.factor != 1.0 else "") + ". Price entered by the collector.")
            drafts.append(validate(d))
        res = PipelineResult(drafts, f"basket:{self.m.species.name}")
        res.basket = split.as_dict() | {"model_note": comp.get("note"), "single_species": comp.get("single_species")}
        return res

    def process_document(self, image: bytes, media_type: str) -> PipelineResult:
        try:
            r = self.m.ocr.read(image, media_type)
        except (LLMError, ValueError, OSError) as exc:
            log.warning("OCR failed: %s", exc)
            return PipelineResult([validate(DraftRecord(note=f"OCR failed ({exc}); enter rows manually"))], f"ocr:{self.m.ocr.name}")
        recs = r.records or [DraftRecord(note="No rows recognised. Handwritten pages need LEDGER_OCR_ENGINE=vision_llm.")]
        return PipelineResult([validate(x) for x in recs], f"ocr:{self.m.ocr.name}", ocr_text=r.text)
