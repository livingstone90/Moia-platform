"""Data shapes shared by the AI pipeline, the API and the dashboard."""
from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field

EDITABLE_FIELDS = ["landing_site", "vessel", "crew", "gear", "species_local",
                   "weight_kg", "price_kes_per_kg", "date"]
REQUIRED_FOR_APPROVAL = ["landing_site", "species_local", "weight_kg", "price_kes_per_kg"]


class SourceKind(str, Enum):
    voice = "voice"
    text = "text"
    photo = "photo"
    document = "document"
    basket = "basket"
    form = "form"


class DraftRecord(BaseModel):
    """A proposed record. Nothing here is trusted until a collector approves it."""
    landing_site: str | None = None
    vessel: str | None = None
    crew: int | None = None
    gear: str | None = None
    species_local: str | None = None
    weight_kg: float | None = None
    price_kes_per_kg: float | None = None
    date: str | None = None
    row: int | None = None
    uncertain: list[str] = Field(default_factory=list)
    note: str = ""


class CheckedDraft(BaseModel):
    draft: DraftRecord
    flags: dict[str, str] = Field(default_factory=dict)


class ModelInfo(BaseModel):
    """What a processing stage is running, reported by GET /models."""
    stage: str
    engine: str
    model: str
    open_source: bool
    licence: str
    ready: bool
    detail: str = ""


# ---- API request/response bodies ---------------------------------------
class TextReport(BaseModel):
    text: str
    collector: str
    bmu: str


class DraftOut(BaseModel):
    draft_id: int
    draft: DraftRecord
    flags: dict[str, str]


class ReportResponse(BaseModel):
    report_id: int
    kind: SourceKind
    engine: str
    drafts: list[DraftOut]
    transcript: str | None = None
    ocr_text: str | None = None
    basket: dict | None = None      # basket photos: net weight, species split, label, basket_id


class CalibrationIn(BaseModel):
    """A calibration basket: after the photo, the collector sorted the basket and weighed each species."""
    sorted_kg: dict[str, float]
    by: str


class ApproveRequest(BaseModel):
    approved_by: str
    fields: dict[str, object] = Field(default_factory=dict)


class FormRecord(BaseModel):
    """Manual entry from the data-collection form."""
    collector: str
    bmu: str
    landing_site: str
    vessel: str | None = None
    crew: int | None = None
    gear: str | None = None
    species_local: str
    weight_kg: float
    price_kes_per_kg: float
    landed_at: datetime | None = None
    confirm: bool = False          # save even if validation raised flags


class RecordOut(BaseModel):
    id: int
    bmu: str
    landing_site: str
    vessel: str | None
    crew: int | None
    gear: str | None
    species_local: str
    weight_kg: float
    price_kes_per_kg: float
    source: str
    collector: str
    landed_at: datetime
    verified_at: datetime
    corrected: bool
    synthetic: bool
