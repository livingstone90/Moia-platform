"""Settings, read from environment variables (see .env.example).

Defaults run on any laptop with no GPU and no model downloads:
Tesseract OCR, rule-based extraction and simulated speech-to-text.
Switch to open-source AI models by changing the engine variables.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data"


def _env(name: str, default: str | None = None) -> str | None:
    v = os.getenv(name)
    return v if v not in (None, "") else default


def _database_url() -> str:
    """DATABASE_URL, with plain postgres:// URLs (as Neon, Supabase etc. hand them out) mapped to the psycopg 3 driver."""
    url = _env("DATABASE_URL", f"sqlite:///{REPO_ROOT / 'ledger.db'}")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=_database_url)
    media_dir: str = field(default_factory=lambda: _env("LEDGER_MEDIA_DIR", str(REPO_ROOT / "media")))
    seed_synthetic: bool = field(default_factory=lambda: _env("LEDGER_SEED_SYNTHETIC", "1") == "1")

    # Model engines -------------------------------------------------------
    ocr_engine: str = field(default_factory=lambda: _env("LEDGER_OCR_ENGINE", "tesseract"))        # tesseract | vision_llm
    stt_engine: str = field(default_factory=lambda: _env("LEDGER_STT_ENGINE", "simulated"))        # simulated | faster_whisper
    extractor: str = field(default_factory=lambda: _env("LEDGER_EXTRACTOR", "rules"))              # rules | llm
    species_engine: str = field(default_factory=lambda: _env("LEDGER_SPECIES_ENGINE", "manual"))   # manual | vision_llm
    whisper_model: str = field(default_factory=lambda: _env("LEDGER_WHISPER_MODEL", "small"))

    # Any OpenAI-compatible server: Ollama (http://localhost:11434/v1) or vLLM (http://localhost:8000/v1)
    llm_base_url: str = field(default_factory=lambda: _env("LEDGER_LLM_BASE_URL", "http://localhost:11434/v1"))
    llm_api_key: str = field(default_factory=lambda: _env("LEDGER_LLM_API_KEY", "not-needed"))
    llm_model: str = field(default_factory=lambda: _env("LEDGER_LLM_MODEL", "qwen3:8b"))
    vlm_model: str = field(default_factory=lambda: _env("LEDGER_VLM_MODEL", "qwen3-vl:8b"))
    llm_timeout_s: float = field(default_factory=lambda: float(_env("LEDGER_LLM_TIMEOUT", "120")))


def get_settings() -> Settings:
    return Settings()
