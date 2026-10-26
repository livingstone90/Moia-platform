# API reference

Interactive docs with try-it-out: **http://localhost:8000/docs** (OpenAPI JSON at `/openapi.json`).

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness |
| GET | `/models` | Engine, model, licence and readiness for each processing stage |
| GET | `/reference` | Species glossary, gear, BMUs, FishBase reference species per glossary key |
| GET | `/reference/fishbase/{key}` | Every Kenyan FishBase / SeaLifeBase species in a glossary group |
| POST | `/reports/text` | JSON `{text, collector, bmu}` → draft records |
| POST | `/reports/voice` | multipart `collector, bmu, audio` → transcript + drafts |
| POST | `/reports/photo` | multipart `collector, bmu, image` → species suggestion draft |
| POST | `/reports/document` | multipart `collector, bmu, image` → OCR text + one draft per row |
| GET | `/reports/{id}/media` | Original photo, audio or page of a report (for side-by-side review) |
| GET | `/drafts/pending?bmu=` | Review queue |
| POST | `/drafts/{id}/approve` | JSON `{approved_by, fields}`; `fields` holds corrections only |
| POST | `/drafts/{id}/discard` | form `by` |
| POST | `/records` | Data-collection form; returns flags and saves only when clean or `confirm: true` |
| GET | `/records?bmu=&source=&include_synthetic=&limit=` | Verified records |
| GET | `/records/{id}` | Record + source + AI draft + corrections + audit trail |
| GET | `/export.csv` | County export |
| GET | `/dashboard?weeks=&include_synthetic=` | KPIs, weekly series, early warnings |
| GET | `/summary/{bmu}` | Weekly BMU message (Swahili + English) |
| GET | `/forecast/backtest?bmu=&species=` | Baselines vs simple models (Phase 2 groundwork) |

## Examples

```bash
curl -X POST localhost:8000/reports/text -H "content-type: application/json" \
  -d '{"text":"Takaungu leo: Furaha, wavuvi 2, bunduki. Pono kilo 4, bei 900","collector":"Fatuma Juma","bmu":"takaungu"}'
# -> draft with "price_kes_per_kg": "Outside usual range (220-300)"

curl -X POST localhost:8000/drafts/1/approve -H "content-type: application/json" \
  -d '{"approved_by":"Fatuma Juma","fields":{"price_kes_per_kg":240}}'

curl -X POST localhost:8000/reports/document -F collector="Fatuma Juma" -F bmu=takaungu \
  -F "image=@data/samples/catch_sheet_printed.png"

curl -X POST localhost:8000/reports/voice -F collector="Fatuma Juma" -F bmu=takaungu \
  -F "audio=@data/samples/audio/v3.wav"
```
