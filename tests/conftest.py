import json

import httpx
import pytest
from fastapi.testclient import TestClient

from ledger.api.main import create_app
from ledger.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path / 't.db'}", media_dir=str(tmp_path / "media"), seed_synthetic=False,
                    ocr_engine="tesseract", stt_engine="simulated", extractor="rules", species_engine="manual")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def fake_llm_transport(reply: dict | None = None, fail: bool = False) -> httpx.MockTransport:
    """Pretends to be an OpenAI-compatible server (Ollama / vLLM)."""
    def handler(request: httpx.Request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "qwen3:8b"}]})
        if fail:
            return httpx.Response(500, json={"error": "boom"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "```json\n" + json.dumps(reply) + "\n```"}}]})
    return httpx.MockTransport(handler)
