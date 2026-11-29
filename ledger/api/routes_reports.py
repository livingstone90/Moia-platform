"""Capture endpoints. Each returns draft records with validation flags for the collector to review."""
from __future__ import annotations

import mimetypes
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from .. import reference
from .. import repository as repo
from ..basket import net_weight
from ..db import Report
from ..pipeline import PipelineResult
from ..schemas import ApproveRequest, DraftOut, DraftRecord, ReportResponse, SourceKind, TextReport
from .deps import check_bmu, get_session

router = APIRouter(tags=["capture and review"])
MAX_UPLOAD = 15 * 1024 * 1024


def _save_media(request: Request, data: bytes, name: str) -> str:
    d = Path(request.app.state.settings.media_dir)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{Path(name or 'upload').name}"
    p.write_bytes(data)
    return str(p)


async def _read(f: UploadFile) -> bytes:
    data = await f.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File larger than 15 MB")
    if not data:
        raise HTTPException(422, "Empty file")
    return data


def _respond(s: Session, kind: SourceKind, collector: str, bmu: str, res: PipelineResult, *, text=None, media=None) -> ReportResponse:
    rep = repo.add_report(s, kind.value, collector, bmu, text=text, media_path=media, engine=res.engine)
    drafts = repo.add_drafts(s, rep, res.drafts)
    return ReportResponse(report_id=rep.id, kind=kind, engine=res.engine, transcript=res.transcript, ocr_text=res.ocr_text, basket=res.basket,
                          drafts=[DraftOut(draft_id=d.id, draft=c.draft, flags=c.flags) for d, c in zip(drafts, res.drafts)])


@router.post("/reports/text", response_model=ReportResponse, summary="Text message -> draft records")
def report_text(body: TextReport, request: Request, s: Session = Depends(get_session)):
    check_bmu(body.bmu)
    res = request.app.state.pipeline.process_text(body.text)
    return _respond(s, SourceKind.text, body.collector, body.bmu, res, text=body.text)


@router.post("/reports/voice", response_model=ReportResponse, summary="Voice note -> transcript -> draft records")
async def report_voice(request: Request, collector: str = Form(...), bmu: str = Form(...),
                       audio: UploadFile = File(...), s: Session = Depends(get_session)):
    check_bmu(bmu)
    data = await _read(audio)
    try:
        res = request.app.state.pipeline.process_voice(data, audio.filename or "note.wav")
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    return _respond(s, SourceKind.voice, collector, bmu, res, text=res.transcript, media=_save_media(request, data, audio.filename))


@router.post("/reports/photo", response_model=ReportResponse, summary="Catch photo -> species suggestion")
async def report_photo(request: Request, collector: str = Form(...), bmu: str = Form(...),
                       image: UploadFile = File(...), s: Session = Depends(get_session)):
    check_bmu(bmu)
    data = await _read(image)
    res = request.app.state.pipeline.process_photo(data, image.content_type or "image/jpeg", reference.bmus()[bmu]["landing_site"])
    return _respond(s, SourceKind.photo, collector, bmu, res, media=_save_media(request, data, image.filename))


@router.post("/reports/basket", response_model=ReportResponse,
             summary="Photo of a basket + its weight -> weight per species (top layer gives the mix, the scale gives the total)")
async def report_basket(request: Request, collector: str = Form(...), bmu: str = Form(...), gross_kg: float = Form(...),
                        tare_kg: float = Form(0.0), landing_site: str | None = Form(None),
                        image: UploadFile = File(...), s: Session = Depends(get_session)):
    check_bmu(bmu)
    site = reference.canonical_site(landing_site) if landing_site else reference.bmus()[bmu]["landing_site"]
    if not site:
        raise HTTPException(422, f"Unknown landing site: {landing_site}")
    try:
        net_weight(gross_kg, tare_kg)
    except ValueError as exc:
        raise HTTPException(422, str(exc))
    data = await _read(image)
    factors = {k: v["factor"] for k, v in repo.basket_corrections(s, bmu).items() if v["ready"]}
    likely = repo.likely_species(s, bmu, datetime.now().month)
    res = request.app.state.pipeline.process_basket(data, image.content_type or "image/jpeg", site, gross_kg, tare_kg,
                                                    corrections=factors, likely=likely)
    out = _respond(s, SourceKind.basket, collector, bmu, res, media=_save_media(request, data, image.filename))
    b = repo.add_basket(s, s.get(Report, out.report_id), site, res.basket)
    out.basket = res.basket | {"basket_id": b.id, "likely_species": likely}
    return out


@router.post("/reports/document", response_model=ReportResponse, summary="Catch sheet / logbook page -> OCR -> draft rows")
async def report_document(request: Request, collector: str = Form(...), bmu: str = Form(...),
                          image: UploadFile = File(...), s: Session = Depends(get_session)):
    check_bmu(bmu)
    data = await _read(image)
    res = request.app.state.pipeline.process_document(data, image.content_type or "image/png")
    return _respond(s, SourceKind.document, collector, bmu, res, text=res.ocr_text, media=_save_media(request, data, image.filename))


@router.get("/reports/{report_id}/media", summary="Original photo, audio or page of a report, for side-by-side review")
def report_media(report_id: int, request: Request, s: Session = Depends(get_session)):
    rep = s.get(Report, report_id)
    if not rep or not rep.media_path:
        raise HTTPException(404, "No media for this report")
    path = Path(rep.media_path).resolve()
    if not path.is_relative_to(Path(request.app.state.settings.media_dir).resolve()) or not path.is_file():
        raise HTTPException(404, "Media file not found")
    return FileResponse(path, media_type=mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@router.get("/drafts/pending", summary="Drafts waiting for collector review")
def pending(bmu: str | None = None, s: Session = Depends(get_session)):
    return [{"draft_id": d.id, "report_id": r.id, "kind": r.kind, "collector": r.collector, "bmu": r.bmu,
             "engine": r.engine, "source_text": r.text, "has_media": bool(r.media_path), "draft": DraftRecord(**d.data),
             "flags": d.flags, "created_at": r.created_at} for d, r in repo.pending_drafts(s, bmu)]


@router.post("/drafts/{draft_id}/approve", summary="Collector approves a draft (with corrections)")
def approve(draft_id: int, body: ApproveRequest, s: Session = Depends(get_session)):
    try:
        rec = repo.approve_draft(s, draft_id, body.approved_by, body.fields)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except repo.ApprovalError as exc:
        raise HTTPException(422, str(exc))
    return {"record_id": rec.id, "corrected": rec.corrected, "corrections": rec.corrections}


@router.post("/drafts/{draft_id}/discard")
def discard(draft_id: int, by: str = Form(...), s: Session = Depends(get_session)):
    try:
        repo.discard_draft(s, draft_id, by)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    return {"ok": True}
