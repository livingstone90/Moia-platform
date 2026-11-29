"""Species from catch photos: one fish (`suggest`) or the visible top layer of a basket (`composition`)."""
from __future__ import annotations

from .. import reference
from ..schemas import ModelInfo
from .llm_client import OpenAICompatibleClient
from .prompts import basket_prompt, species_prompt


class ManualSpecies:
    """No model: the collector picks the species. Default until a vision model is running."""
    name = "manual"

    def info(self) -> ModelInfo:
        return ModelInfo(stage="species_from_photo", engine=self.name, model="collector selects", open_source=True,
                         licence="n/a", ready=True, detail="Set LEDGER_SPECIES_ENGINE=vision_llm for AI suggestions")

    def suggest(self, image: bytes, media_type: str) -> dict:
        return {"species_local": None, "confidence": 0.0, "note": "Species not suggested; collector selects it"}

    def composition(self, image: bytes, media_type: str, likely: list[str] | None = None) -> dict:
        return {"species": [], "single_species": None, "note": "No vision model; collector names the species"}


class VisionLLMSpecies:
    """Open vision-language model (e.g. Qwen3-VL). Zero-shot accuracy on fish is low (FishNet++ benchmark),
    so its answers are drafts for the collector. Phase 2: a fish finder plus a classifier trained on approved photos."""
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

    def composition(self, image: bytes, media_type: str, likely: list[str] | None = None) -> dict:
        out = self.client.chat_json(self.model, basket_prompt(likely), image, media_type)
        species = out.get("species")
        out["species"] = species if isinstance(species, list) else []
        return out
