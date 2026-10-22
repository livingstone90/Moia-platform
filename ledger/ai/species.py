"""Species suggestion from catch photos."""
from __future__ import annotations

from .. import reference
from ..schemas import ModelInfo
from .llm_client import OpenAICompatibleClient
from .prompts import species_prompt


class ManualSpecies:
    """No model: the collector picks the species. Default until a vision model is running."""
    name = "manual"

    def info(self) -> ModelInfo:
        return ModelInfo(stage="species_from_photo", engine=self.name, model="collector selects", open_source=True,
                         licence="n/a", ready=True, detail="Set LEDGER_SPECIES_ENGINE=vision_llm for AI suggestions")

    def suggest(self, image: bytes, media_type: str) -> dict:
        return {"species_local": None, "confidence": 0.0, "note": "Species not suggested; collector selects it"}


class VisionLLMSpecies:
    """Open vision-language model (e.g. Qwen3-VL). Phase 2: replace with a classifier fine-tuned on approved photos."""
    name = "vision_llm"

    def __init__(self, client: OpenAICompatibleClient, model: str):
        self.client, self.model = client, model

    def info(self) -> ModelInfo:
        ok, detail = self.client.ping()
        return ModelInfo(stage="species_from_photo", engine=self.name, model=self.model, open_source=True,
                         licence="Apache-2.0 (Qwen3-VL; check the size you use)", ready=ok, detail=detail)

    def suggest(self, image: bytes, media_type: str) -> dict:
        s = self.client.chat_json(self.model, species_prompt(), image, media_type)
        s["species_local"] = reference.normalise_species(s.get("species_local"))
        return s
