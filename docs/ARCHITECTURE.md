# Architecture

```mermaid
flowchart LR
    subgraph Capture["Dashboard (Streamlit)"]
        U1[Catch photo]
        U2[Document for OCR]
        U3[Audio note]
        U4[Text message]
        F[Data collection form]
    end
    subgraph API["FastAPI backend"]
        STT[Speech-to-text<br/>Whisper / simulated]
        OCR[OCR<br/>Tesseract / Qwen3-VL]
        EXT[Extraction<br/>rules / Qwen3]
        SP[Species suggestion<br/>manual / Qwen3-VL]
        VAL[Validation rules]
        Q[(Drafts<br/>pending review)]
        DB[(Records + audit trail<br/>SQLite / PostgreSQL)]
        AN[Analytics<br/>metrics, early warnings,<br/>summaries, backtests]
    end
    U3 --> STT --> EXT
    U4 --> EXT
    U2 --> OCR --> VAL
    U1 --> SP --> VAL
    EXT --> VAL --> Q
    Q -- collector approves --> DB
    F -- validation, then save --> DB
    DB --> AN --> D[Dashboard charts,<br/>weekly BMU summary,<br/>CSV export]
```

## Principles

1. **Nothing is stored without a person.** Every AI output is a draft. A collector approves it, and corrections are recorded.
2. **Every stage has a model you can swap.** `ledger/ai/registry.py` picks the engine for each stage from environment variables. Defaults need no GPU and no downloads; open-source AI models switch on with one variable each.
3. **Field work never stops.** If an AI model is unreachable, text falls back to rules, and photos and documents open as empty drafts for manual entry.
4. **Full traceability.** Each report keeps its raw input and the engine that processed it; each record links to its draft, its corrections and an audit trail.

## Code map

| Path | Responsibility |
|---|---|
| `ledger/api/` | HTTP endpoints (capture, review, records, analytics, models) |
| `ledger/pipeline.py` | Runs the stages in order, handles fallbacks |
| `ledger/ai/` | The processing models: `stt.py`, `ocr.py`, `extractor.py`, `species.py`, `rules.py`, `document_parser.py`, `llm_client.py`, `prompts.py`, `registry.py` |
| `ledger/validation.py` | Rules that flag fields for the collector |
| `ledger/repository.py`, `ledger/db.py` | Database tables and all reads/writes |
| `ledger/analytics/` | Dashboard metrics, early warnings, weekly summaries, forecasting backtests |
| `ledger/synthetic.py` | Synthetic landing history |
| `dashboard/` | Streamlit app (talks to the API only) |

## Data model

`reports` (raw input + engine) → `drafts` (proposal + flags, pending/approved/discarded) → `records` (verified landings) and `audit_events` (every step). For production PostGIS details (hashed phone numbers, restricted fishing points, an aggregated view for partners) see `docs/postgres_production_schema.sql`.

## Early warnings

`analytics/metrics.py::early_warnings` fits a trend to log catch per fisher for each BMU and species. A pair is flagged when the fitted fall over the window exceeds 30% and the slope is clearly negative (t below -3.5). On the synthetic data this catches the planted Takaungu parrotfish decline in about 28 of 30 test windows with no false alarms. Thresholds must be tuned with KMFRI on real data; alerts go to people for review, never straight to action.
