"""Verified records: manual entry from the data-collection form, listing, audit trail, export."""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from .. import reference
from .. import repository as repo
from ..schemas import DraftRecord, FormRecord
from ..validation import validate
from .deps import check_bmu, get_session

router = APIRouter(tags=["records"])


@router.post("/records", summary="Save a record from the data-collection form")
def create_record(body: FormRecord, s: Session = Depends(get_session)):
    """Runs the same validation as AI drafts. If anything is flagged and `confirm` is false,
    nothing is saved and the flags are returned so the collector can check them."""
    check_bmu(body.bmu)
    if reference.bmu_for_site(body.landing_site, prefer=body.bmu) is None:
        raise HTTPException(422, "Unknown landing site")
    checked = validate(DraftRecord(**body.model_dump(include={"landing_site", "vessel", "crew", "gear", "species_local",
                                                              "weight_kg", "price_kes_per_kg"})))
    if checked.flags and not body.confirm:
        return {"saved": False, "flags": checked.flags}
    rec = repo.add_form_record(s, checked.draft.model_dump() | {"landed_at": body.landed_at}, body.collector, body.bmu)
    return {"saved": True, "record_id": rec.id, "flags": checked.flags}


@router.get("/records", summary="List verified records")
def list_records(bmu: str | None = None, source: str | None = None, include_synthetic: bool = True,
                 limit: int = 500, s: Session = Depends(get_session)):
    return [repo.record_dict(r) for r in repo.list_records(s, bmu, source, include_synthetic, limit)]


@router.get("/records/{record_id}", summary="One record with its source, AI draft and audit trail")
def get_record(record_id: int, s: Session = Depends(get_session)):
    r = repo.record_with_audit(s, record_id)
    if not r:
        raise HTTPException(404, "Record not found")
    return r


@router.get("/export.csv", response_class=PlainTextResponse, summary="CSV export for the county")
def export_csv(include_synthetic: bool = True, s: Session = Depends(get_session)):
    rows = [repo.record_dict(r) for r in repo.list_records(s, include_synthetic=include_synthetic)]
    buf = io.StringIO()
    cols = ["landed_at", "bmu", "landing_site", "collector", "vessel", "crew", "gear", "species_local",
            "weight_kg", "price_kes_per_kg", "source", "corrected", "synthetic", "verified_at"]
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()
