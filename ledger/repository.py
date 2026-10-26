"""All database reads and writes. The API and scripts go through here."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import reference
from .db import AuditEvent, Draft, Record, Report, utcnow
from .schemas import EDITABLE_FIELDS, REQUIRED_FOR_APPROVAL, CheckedDraft


class ApprovalError(ValueError):
    pass


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def audit(s: Session, entity: str, entity_id: int, event: str, detail: dict | None = None):
    s.add(AuditEvent(entity=entity, entity_id=entity_id, event=event, detail=detail or {}))


def add_report(s: Session, kind: str, collector: str, bmu: str, *, text: str | None = None,
               media_path: str | None = None, engine: str | None = None) -> Report:
    r = Report(kind=kind, collector=collector, bmu=bmu, text=text, media_path=media_path, engine=engine)
    s.add(r)
    s.flush()
    audit(s, "report", r.id, "captured", {"kind": kind, "collector": collector, "engine": engine})
    return r


def add_drafts(s: Session, report: Report, checked: list[CheckedDraft]) -> list[Draft]:
    out = []
    for c in checked:
        d = Draft(report_id=report.id, data=c.draft.model_dump(), flags=c.flags)
        s.add(d)
        s.flush()
        audit(s, "draft", d.id, "drafted", {"flags": c.flags, "engine": report.engine})
        out.append(d)
    return out


def pending_drafts(s: Session, bmu: str | None = None) -> list[tuple[Draft, Report]]:
    q = select(Draft, Report).join(Report, Report.id == Draft.report_id).where(Draft.status == "pending")
    if bmu:
        q = q.where(Report.bmu == bmu)
    return list(s.execute(q.order_by(Draft.id.desc())).all())


def approve_draft(s: Session, draft_id: int, approved_by: str, fields: dict) -> Record:
    d = s.get(Draft, draft_id)
    if not d:
        raise LookupError("Draft not found")
    if d.status != "pending":
        raise ApprovalError(f"Draft already {d.status}")
    unknown = set(fields) - set(EDITABLE_FIELDS)
    if unknown:
        raise ApprovalError(f"Unknown fields: {sorted(unknown)}")
    final = {k: d.data.get(k) for k in EDITABLE_FIELDS} | fields
    final["species_local"] = reference.normalise_species(final.get("species_local")) or final.get("species_local")
    final["gear"] = reference.normalise_gear(final.get("gear")) or final.get("gear")
    missing = [k for k in REQUIRED_FOR_APPROVAL if final.get(k) in (None, "")]
    if missing:
        raise ApprovalError(f"Fill in before approving: {missing}")
    bmu = reference.bmu_for_site(final["landing_site"])
    if not bmu:
        raise ApprovalError("Unknown landing site")
    report = s.get(Report, d.report_id)
    landed = _aware(report.created_at)
    if final.get("date"):
        for fmt in ("%d/%m/%y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                landed = datetime.strptime(str(final["date"]), fmt).replace(hour=9, tzinfo=timezone.utc)
                break
            except ValueError:
                continue
    corrections = {k: {"from": d.data.get(k), "to": v} for k, v in fields.items() if str(d.data.get(k)) != str(v)}
    rec = Record(draft_id=d.id, bmu=bmu["id"], landing_site=bmu["landing_site"], vessel=final.get("vessel"),
                 crew=int(final["crew"]) if final.get("crew") not in (None, "") else None, gear=final.get("gear"),
                 species_local=final["species_local"], weight_kg=float(final["weight_kg"]),
                 price_kes_per_kg=float(final["price_kes_per_kg"]), source=report.kind, collector=approved_by,
                 landed_at=landed, verified_at=utcnow(), corrected=bool(corrections), corrections=corrections, synthetic=False)
    s.add(rec)
    d.status = "approved"
    s.flush()
    audit(s, "draft", d.id, "approved", {"by": approved_by})
    audit(s, "record", rec.id, "stored", {"by": approved_by, "corrections": corrections})
    return rec


def discard_draft(s: Session, draft_id: int, by: str):
    d = s.get(Draft, draft_id)
    if not d:
        raise LookupError("Draft not found")
    d.status = "discarded"
    audit(s, "draft", d.id, "discarded", {"by": by})


def add_form_record(s: Session, data: dict, collector: str) -> Record:
    bmu = reference.bmu_for_site(data["landing_site"])
    now = utcnow()
    rec = Record(bmu=bmu["id"], landing_site=bmu["landing_site"], vessel=data.get("vessel"), crew=data.get("crew"),
                 gear=data.get("gear"), species_local=data["species_local"], weight_kg=float(data["weight_kg"]),
                 price_kes_per_kg=float(data["price_kes_per_kg"]), source="form", collector=collector,
                 landed_at=_aware(data.get("landed_at") or now), verified_at=now, corrected=False, synthetic=False)
    s.add(rec)
    s.flush()
    audit(s, "record", rec.id, "stored", {"by": collector, "via": "form"})
    return rec


def bulk_insert(s: Session, rows: list[dict]):
    s.add_all(Record(**r) for r in rows)


def count_records(s: Session, synthetic: bool | None = None) -> int:
    q = select(func.count(Record.id))
    if synthetic is not None:
        q = q.where(Record.synthetic == synthetic)
    return s.scalar(q) or 0


def list_records(s: Session, bmu: str | None = None, source: str | None = None, include_synthetic: bool = True,
                 limit: int | None = None) -> list[Record]:
    q = select(Record)
    if bmu:
        q = q.where(Record.bmu == bmu)
    if source:
        q = q.where(Record.source == source)
    if not include_synthetic:
        q = q.where(Record.synthetic.is_(False))
    q = q.order_by(Record.landed_at.desc())
    if limit:
        q = q.limit(limit)
    return list(s.scalars(q))


def record_dict(r: Record) -> dict:
    return {"id": r.id, "bmu": r.bmu, "landing_site": r.landing_site, "vessel": r.vessel, "crew": r.crew, "gear": r.gear,
            "species_local": r.species_local, "weight_kg": r.weight_kg, "price_kes_per_kg": r.price_kes_per_kg,
            "source": r.source, "collector": r.collector, "landed_at": _aware(r.landed_at).isoformat(),
            "verified_at": _aware(r.verified_at).isoformat(), "corrected": bool(r.corrected), "synthetic": bool(r.synthetic)}


def record_with_audit(s: Session, record_id: int) -> dict | None:
    r = s.get(Record, record_id)
    if not r:
        return None
    out = record_dict(r) | {"corrections": r.corrections}
    events = [e for e in s.scalars(select(AuditEvent).order_by(AuditEvent.at, AuditEvent.id))
              if (e.entity == "record" and e.entity_id == r.id) or (e.entity == "draft" and r.draft_id and e.entity_id == r.draft_id)]
    if r.draft_id:
        d = s.get(Draft, r.draft_id)
        rep = s.get(Report, d.report_id)
        out["draft"] = d.data
        out["source_report"] = {"id": rep.id, "kind": rep.kind, "text": rep.text, "engine": rep.engine, "media_path": rep.media_path}
    out["audit"] = [{"event": e.event, "entity": e.entity, "detail": e.detail, "at": _aware(e.at).isoformat()} for e in events]
    return out
