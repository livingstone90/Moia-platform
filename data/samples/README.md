# Sample inputs (synthetic)

| File | Used for | Answer key |
|---|---|---|
| `voice_notes.json` + `audio/v1-3.wav` | Voice upload with the simulated speech engine (the WAVs are placeholder tones; the transcript is looked up by file name) | `expected` in the JSON |
| `text_messages.json` | Text upload examples (Swahili/English) | `expected` in the JSON |
| `catch_sheet_printed.png` | OCR with Tesseract | `catch_sheet_printed_truth.json` |
| `log_page_handwritten.png` | OCR with the vision LLM | `log_page_handwritten_truth.json` |

Regenerate the sheet and audio with `python scripts/make_sample_assets.py`.
