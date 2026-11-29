# Technical documentation

How the MOAI Catch Ledger is built, how data moves through it, which models run at each stage and how to change them. For running the app, see the [README](../README.md); for endpoint details, see [API.md](API.md).

Contents

1. [What the system does](#1-what-the-system-does)
2. [Architecture](#2-architecture)
3. [The ingestion pipeline](#3-the-ingestion-pipeline)
4. [Models and engines](#4-models-and-engines)
5. [FishBase species reference](#5-fishbase-species-reference)
6. [Validation rules](#6-validation-rules)
7. [Data model and audit trail](#7-data-model-and-audit-trail)
8. [API](#8-api)
9. [Dashboard](#9-dashboard)
10. [Analytics](#10-analytics)
11. [Configuration](#11-configuration)
12. [Development workflow](#12-development-workflow)
13. [Status against the pilot plan](#13-status-against-the-pilot-plan)
14. [Troubleshooting](#14-troubleshooting)
15. [County reference data and catch returns](#15-county-reference-data-and-catch-returns)

---

## 1. What the system does

Collectors at Kilifi Beach Management Units (BMUs) send a catch photo, a voice note, a text message or a photo of a logbook page, or fill in a form. The API turns each input into **draft records**, validation rules flag anything doubtful, and **nothing is stored until a collector approves it**. Verified records feed the county dashboard and a weekly summary returned to each BMU.

Two intake pathways, as in the pilot design:

- **Pathway A, new catch reports:** photo, voice, text, form.
- **Pathway B, historical logs:** photos or scans of printed or handwritten logbook pages, one draft per row.

Design principles:

1. **Nothing is stored without a person.** Every AI output is a draft. A collector approves it, and corrections are recorded.
2. **Every stage has a model you can swap.** `ledger/ai/registry.py` picks the engine for each stage from environment variables. Defaults need no GPU and no downloads.
3. **Field work never stops.** If a model is unreachable, text falls back to rules, and photos and documents open as empty drafts for manual entry.
4. **Full traceability.** Each report keeps its raw input and the engine that processed it; each record links to its draft, its corrections and an audit trail.

## 2. Architecture

```mermaid
flowchart LR
    subgraph Capture["Dashboard (Streamlit)"]
        U1[Catch photo]
        U2[Logbook page]
        U3[Voice note]
        U4[Text message]
        F[Form]
    end
    subgraph API["FastAPI backend"]
        STT[Speech-to-text<br/>simulated / Whisper]
        OCR[OCR<br/>Tesseract / Qwen3-VL]
        EXT[Extraction<br/>rules / Qwen3]
        SP[Species suggestion<br/>manual / Qwen3-VL<br/>+ FishBase reference]
        VAL[Validation rules]
        Q[(Drafts<br/>pending review)]
        DB[(Records + audit trail<br/>SQLite / PostgreSQL)]
        AN[Analytics]
    end
    U3 --> STT --> EXT
    U4 --> EXT
    U2 --> OCR --> VAL
    U1 --> SP --> VAL
    EXT --> VAL --> Q
    Q -- collector approves --> DB
    F -- validation, then save --> DB
    DB --> AN --> D[Insights, weekly BMU summary,<br/>CSV export]
```

The dashboard never processes anything itself: it calls the API over HTTP (`dashboard/api_client.py`). The same API can serve a future offline mobile app (PWA) or a WhatsApp / USSD gateway.

### Code map

| Path | Responsibility |
|---|---|
| `ledger/api/main.py` | App factory; builds the model registry and pipeline, seeds synthetic data on first start |
| `ledger/api/routes_reports.py` | Capture endpoints, report media, review queue, approve and discard |
| `ledger/api/routes_records.py` | Form entry, verified records, record detail, CSV export |
| `ledger/api/routes_analytics.py` | Dashboard metrics, weekly BMU summary, forecasting backtest |
| `ledger/api/routes_system.py` | Health, models, reference data including FishBase |
| `ledger/pipeline.py` | Runs the stages for each input kind and handles fallbacks |
| `ledger/ai/registry.py` | Chooses the engine for each stage from settings |
| `ledger/ai/stt.py`, `ocr.py`, `extractor.py`, `species.py` | The engines for each stage |
| `ledger/ai/rules.py`, `swahili_numbers.py`, `document_parser.py` | Rule-based extraction, Swahili number reader, catch-sheet row parser |
| `ledger/ai/llm_client.py`, `prompts.py` | OpenAI-compatible client (Ollama / vLLM) and prompts |
| `ledger/validation.py` | Rules that flag fields for the collector |
| `ledger/reference.py` | Loads species glossary, gear, vessel codes, BMUs and landing sites, and the FishBase file |
| `ledger/county_import.py` | Reads the county's catch-return workbooks and runs the data-quality checks |
| `ledger/api/routes_landings.py` | Import county workbooks, monthly totals, latest import report |
| `ledger/db.py`, `ledger/repository.py` | Tables and all database reads and writes |
| `ledger/analytics/` | Metrics, early warnings, weekly summaries, forecasting backtests |
| `ledger/synthetic.py` | Synthetic landing history |
| `dashboard/` | Streamlit app: `app.py` (navigation), `common.py` (shared review card), `app_pages/` |
| `scripts/` | FishBase download, seeding, CSV export, sample assets, model evaluation |
| `data/reference/` | Species glossary, gear, BMUs, `fishbase_kenya.json` |
| `data/samples/` | Sample uploads with answer keys |

## 3. The ingestion pipeline

Every input follows the same four steps: **capture → understand → verify → store**.

| Input | Endpoint | Understand | Drafts |
|---|---|---|---|
| Text message | `POST /reports/text` | Extraction (rules or LLM) | One per catch line |
| Voice note | `POST /reports/voice` | Speech-to-text, then extraction | One per catch line |
| Catch photo | `POST /reports/photo` | Species suggestion | One; weight and price entered by the collector |
| Logbook page | `POST /reports/document` | OCR, then row parser | One per row |
| Form | `POST /records` | None | Saved directly once checks pass or are confirmed |

For each capture the API:

1. Saves the raw input as a **report** (text, plus the media file in `LEDGER_MEDIA_DIR`) with the engine names that processed it.
2. Runs the stages in `ledger/pipeline.py`. Failures fall back rather than error: an unreachable LLM falls back to rules; a failed species model or OCR returns an empty draft with a note.
3. Runs `validation.validate` on every draft and stores it as **pending** with its flags.
4. Returns the drafts, flags, transcript or OCR text to the caller.

A collector then approves (with any corrections) or discards each draft. Approval writes a **record**, marks it `corrected` if any field changed, and keeps the corrections. Approval is blocked only when a required field (landing site, species, weight, price) is empty.

### Photos

The pilot does not estimate weight from photos. The species engine only suggests a species. A suggestion below 70% confidence is flagged. The review card then shows the FishBase reference photo for the chosen species, so the collector can compare it with the catch before approving.

## 4. Models and engines

All engines are open source. `GET /models` reports the engine, model, licence and readiness for each stage.

| Stage | Default (CPU, no downloads) | Open-source AI engine | Switch with |
|---|---|---|---|
| Speech-to-text | `simulated`: transcripts of the 3 sample notes | `faster_whisper`: Whisper (MIT) via faster-whisper | `LEDGER_STT_ENGINE`, `LEDGER_WHISPER_MODEL` |
| Extraction (text → JSON) | `rules`: parser + Swahili number reader | `llm`: Qwen3 (Apache 2.0) on Ollama or vLLM | `LEDGER_EXTRACTOR`, `LEDGER_LLM_MODEL` |
| OCR (pages → rows) | `tesseract`: Tesseract 5 + sheet parser | `vision_llm`: Qwen3-VL, reads handwriting | `LEDGER_OCR_ENGINE`, `LEDGER_VLM_MODEL` |
| Species from photo | `manual`: collector selects | `vision_llm`: Qwen3-VL suggests species + confidence | `LEDGER_SPECIES_ENGINE` |
| Validation | rules + species glossary | – | – |
| Early warning | linear trend + t-test (numpy) | – | – |
| Forecasting (Phase 2) | baselines + rolling backtest | LightGBM / StatsForecast | `ledger/analytics/forecast.py` |

Check each model's licence for the exact size you deploy, especially for commercial (Data-as-a-Service) use.

### Running open models with Ollama

```bash
docker compose --profile ai up -d ollama            # or install Ollama natively
docker compose exec ollama ollama pull qwen3:8b     # text extraction
docker compose exec ollama ollama pull qwen3-vl:8b  # handwriting OCR + species from photos
```

Then set in `.env` and restart the API:

```
LEDGER_EXTRACTOR=llm
LEDGER_OCR_ENGINE=vision_llm
LEDGER_SPECIES_ENGINE=vision_llm
LEDGER_LLM_BASE_URL=http://ollama:11434/v1     # http://localhost:11434/v1 outside Docker
```

Model tags change over time; set `LEDGER_LLM_MODEL` / `LEDGER_VLM_MODEL` to the tags you pulled. vLLM works the same way (`LEDGER_LLM_BASE_URL=http://<host>:8000/v1`) and is the better choice on a GPU server. Docker on a Mac has no GPU access, so an 8B vision model is slow there and may exceed the 120-second `LEDGER_LLM_TIMEOUT`.

### Speech-to-text with Whisper

```bash
pip install -e ".[speech]"
# set LEDGER_STT_ENGINE=faster_whisper in .env, then restart the API
```

Base Whisper is weak on Swahili. Point `LEDGER_WHISPER_MODEL` at a Swahili fine-tune (CTranslate2 format) and measure word error rate on Kilifi recordings before choosing.

### Measuring accuracy

```bash
python scripts/evaluate_models.py                                        # active engines
LEDGER_EXTRACTOR=llm LEDGER_OCR_ENGINE=vision_llm python scripts/evaluate_models.py
```

This scores field-level accuracy against the answer keys in `data/samples/`. The defaults currently score 100% on the voice transcripts, text messages and printed catch sheet. The bundled "handwritten" page was rendered with a font, so it overstates Tesseract on real handwriting; use photos of real logbook pages for an honest benchmark.

### Improving the models

Every collector correction is stored (`records.corrections`, alongside the draft and its source). That is the labelled data for fine-tuning Whisper on coastal Swahili and the vision model on Kilifi handwriting and species.

## 5. FishBase species reference

FishBase does not identify species from photos. It is used as a reference: each species in the glossary is linked to the species FishBase records in Kenya, with a reference photo collectors can compare against the catch.

### How the data is built

`scripts/fetch_fishbase.py` (run with `make fishbase`):

1. Downloads Parquet snapshots of FishBase and SeaLifeBase (`species`, `country`, `countref`, `families`, `comnames`, `picturesmain`, `maturity`) from the rfishbase dataset on Hugging Face (`cboettig/fishbase`, default version `v25.04`). The files are cached in `data/fishbase_cache/`, which git ignores.
2. Keeps species recorded in the country (Kenya = FishBase country code `404`), dropping records marked misidentification, error, not established or absent. The result is 1,106 FishBase fish and 676 SeaLifeBase species (octopus, squid and lobster are in SeaLifeBase, not FishBase).
3. Collects Swahili common names listed for Kenya and for Tanzania, maximum and common length, maximum weight, length at maturity (Kenyan studies first, otherwise the median of all studies), and the preferred photo with its author and licence.
4. Links each glossary entry in `data/reference/species.json` by its `scientific` field: `Genus spp.` → that genus, a name ending in `-idae` → that family, `Genus species` → that species. The species shown to collectors is chosen in this order: the one with the glossary's Swahili name in Kenya, then in Tanzania, then a name starting with it, then one with a photo, then the most commercially important.
5. Writes `data/reference/fishbase_kenya.json` (about 1 MB, committed so the API works offline) with `source`, `groups` (one per glossary key) and `species`.

Options: `--country <name or code>`, `--version <snapshot>`, `--refresh` (download again), `--out <path>`.

The glossary now holds the 43 species categories of the county BMU catch form (section 15). 40 are linked to Kenyan FishBase or SeaLifeBase species. The other three are *fulusi* (mixed demersals) and *other pelagics*, which have no single taxon, and *nduoro* (blue marlin), which FishBase does not record for Kenya. `make fishbase` prints the full link table.

FishBase now lists Kenya's "kolekole" under *Ferdauia ferdau* (formerly *Caranx*), so the `Caranx spp.` group falls back to *C. ignobilis*. To change a link, edit `scientific` in `species.json` and run `make fishbase` again.

### How it is used

- `ledger/reference.py`: `fishbase()` loads the file (empty if missing), `fishbase_profile(key)` returns the shown species, `fishbase_group(key)` returns every species in the group.
- `GET /reference` includes `fishbase: {key: profile}`; `GET /reference/fishbase/{key}` lists the group.
- The review card shows the reference photo as soon as a species is chosen; the **Species reference** page lists every group.

### Photo licences

Photos are linked from fishbase.se / sealifebase.se, not copied. Most are "non-commercial use" or "permission required". The dashboard shows the author and licence next to each photo. Check each licence before using any FishBase photo to train a model; the expert-verified pilot photo set is the intended training data.

## 6. Validation rules

`ledger/validation.py` runs on every draft and on form entries. Flags never block on their own; they highlight fields for the collector.

| Field | Flagged when |
|---|---|
| Any | The model marked it uncertain |
| Species | Missing, or not in the glossary (names and aliases are normalised to the Swahili key) |
| Weight | Missing, ≤ 0, or above 2.2 × the species' typical upper weight |
| Price | Missing, or below 0.7 × / above 1.35 × the species' usual price range (from the county returns where they have 6+ priced months; `price_basis` in `species.json` says which) |
| Crew | Missing |
| Landing site | Not a known BMU landing site |

Price ranges for 30 species come from the Kilifi Central county returns (2024–2025, 10th–90th percentile of monthly prices); the rest, and all per-record weight ranges, are planning assumptions. Agree them with Kilifi County and KMFRI before field use, and recalculate prices yearly: they rose 5–10% a year in 2021–2025.

## 7. Data model and audit trail

`reports` (raw input, media path, engine) → `drafts` (proposal + flags; pending, approved or discarded) → `records` (verified landings), with `audit_events` recording every step (captured, drafted, approved or discarded, stored).

- SQLite locally (`ledger.db`), PostgreSQL + PostGIS in Docker.
- Media files live in `LEDGER_MEDIA_DIR` (a Docker volume in compose) and are served back by `GET /reports/{id}/media` for side-by-side review. The endpoint only serves files inside the media directory.
- For production PostGIS details (hashed phone numbers, restricted fishing points, an aggregated view for partners) see `docs/postgres_production_schema.sql`.

## 8. API

Interactive docs: http://localhost:8000/docs. Full endpoint list and curl examples: [API.md](API.md).

Endpoints added during the FishBase and dashboard work:

| Method | Path | Purpose |
|---|---|---|
| GET | `/reference` | Now also returns `fishbase`, the reference species for each glossary key |
| GET | `/reference/fishbase/{key}` | Every Kenyan FishBase / SeaLifeBase species in a glossary group |
| GET | `/reports/{id}/media` | The original photo, audio or page of a report |
| GET | `/drafts/pending` | Now includes `has_media` per draft |
| GET | `/records/{id}` | `source_report` now includes the report `id` |

## 9. Dashboard

Streamlit multipage app (`dashboard/app.py` sets up navigation, the logo in `dashboard/assets/` and the sidebar; pages live in `dashboard/app_pages/`). The sidebar shows the navigation, then **Working as** (BMU and collector, shared by all pages) and a collapsed **System status** with the engine behind each stage.

| Section | Page | File | Purpose |
|---|---|---|---|
| Overview | Insights (home) | `insights.py` | Tabs: **County landings** (real monthly returns: 12-month KPIs with change, auto "what stands out", landings by group, seasonality, top species, catch mix by year, price trend, species explorer, table + CSV); **Pilot records** (verified records, synthetic history optional, early warnings); **Data quality** (import issues and the workbook import form); **BMU summary** (weekly message, CSV export) |
| Field work | Capture | `capture.py` | Choose an input (basket photo first); source on the left, drafts on the right |
| Field work | Review queue | `review.py` | Pending drafts grouped by report, each next to its source; count shown in the menu |
| Data | Records | `records.py` | Verified records; select a row for source, AI draft, corrections and audit trail |
| Data | Species reference | `reference.py` | Glossary linked to FishBase, with photos; browse every Kenyan species in a group |

Charts share one style (`common.style` / `common.show`): titles as headings above the chart, legend on top, quiet grid, one categorical palette in fixed order (`SERIES`), fixed colours per species group (`GROUP_COLOR`) and grey for "Other" (at most 7 named species per chart).

`dashboard/common.py` holds the shared pieces:

- `review_card` is a Streamlit fragment, so editing one draft reruns only that card. Species comes first and shows the FishBase reference straight away. Flagged fields carry an orange flag. Approve sends only the changed fields.
- `show_source` shows the photo, audio, page, message or transcript.
- `reference()` and `media()` cache API responses.

## 10. Analytics

- **Metrics** (`analytics/metrics.py` and the Insights page): weekly landings, prices, catch per fisher, input sources, AI correction rate, landing-to-verified time.
- **Early warnings:** `early_warnings` fits a trend to log catch per fisher for each BMU and species. A pair is flagged when the fitted fall over the window exceeds 30% and the slope is clearly negative (t below -3.5). On the synthetic data this catches the planted Takaungu parrotfish decline in about 28 of 30 test windows with no false alarms. Thresholds must be tuned with KMFRI on real data; alerts go to people for review.
- **Weekly BMU summary** (`analytics/summary.py`): Swahili and English message returned to each BMU.
- **Forecasting** (`analytics/forecast.py`): Phase 2 groundwork; baselines and simple models compared by rolling backtest.

## 11. Configuration

Environment variables, read by `ledger/config.py` (copy `.env.example` to `.env`):

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./ledger.db` | Database (compose sets PostgreSQL) |
| `LEDGER_MEDIA_DIR` | `./media` | Where uploaded photos, audio and pages are kept |
| `LEDGER_SEED_SYNTHETIC` | `1` | Seed about 580 synthetic records on first start |
| `LEDGER_STT_ENGINE` | `simulated` | `simulated` or `faster_whisper` |
| `LEDGER_WHISPER_MODEL` | `small` | Whisper model size or path |
| `LEDGER_EXTRACTOR` | `rules` | `rules` or `llm` |
| `LEDGER_OCR_ENGINE` | `tesseract` | `tesseract` or `vision_llm` |
| `LEDGER_SPECIES_ENGINE` | `manual` | `manual` or `vision_llm` |
| `LEDGER_LLM_BASE_URL` | `http://localhost:11434/v1` | Any OpenAI-compatible server (Ollama, vLLM) |
| `LEDGER_LLM_API_KEY` | `not-needed` | API key for that server |
| `LEDGER_LLM_MODEL` | `qwen3:8b` | Text model |
| `LEDGER_VLM_MODEL` | `qwen3-vl:8b` | Vision model |
| `LEDGER_LLM_TIMEOUT` | `120` | Seconds per model call |
| `LEDGER_API_URL` | `http://localhost:8000` | Where the dashboard finds the API |

Optional install extras in `pyproject.toml`: `dashboard`, `speech` (Whisper), `postgres`, `fishbase` (pyarrow, for `make fishbase`), `dev`.

## 12. Development workflow

```bash
make install       # pip install -e ".[dashboard,dev]"
make api           # API with reload on http://localhost:8000
make dashboard     # dashboard on http://localhost:8501
make test          # 58 tests; no GPU or model server needed
make import-county # import the county workbooks in data/county data (section 15)
make eval          # score the active engines against data/samples
make seed          # reset and reseed the synthetic data
make fishbase      # rebuild data/reference/fishbase_kenya.json (needs: pip install -e ".[fishbase]")
make docker        # docker compose up --build
```

- Lint with `ruff check ledger dashboard scripts tests`. CI (`.github/workflows/ci.yml`) runs ruff and pytest on every push.
- In Docker, code changes need a rebuild: `docker compose up -d --build api dashboard`. The database volume is kept.
- Tests use a temporary SQLite database and the default engines; LLM engines are tested against a mock OpenAI-compatible server (`tests/conftest.py`).

## 13. Status against the pilot plan

| Pilot component | Status in this repository |
|---|---|
| Pathway A: text, voice, photo intake | Built: API endpoints and Capture page. Voice uses simulated STT unless Whisper is switched on |
| Pathway B: historical logbook pages | Built: Tesseract reads printed sheets; handwriting needs the vision model |
| Schema extraction with validation | Built: rules by default, LLM optional; validation on every draft |
| Species suggestion + FishBase | Reference built (Kenyan species, photos, review-card comparison). Suggestion needs the vision model; a classifier trained on the expert-verified pilot photo set comes later |
| Human review before storage | Built: review side by side with source, corrections recorded |
| Verified store with audit trail | Built: PostgreSQL + PostGIS in Docker, audit events, media kept |
| Weekly BMU summaries, county export | Built: Swahili/English summary, CSV export |
| Offline mobile app (PWA), WhatsApp / USSD | Not built; the API is ready for them to call |
| Encrypted media, hashed IDs, role-based access | Not built; see `docs/postgres_production_schema.sql` for the production design |
| Message queue for peak landing times | Not built; requests are processed synchronously |

## 14. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Dashboard says the API is not reachable | Start the API (`make api` or `docker compose up`) and check `LEDGER_API_URL` |
| Photo drafts never suggest a species | `LEDGER_SPECIES_ENGINE=manual` (default). Choose the species on the card, or switch on the vision model |
| Voice upload fails with a message about `faster_whisper` | The simulated engine only knows the sample notes; install `.[speech]` and set `LEDGER_STT_ENGINE=faster_whisper` |
| OCR returns no rows | Tesseract is not installed, or the page is handwritten; install Tesseract or use `LEDGER_OCR_ENGINE=vision_llm` |
| No FishBase photo on the review card | `data/reference/fishbase_kenya.json` is missing or the device is offline (photos load from fishbase.se); run `make fishbase` |
| Dashboard changes not visible in Docker | Rebuild: `docker compose up -d --build api dashboard`, then refresh the browser |
| Vision model calls time out | Expected on CPU-only machines; raise `LEDGER_LLM_TIMEOUT` or use a GPU server with vLLM |

## 15. County reference data and catch returns

In November 2026 Kilifi County Fisheries shared the material in `data/county data/`: monthly catch returns for Kilifi Central BMU (January 2021 to December 2025, January–June 2022 missing), the BMU daily catch form, the Kenya Fisheries Service CAS form, the list of BMUs and landing sites, and Kilifi Central's membership (506: 418 men, 88 women). Trip-level CAS records are held by Kenya Fisheries Service and were not shared.

### Reference data built from it

| File | From | Notes |
|---|---|---|
| `species.json` | BMU catch form | 43 categories in the form's groups (`demersal`, `pelagic`, `sharks_rays_sardines`, `molluscs_echinoderms`, `crustaceans`), each with its `county_category` row label and every local spelling as an alias. **`kamba` is prawns and `kamba mawe` is lobster**, as on the form. Scientific names are our FishBase links, not the form's, which swaps queen fish and sail fish and labels kolekole with the skipjack name |
| `bmus.json` | Landing sites list | 16 BMUs in 4 sub-counties, each with `landing_sites`. Vipingo is a landing site of Kuruwitu BMU. Only the pilot BMUs (Takaungu, Kuruwitu, Kilifi Central) have collectors and zone centroids; the others are reference only |
| `gear.json`, `vessels.json` | CAS form | Gear codes (GN, BT, HL, ...), vessel types (Ngalawa, Mtumbwi, Mashua, Hori, Dau), propulsion and mesh/hook size classes |

Free-text extraction joins multi-word names (`kamba mawe`, `simu simu`, `Old Ferry`). Words that are also everyday Swahili are handled carefully: species words marked `ambiguous_words` (*una* = "you have", *kaa*, *taa*) count only when a quantity follows, and landing sites that are number or common words (*Sita* = six, *Mida*, *Vuma*) are not read from free text. A few landing-site names belong to two BMUs (Kivukoni, Vitanga Viwili); approval resolves them to the collector's BMU.

### Importing catch returns

`ledger/county_import.py` reads both workbook layouts: one sheet per calendar year with months across (2021, where `KSHS` is the value and price is derived), and one sheet per month in July–June files with a block per BMU. Columns are found by header text. In a month sheet only filled blocks are read; if the only filled block is headed with another BMU, it is taken as the workbook's BMU and noted for the county to confirm.

Rows go to the `monthly_landings` table, apart from verified records, because they are monthly totals, not landings. Each import is kept in `imports` with its issues. Re-importing a file replaces its rows. Figures are never changed; the checks only flag:

| Check | Severity | Row flag |
|---|---|---|
| Month identical to an earlier one on every row | High | `duplicate_month` |
| Every species zero or blank | Medium | `empty_month` |
| Months missing between the first and last return | Medium | – |
| Sheet grand total differs from the sum of rows | Medium | – |
| Price below 0.5 × or above 2 × the species range | Medium | `price_out_of_range` |
| Month volume over 5 × the species' 90th-percentile month and over 500 kg | Medium | `volume_outlier` |
| Value differs from kg × price | Low | – |

Run it with `make import-county`, `python scripts/import_county_workbooks.py <files or folder> [--dry-run] [--report report.md]`, the import form under **Insights → Data quality**, or `POST /landings/import`. `GET /landings/monthly` and `GET /landings/imports/latest` serve the dashboard. On the five Kilifi Central workbooks it reads 54 months and 2,322 species rows and reports 21 issues.

## 16. Basket photos (mixed catch)

At the landing the catch goes into a crate or basket. Collectors take **one photo looking down into the basket** and weigh it; there is no time to spread fish out. Only the top layer is visible, so the two inputs do different jobs:

- the **photo gives the species mix** (which species are on top and their share by body area);
- the **scale gives the total**: net kg = weighed total − empty basket.

`POST /reports/basket` (form fields `collector`, `bmu`, `gross_kg`, `tare_kg`, optional `landing_site`, file `image`) runs `Pipeline.process_basket`:

1. The species engine's `composition()` lists the visible species with counts, shares and confidence (`basket_prompt`). The prompt includes, as a hint, the species with the most landed weight at that BMU in the same calendar month of the county returns.
2. `ledger/basket.py` `split_basket()` normalises names, applies the BMU's correction factors, folds species under 10% into the county catch-all line of their group (`other pelagics`, `fulusi`), and allocates the net weight to 0.1 kg so lines add up exactly.
3. The basket is labelled `main: <species>` when one species holds ≥ 70%, otherwise `mixed`; `unidentified` when no model is running (one draft carrying the full net weight).
4. Each line becomes a draft. Split weights in mixed baskets are flagged for checking; the collector adds the price and approves, as for any draft. Records keep `source = "basket"`.

The photo, weights, raw photo shares and split are stored in the `baskets` table.

**Why calibration.** The top layer is not a fair sample: large fish ride on top, small fish (sardines, prawns) sink. Purse-seine "grab sample" studies found the same bias and corrected it with factors from fully sorted samples. On calibration days a collector photographs a basket as usual, then sorts it and weighs each species (`POST /baskets/{id}/calibration`, or the *Calibration basket* form under the result). For each species and BMU:

```
factor = Σ true share of weight / Σ share seen in the photo    (over calibration baskets with that species)
```

A factor is used once a species has 5 calibration baskets (`MIN_CALIBRATIONS`), and is clipped to 0.25–4. `GET /baskets/corrections?bmu=` returns the factors and the mean absolute error of photo shares, which is the honest accuracy figure to report.

**Limits.** Counts and sizes are only for the visible fish; the basket weight is never estimated from the photo. Zero-shot vision-language models are weak at naming fish species (FishNet++ benchmark), so names are drafts until a collector confirms them. The next step is a fish finder (YOLO segmentation) plus a classifier trained on approved basket photos; `composition()` is the interface it will implement. `data/samples/basket_photo.jpg` is a real basket photo for trying the flow.
