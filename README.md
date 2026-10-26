# MOAI Catch Ledger

AI-assisted catch recording and historical logbook digitisation for Beach Management Units (BMUs) in Kilifi, Kenya. Built for the Kenya AI Accelerator pilot (application AI-2026-6301D9).

Collectors send a **catch photo**, a **voice note**, a **text message** or a photo of a **logbook page**, or fill in a **form**. The system turns each input into draft records, flags anything doubtful, and **nothing is stored until a collector approves it**. Verified records feed a county dashboard and a weekly summary returned to each BMU.

> All people, boats and catches in this repository are **synthetic**.

## Run it

Pick **one** of the two options.

### Option A: Docker (recommended)

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/). Runs the database (PostgreSQL + PostGIS), the API and the dashboard.

```bash
cp .env.example .env
docker compose up --build
```

Open the dashboard at **http://localhost:8501**. The API and its interactive docs are at http://localhost:8000/docs.

- Stop: `Ctrl+C`, or `docker compose down` (your data is kept).
- After changing code: `docker compose up -d --build api dashboard`, then refresh the browser.
- Start again from empty: `docker compose down -v` (this **deletes** the database and uploaded files).

### Option B: Local Python (SQLite)

Needs Python 3.10+ and Tesseract for reading printed sheets (`brew install tesseract`, `sudo apt install tesseract-ocr`, or the Windows installer).

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dashboard,dev]"
cp .env.example .env
```

Then, in two terminals:

```bash
make api          # API on http://localhost:8000   (uvicorn ledger.api.main:app --reload --port 8000 --env-file .env)
make dashboard    # dashboard on http://localhost:8501   (streamlit run dashboard/app.py)
```

On first start the API seeds about 580 synthetic records ending today, so the dashboard has data straight away.

## Use the dashboard

Choose your **BMU** and **who you are signed in as** in the sidebar, then:

1. **Capture** (Ingest): choose an input at the top: catch photo, voice note, text message, logbook page or form.
   - Upload or pick a sample on the left and press the button below it.
   - The draft records appear on the right, next to the source. Fields that need checking have an orange flag.
   - For catch photos, choose the species: the FishBase reference photo appears so you can compare it with the catch. Enter weight and price.
   - Press **Approve** to store the record, or **Discard**.
2. **Review queue** (Ingest): every draft still waiting, each shown next to its original photo, audio, page or message. The menu shows how many are waiting for your BMU.
3. **Records** (Data): every verified record. Select a row to see where it came from, what the AI proposed, what was corrected and the audit trail.
4. **Insights** (Data): landings by species, prices, catch per fisher, BMU zone map, early warnings, the weekly summary in Swahili and English, and the CSV export for the county.
5. **Species reference** (System): the species names collectors use, linked to the FishBase and SeaLifeBase species recorded in Kenya, with photos.

Things to try first:

- **Text message:** pick an example and press **Extract**.
- **Voice note:** keep **Sample** selected and press **Transcribe and extract**.
- **Logbook page:** choose **Printed sample** and press **Read page**: one draft per row.
- **Catch photo:** upload any fish photo, press **Process photo**, then choose the species on the draft.

![Insights](docs/images/dashboard.png)

## What works out of the box

| Part | Status |
|---|---|
| Capture, review, approval, audit trail, database | Real |
| Printed catch sheets (Tesseract) | Real, 100% on the sample sheet |
| Text and transcript extraction (rules) | Real, 100% on the samples |
| FishBase species reference (1,782 species recorded in Kenya) | Real, works offline; photos load from fishbase.se |
| Species suggestion from photos | The collector chooses; AI suggestion needs the vision model |
| Your own voice recordings | Need the Whisper speech engine; the default only knows the 3 sample notes |
| Handwritten logbook pages | Need the vision model |
| Data | Synthetic |

The AI models (Qwen3, Qwen3-VL, Whisper) are open source and switched on with environment variables. See [docs/TECHNICAL.md](docs/TECHNICAL.md#4-models-and-engines).

## Common tasks

```bash
make test        # run the 45 tests (no GPU or model server needed)
make eval        # score the active models against the sample answer keys
make seed        # reset and reseed the synthetic data
make fishbase    # rebuild the Kenyan FishBase species list (first: pip install -e ".[fishbase]")
```

## Repository layout

```
├── ledger/                    backend package (FastAPI API, pipeline, models, validation, database, analytics)
├── dashboard/                 Streamlit app: app.py (navigation), common.py (review card), app_pages/
├── data/
│   ├── reference/             species glossary, gear, BMUs, fishbase_kenya.json
│   ├── samples/               sample uploads + answer keys
│   └── synthetic/             CSV snapshot of the synthetic data
├── scripts/                   FishBase download, seeding, export, sample assets, model evaluation
├── tests/                     45 tests
├── docs/                      technical documentation, API reference, production schema
├── Dockerfile, docker-compose.yml, Makefile, .env.example
└── .github/workflows/ci.yml   lint + tests on every push
```

## Documentation

- [docs/TECHNICAL.md](docs/TECHNICAL.md): architecture, ingestion pipeline, models and how to switch them, FishBase reference, validation rules, data model, dashboard structure, configuration, development workflow, status against the pilot plan, troubleshooting
- [docs/API.md](docs/API.md): every endpoint, with curl examples
- [docs/postgres_production_schema.sql](docs/postgres_production_schema.sql): production database design

## Licence

MIT. Third-party models, tools and data keep their own licences: see [docs/TECHNICAL.md](docs/TECHNICAL.md#4-models-and-engines) for models, and note that most FishBase photos are for non-commercial use.
