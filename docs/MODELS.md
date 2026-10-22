# Models used for data processing

All engines are open source. Check `GET /models` (or the dashboard's **Models** page) to see what is running and whether it is reachable.

| Stage | Default engine (CPU, no downloads) | Open-source AI engine | Switch with |
|---|---|---|---|
| Speech-to-text | `simulated`: transcripts of the 3 sample notes | `faster_whisper`: OpenAI Whisper (MIT) via faster-whisper (MIT) | `LEDGER_STT_ENGINE`, `LEDGER_WHISPER_MODEL` |
| Extraction (text → JSON) | `rules`: parser + Swahili number reader | `llm`: Qwen3 (Apache 2.0) on Ollama or vLLM | `LEDGER_EXTRACTOR`, `LEDGER_LLM_MODEL` |
| OCR (documents → rows) | `tesseract`: Tesseract 5 (Apache 2.0) + sheet parser | `vision_llm`: Qwen3-VL on Ollama or vLLM, reads handwriting | `LEDGER_OCR_ENGINE`, `LEDGER_VLM_MODEL` |
| Species from photo | `manual`: collector selects | `vision_llm`: Qwen3-VL suggests species + confidence | `LEDGER_SPECIES_ENGINE` |
| Validation | rules + species glossary (`data/reference`) | – | – |
| Early warning | linear trend + t-test (numpy) | – | – |
| Forecasting (Phase 2) | baselines + rolling backtest | LightGBM / StatsForecast | `ledger/analytics/forecast.py` |

Check each model's licence for the exact size you deploy, especially for commercial (Data-as-a-Service) use.

## Running open models locally with Ollama

```bash
docker compose --profile ai up -d ollama            # or install Ollama natively
docker compose exec ollama ollama pull qwen3:8b     # text extraction
docker compose exec ollama ollama pull qwen3-vl:8b  # OCR of handwriting + species from photos
```

Model tags change over time; check the Ollama library for current Qwen3 / Qwen3-VL tags and set `LEDGER_LLM_MODEL` / `LEDGER_VLM_MODEL` to match. Then set in `.env`:

```
LEDGER_EXTRACTOR=llm
LEDGER_OCR_ENGINE=vision_llm
LEDGER_SPECIES_ENGINE=vision_llm
LEDGER_LLM_BASE_URL=http://ollama:11434/v1     # http://localhost:11434/v1 outside Docker
```

vLLM works the same way (`LEDGER_LLM_BASE_URL=http://<host>:8000/v1`); it is the better choice on a GPU server.

## Speech-to-text with Whisper

```bash
pip install -e ".[speech]"
# set LEDGER_STT_ENGINE=faster_whisper in .env, then
make api
```

Base Whisper is weak on Swahili. Point `LEDGER_WHISPER_MODEL` at a Swahili fine-tune (converted to CTranslate2 format for faster-whisper) and measure word error rate on recordings from Kilifi collectors before choosing.

## Measuring accuracy

```bash
python scripts/evaluate_models.py                                        # active engines
LEDGER_EXTRACTOR=llm LEDGER_OCR_ENGINE=vision_llm python scripts/evaluate_models.py
```

Scores field-level accuracy against the answer keys in `data/samples/`. Current defaults: 100% on the voice transcripts, text messages and printed catch sheet. The bundled "handwritten" page was rendered with a fallback font, so Tesseract reads it better than it would read real handwriting; use photos of real logbook pages for an honest benchmark.

## Improving the models

Every collector correction is stored (`records.corrections`, with the draft and source). That is the labelled data for fine-tuning Whisper on coastal Swahili and the vision model on Kilifi handwriting and species.
