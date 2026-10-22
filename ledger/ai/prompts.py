"""Prompts sent to the open-source LLM / vision-language model. Versioned so results can be compared."""
from __future__ import annotations

from .. import reference

PROMPT_VERSION = "2026-10-v2"

RECORD_SCHEMA = (
    '{"records":[{"landing_site":string|null,"vessel":string|null,"crew":number|null,'
    '"gear":string|null,"species_local":string|null,"weight_kg":number|null,'
    '"price_kes_per_kg":number|null,"date":string|null,"row":number|null,'
    '"uncertain":[field names you are unsure about],"note":string}]}'
)


def _sites() -> str:
    return ", ".join(b["landing_site"] for b in reference.bmus().values())


def text_prompt(report: str) -> str:
    return f"""You extract fish landing records for Beach Management Units (BMUs) in Kilifi, Kenya, from collector reports written or spoken in Swahili, English or a mix.
Landing sites: {_sites()}.
Species glossary (use the Swahili key for species_local): {reference.glossary_text()}. Map English names to the Swahili key.
Gear values: handline (mshipi), gillnet (nyavu), basket trap (dema/malema), speargun (bunduki), ring net.
Convert Swahili number words to numbers (e.g. "kilo nne na nusu" = 4.5, "mia tatu" = 300, "mia tatu sitini" = 360, "wavuvi watatu" = 3 crew).
One record per species. Use null for anything not stated and list guessed fields in "uncertain".
Return ONLY JSON matching: {RECORD_SCHEMA}

Report:
\"\"\"{report}\"\"\""""


def document_prompt() -> str:
    return f"""The image is a catch record sheet or a photographed page of a handwritten BMU logbook from Kilifi, Kenya.
Typical columns: Date, Landing site, Boat, Crew, Gear, Species (catch), Weight (kg), Price per kg (KES).
Extract every row. When a cell lists several species (e.g. "Tafi 12 / Pono 6") create one record per species, matching prices in order.
Species glossary (use the Swahili key for species_local): {reference.glossary_text()}.
Use null for anything unreadable and list it in "uncertain". Put the 1-based row number in "row" and the date as written in "date".
Return ONLY JSON matching: {RECORD_SCHEMA}"""


def species_prompt() -> str:
    return f"""This is a photo of a fish catch at a Kenyan landing site. Suggest the most likely species using this glossary (Swahili key): {reference.glossary_text()}.
Do not estimate weight or price. Return ONLY JSON: {{"species_local":string|null,"confidence":number 0-1,"count":number|null,"note":string}}."""
