"""County catch returns: import the BMU monthly workbooks, list the monthly totals and the data-quality report."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import county_import
from .. import repository as repo
from .deps import check_bmu, get_session
from .routes_reports import MAX_UPLOAD

router = APIRouter(tags=["county returns"])


@router.post("/landings/import", summary="Import county catch-return workbooks (.xlsx)")
async def import_returns(files: list[UploadFile] = File(...), imported_by: str = Form(...), bmu: str | None = Form(None),
                         dry_run: bool = Form(False), s: Session = Depends(get_session)):
    """Reads every BMU-month in the workbooks, runs the data-quality checks and, unless `dry_run`, stores the rows.
    Re-importing a file replaces its earlier rows. Figures are never changed: checks only flag."""
    if bmu:
        check_bmu(bmu)
    sources = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_UPLOAD:
            raise HTTPException(413, f"{f.filename} is larger than 15 MB")
        if not (f.filename or "").lower().endswith(".xlsx"):
            raise HTTPException(422, f"{f.filename}: only .xlsx workbooks can be imported")
        sources.append((f.filename, data))
    try:
        res = county_import.import_workbooks(sources, default_bmu=bmu)
    except Exception as exc:   # a damaged or unexpected workbook should not take the API down
        raise HTTPException(422, f"Could not read the workbook: {exc}")
    if not res.months:
        raise HTTPException(422, "No BMU monthly returns found. " + " ".join(res.notes))
    imp = None if dry_run else repo.store_import(s, res, imported_by)
    return {"import_id": imp.id if imp else None, "stored": not dry_run, "months": len(res.months), "rows": len(res.rows()),
            "issues": res.issues, "notes": res.notes, "report_markdown": county_import.report_markdown(res)}


@router.get("/landings/monthly", summary="Monthly totals per species from the county returns")
def monthly(bmu: str | None = None, species: str | None = None, include_flagged: bool = True, s: Session = Depends(get_session)):
    return repo.monthly_landings(s, bmu, species, include_flagged)


@router.get("/landings/imports/latest", summary="The latest import and its data-quality issues")
def latest(s: Session = Depends(get_session)):
    imp = repo.latest_import(s)
    if not imp:
        raise HTTPException(404, "Nothing imported yet")
    return {"id": imp.id, "files": imp.files, "imported_by": imp.imported_by, "months": imp.months, "rows": imp.rows,
            "issues": imp.issues, "notes": imp.notes, "created_at": imp.created_at}
