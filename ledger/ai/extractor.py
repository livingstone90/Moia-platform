"""Extraction stage: text or transcript -> structured draft records."""
from __future__ import annotations

from ..schemas import DraftRecord, ModelInfo
from .llm_client import OpenAICompatibleClient
from .prompts import text_prompt
from .rules import rule_extract


class RuleExtractor:
    """Deterministic parser with a Swahili number reader. No model, runs anywhere."""
    name = "rules"

    def info(self) -> ModelInfo:
        return ModelInfo(stage="extraction", engine=self.name, model="rules + Swahili number parser", open_source=True,
                         licence="MIT (this repo)", ready=True, detail="Handles the common report pattern")

    def extract(self, text: str) -> list[DraftRecord]:
        return rule_extract(text)


class LLMExtractor:
    """Open LLM (e.g. Qwen3) via Ollama/vLLM; better on free-form and mixed-language reports."""
    name = "llm"

    def __init__(self, client: OpenAICompatibleClient, model: str):
        self.client, self.model = client, model

    def info(self) -> ModelInfo:
        ok, detail = self.client.ping()
        return ModelInfo(stage="extraction", engine=self.name, model=self.model, open_source=True,
                         licence="Apache-2.0 (Qwen3)", ready=ok, detail=detail)

    def extract(self, text: str) -> list[DraftRecord]:
        data = self.client.chat_json(self.model, text_prompt(text))
        return [DraftRecord(**r) for r in data.get("records", [])]
