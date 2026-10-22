# MOAI Catch Ledger

AI-assisted catch recording, document OCR and analytics for Beach Management Units (BMUs) in Kilifi, Kenya. Built for the Kenya AI Accelerator pilot (application AI-2026-6301D9).

Collectors upload a **catch photo**, a **catch sheet or logbook page** (OCR), a **voice note** or a **text message**, or fill in a **data-collection form**. A FastAPI backend runs open-source models to turn each input into draft records, validation rules flag anything doubtful, and **nothing is stored until a collector approves it**. A Streamlit dashboard shows what has been ingested and the analysis: landings by species, prices, catch per fisher, BMU zones, early warnings and the weekly summary sent back to each BMU.

> All people, boats and catches in this repository are **synthetic**.

![Dashboard](docs/images/dashboard.png)

## Quick start

### Option A: Docker (PostgreSQL + PostGIS, API, dashboard)

```bash
cp .env.example .env
docker compose up --build
```

- Dashboard: http://localhost:8501
- API docs: http://localhost:8000/docs

### Option B: Local Python (SQLite)

Needs Python 3.10+ and Tesseract (`sudo apt install tesseract-ocr`, `brew install tesseract`, or the Windows installer).

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dashboard,dev]"
cp .env.example .env

uvicorn ledger.api.main:app --reload --port 8000 --env-file .env   # terminal 1 (or: make api)
streamlit run dashboard/app.py                                     # terminal 2 (or: make dashboard)
pytest -q                                                          # 44 tests (or: make test)
```

On first start the API seeds about 580 synthetic records ending today, so the dashboard has data straight away.

## The dashboard

| Menu | What it does |
|---|---|
| **Upload** | Tabs for catch photo, document (OCR), audio (record in the browser, upload, or use a sample) and text message. Shows the engine used, the transcript or OCR text, and an editable review card per draft with flagged fields. |
| **Data collection** | Form with all record fields. Same validation as AI drafts; flagged entries need confirmation. |
| **Review queue** | Every draft still waiting for approval. |
| **Dashboard** | KPIs, early warnings, weekly landings by species, BMU zone map, prices, catch per fisher, input sources, AI correction rate, weekly BMU summary (Swahili and English), CSV export. |
| **Records** | All verified records; open one to see its source, AI draft, corrections and audit trail. |
| **Models** | The model running at each processing stage, its licence and status (from `GET /models`). |

![Upload and review](docs/images/upload_review.png)

## Models used for data processing

Every stage has a default that runs on any laptop, and an open-source AI model you switch on with one environment variable. Details: [docs/MODELS.md](docs/MODELS.md).

| Stage | Default | Open-source AI option |
|---|---|---|
| Speech-to-text | simulated (sample notes) | Whisper via faster-whisper |
| Extraction | rules + Swahili number parser | Qwen3 on Ollama / vLLM |
| OCR | Tesseract + sheet parser | Qwen3-VL on Ollama / vLLM (handwriting) |
| Species from photo | collector selects | Qwen3-VL |
| Early warning | trend test on catch per fisher | – |
| Forecasting (Phase 2) | baselines + backtest | LightGBM / StatsForecast |

```bash
docker compose --profile ai up -d          # starts Ollama alongside the stack
docker compose exec ollama ollama pull qwen3:8b
docker compose exec ollama ollama pull qwen3-vl:8b
# then in .env: LEDGER_EXTRACTOR=llm  LEDGER_OCR_ENGINE=vision_llm  LEDGER_SPECIES_ENGINE=vision_llm
```

Measure any configuration against the sample answer keys: `python scripts/evaluate_models.py`.

## Repository layout

```
├── ledger/                    backend package
│   ├── api/                   FastAPI app and routes
│   ├── ai/                    processing models: stt, ocr, extractor, species, rules, prompts, registry
│   ├── analytics/             metrics, early warnings, weekly summaries, forecasting backtests
│   ├── pipeline.py            capture -> model stages -> validation -> drafts
│   ├── validation.py          rules that flag fields for review
│   ├── db.py, repository.py   SQLAlchemy tables and data access (SQLite / PostgreSQL)
│   └── synthetic.py           synthetic landing history
├── dashboard/                 Streamlit app (talks to the API only)
├── data/
│   ├── reference/             species glossary, gear, BMUs
│   ├── samples/               sample uploads + answer keys
│   └── synthetic/             CSV snapshot of the synthetic data
├── scripts/                   seed, export, sample assets, model evaluation
├── tests/                     44 tests (no GPU or model server needed)
├── docs/                      architecture, models, API, production schema
├── Dockerfile, docker-compose.yml, Makefile, .env.example
└── .github/workflows/ci.yml   lint + tests on every push
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): data flow, principles, code map, early-warning method
- [docs/MODELS.md](docs/MODELS.md): engines, licences, switching to open models, evaluation
- [docs/API.md](docs/API.md): endpoints and examples

## What is real and what is simulated

| Part | Status |
|---|---|
| API, database, review and approval, audit trail | Real |
| OCR of printed sheets (Tesseract) | Real, 100% on the sample sheet |
| Text and transcript extraction (rules) | Real, 100% on the samples |
| LLM / vision-LLM engines | Real code, tested against a mock server; needs Ollama or vLLM running |
| Speech-to-text | Simulated by default; Whisper engine included (`pip install -e ".[speech]"`) |
| Data | Synthetic |

## Push to GitHub

```bash
git init && git add . && git commit -m "MOAI Catch Ledger: API, models, dashboard, synthetic data"
git branch -M main
git remote add origin https://github.com/<your-account>/moai-catch-ledger.git
git push -u origin main
```

## Licence

MIT. Third-party models and tools keep their own licences (see docs/MODELS.md).
