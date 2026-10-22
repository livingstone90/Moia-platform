"""Speech-to-text stage for collectors' voice notes."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from ..config import DATA_DIR
from ..schemas import ModelInfo


class SimulatedSTT:
    """Returns the stored transcript of the bundled sample voice notes (v1, v2, v3).
    Lets the full pipeline run without downloading a speech model."""
    name = "simulated"

    def __init__(self):
        rows = json.loads((DATA_DIR / "samples" / "voice_notes.json").read_text(encoding="utf-8"))
        self.by_id = {r["id"]: r["transcript_sw"] for r in rows}

    def info(self) -> ModelInfo:
        return ModelInfo(stage="speech_to_text", engine=self.name, model="sample transcripts", open_source=True,
                         licence="n/a", ready=True, detail="Only the sample notes v1-v3; set LEDGER_STT_ENGINE=faster_whisper for real audio")

    def transcribe(self, audio: bytes, filename: str) -> str:
        key = Path(filename).stem.lower()
        if key not in self.by_id:
            raise ValueError("Simulated speech-to-text only knows the sample notes v1, v2, v3. "
                             "Set LEDGER_STT_ENGINE=faster_whisper to transcribe real recordings.")
        return self.by_id[key]


class FasterWhisperSTT:
    """OpenAI Whisper (MIT) run locally with faster-whisper (MIT). Swahili, CPU or GPU.
    Swap LEDGER_WHISPER_MODEL for a Swahili fine-tune when you have one."""
    name = "faster_whisper"

    def __init__(self, model_size: str = "small"):
        self.model_size = model_size
        self._model = None

    def info(self) -> ModelInfo:
        try:
            import faster_whisper  # noqa: F401
            ok, detail = True, "Model weights download on first use"
        except ImportError:
            ok, detail = False, 'pip install ".[speech]"'
        return ModelInfo(stage="speech_to_text", engine=self.name, model=f"whisper-{self.model_size}", open_source=True,
                         licence="MIT", ready=ok, detail=detail)

    def transcribe(self, audio: bytes, filename: str) -> str:
        if self._model is None:
            from faster_whisper import WhisperModel
            self._model = WhisperModel(self.model_size, device="auto", compute_type="int8")
        with tempfile.NamedTemporaryFile(suffix=Path(filename).suffix or ".wav") as f:
            f.write(audio)
            f.flush()
            segments, _ = self._model.transcribe(f.name, language="sw")
            return " ".join(s.text.strip() for s in segments).strip()
