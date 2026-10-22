"""OCR stage: catch sheets, logbook pages and other documents."""
from __future__ import annotations

import io
import shutil

from ..schemas import DraftRecord, ModelInfo
from .document_parser import parse_catch_sheet
from .llm_client import OpenAICompatibleClient
from .prompts import document_prompt


class OCRResult:
    def __init__(self, text: str, records: list[DraftRecord]):
        self.text, self.records = text, records


class TesseractOCR:
    """Tesseract (Apache 2.0): reliable on printed sheets, weak on handwriting."""
    name = "tesseract"

    def info(self) -> ModelInfo:
        ok = shutil.which("tesseract") is not None
        return ModelInfo(stage="ocr", engine=self.name, model="Tesseract 5 (eng)", open_source=True, licence="Apache-2.0",
                         ready=ok, detail="Printed sheets; use vision_llm for handwriting" if ok else "Install tesseract-ocr")

    def read(self, image: bytes, media_type: str = "image/png") -> OCRResult:
        import pytesseract
        from PIL import Image, ImageOps
        img = ImageOps.grayscale(Image.open(io.BytesIO(image)))
        if max(img.size) < 1600:     # small photos read better upscaled
            s = 1600 / max(img.size)
            img = img.resize((int(img.width * s), int(img.height * s)))
        text = pytesseract.image_to_string(img, config="--psm 6")
        return OCRResult(text, parse_catch_sheet(text))


class VisionLLMOCR:
    """Open vision-language model (e.g. Qwen3-VL) served by Ollama or vLLM: reads handwriting into rows."""
    name = "vision_llm"

    def __init__(self, client: OpenAICompatibleClient, model: str):
        self.client, self.model = client, model

    def info(self) -> ModelInfo:
        ok, detail = self.client.ping()
        return ModelInfo(stage="ocr", engine=self.name, model=self.model, open_source=True,
                         licence="Apache-2.0 (Qwen3-VL; check the size you use)", ready=ok, detail=detail)

    def read(self, image: bytes, media_type: str = "image/png") -> OCRResult:
        data = self.client.chat_json(self.model, document_prompt(), image, media_type)
        recs = [DraftRecord(**r) for r in data.get("records", [])]
        text = "\n".join(f"{r.row or ''} {r.date or ''} {r.landing_site or ''} {r.vessel or ''} {r.species_local or ''} "
                         f"{r.weight_kg or ''} {r.price_kes_per_kg or ''}".strip() for r in recs)
        return OCRResult(text, recs)
