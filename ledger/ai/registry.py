"""Builds the processing models from settings. One place decides which engine runs each stage."""
from __future__ import annotations

from ..config import Settings
from ..schemas import ModelInfo
from .extractor import LLMExtractor, RuleExtractor
from .llm_client import OpenAICompatibleClient
from .ocr import TesseractOCR, VisionLLMOCR
from .species import ManualSpecies, VisionLLMSpecies
from .stt import FasterWhisperSTT, SimulatedSTT


class ModelRegistry:
    def __init__(self, settings: Settings, client: OpenAICompatibleClient | None = None):
        self.settings = settings
        needs_llm = "llm" in (settings.extractor, settings.ocr_engine.replace("vision_", ""), settings.species_engine.replace("vision_", ""))
        self.client = client or (OpenAICompatibleClient(settings.llm_base_url, settings.llm_api_key, settings.llm_timeout_s)
                                 if needs_llm else None)
        self.extractor = LLMExtractor(self.client, settings.llm_model) if settings.extractor == "llm" else RuleExtractor()
        self.fallback_extractor = RuleExtractor()
        self.ocr = VisionLLMOCR(self.client, settings.vlm_model) if settings.ocr_engine == "vision_llm" else TesseractOCR()
        self.stt = FasterWhisperSTT(settings.whisper_model) if settings.stt_engine == "faster_whisper" else SimulatedSTT()
        self.species = VisionLLMSpecies(self.client, settings.vlm_model) if settings.species_engine == "vision_llm" else ManualSpecies()

    def info(self) -> list[ModelInfo]:
        return [self.stt.info(), self.extractor.info(), self.ocr.info(), self.species.info(),
                ModelInfo(stage="validation", engine="rules", model="species glossary + ranges", open_source=True,
                          licence="MIT (this repo)", ready=True, detail="Flags fields for the collector to confirm"),
                ModelInfo(stage="early_warning", engine="statistics", model="linear trend + t-test on catch per fisher",
                          open_source=True, licence="MIT (this repo)", ready=True, detail="pandas / numpy")]
