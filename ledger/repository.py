"""All database reads and writes. The API and scripts go through here."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import reference
from .basket import correction_factors
from .db import AuditEvent, Basket, BasketCalibration, Draft, Import, MonthlyLanding, Record, Report, utcnow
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
    report = s.get(Report, d.report_id)
    bmu = reference.bmu_for_site(final["landing_site"], prefer=report.bmu)
    if not bmu:
        raise ApprovalError("Unknown landing site")
    landed = _aware(report.created_at)
    if final.get("date"):
        for fmt in ("%d/%m/%y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                landed = datetime.strptime(str(final["date"]), fmt).replace(hour=9, tzinfo=timezone.utc)
                break
            except ValueError:
                continue
    corrections = {k: {"from": d.data.get(k), "to": v} for k, v in fields.items() if str(d.data.get(k)) != str(v)}
    rec = Record(draft_id=d.id, bmu=bmu["id"], landing_site=reference.canonical_site(final["landing_site"]), vessel=final.get("vessel"),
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


def add_form_record(s: Session, data: dict, collector: str, bmu: str | None = None) -> Record:
    b = reference.bmu_for_site(data["landing_site"], prefer=bmu)
    now = utcnow()
    rec = Record(bmu=b["id"], landing_site=reference.canonical_site(data["landing_site"]), vessel=data.get("vessel"), crew=data.get("crew"),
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


def store_import(s: Session, result, imported_by: str) -> Import:
    """Save an import of county workbooks. Re-importing a file replaces its earlier rows (per BMU and file)."""
    rows = result.rows()
    for bmu, f in {(r["bmu"], r["source_file"]) for r in rows}:
        s.query(MonthlyLanding).filter(MonthlyLanding.bmu == bmu, MonthlyLanding.source_file == f).delete()
    imp = Import(files=sorted({r["source_file"] for r in rows}), imported_by=imported_by, months=len(result.months),
                 rows=len(rows), issues=result.issues, notes=result.notes)
    s.add(imp)
    s.flush()
    s.add_all(MonthlyLanding(bmu=r["bmu"], year=r["year"], month=r["month"], species_local=r["species_local"],
                             county_category=r["county_category"], weight_kg=r["kg"], price_kes_per_kg=r["price_kes_per_kg"],
                             value_kes=r["value_kes"], flags=r["flags"], source_file=r["source_file"],
                             source_sheet=r["source_sheet"], import_id=imp.id) for r in rows)
    audit(s, "import", imp.id, "imported", {"by": imported_by, "files": imp.files, "rows": imp.rows, "issues": len(imp.issues)})
    return imp


def monthly_landings(s: Session, bmu: str | None = None, species: str | None = None, include_flagged: bool = True) -> list[dict]:
    q = select(MonthlyLanding)
    if bmu:
        q = q.where(MonthlyLanding.bmu == bmu)
    if species:
        q = q.where(MonthlyLanding.species_local == species)
    rows = s.scalars(q.order_by(MonthlyLanding.year, MonthlyLanding.month, MonthlyLanding.id))
    return [{"bmu": r.bmu, "year": r.year, "month": r.month, "period": f"{r.year}-{r.month:02d}", "species_local": r.species_local,
             "county_category": r.county_category, "weight_kg": r.weight_kg, "price_kes_per_kg": r.price_kes_per_kg,
             "value_kes": r.value_kes, "flags": r.flags or [], "source_file": r.source_file, "source_sheet": r.source_sheet}
            for r in rows if include_flagged or not r.flags]


def latest_import(s: Session) -> Import | None:
    return s.scalars(select(Import).order_by(Import.id.desc()).limit(1)).first()


# ---- Basket photos ---------------------------------------------------------
def add_basket(s: Session, report: Report, landing_site: str | None, basket: dict) -> Basket:
    b = Basket(report_id=report.id, bmu=report.bmu, landing_site=landing_site, gross_kg=basket["gross_kg"],
               tare_kg=basket["tare_kg"], net_kg=basket["net_kg"], label=basket["label"],
               estimated=basket.get("estimated") or {}, split=basket)
    s.add(b)
    s.flush()
    audit(s, "basket", b.id, "estimated", {"report": report.id, "label": b.label, "net_kg": b.net_kg})
    return b


def add_calibration(s: Session, basket_id: int, sorted_kg: dict[str, float], by: str) -> BasketCalibration:
    b = s.get(Basket, basket_id)
    if not b:
        raise LookupError("Basket not found")
    if s.scalar(select(BasketCalibration).where(BasketCalibration.basket_id == basket_id)):
        raise ApprovalError("This basket already has a calibration")
    clean = {}
    for name, kg in sorted_kg.items():
        key = reference.normalise_species(name)
        if not key:
            raise ApprovalError(f"Unknown species: {name}")
        if kg is None or float(kg) < 0:
            raise ApprovalError(f"Weight for {name} must be 0 or more")
        clean[key] = clean.get(key, 0.0) + float(kg)
    total = sum(clean.values())
    if total <= 0:
        raise ApprovalError("Enter the sorted weight of at least one species")
    c = BasketCalibration(basket_id=b.id, bmu=b.bmu, sorted_kg=clean, by=by)
    s.add(c)
    s.flush()
    audit(s, "basket", b.id, "calibrated", {"by": by, "sorted_total_kg": round(total, 2), "weighed_net_kg": b.net_kg})
    return c


def calibrations(s: Session, bmu: str | None = None) -> list[dict]:
    q = select(BasketCalibration, Basket).join(Basket, Basket.id == BasketCalibration.basket_id)
    if bmu:
        q = q.where(BasketCalibration.bmu == bmu)
    return [{"basket_id": b.id, "bmu": c.bmu, "estimated": b.estimated, "sorted_kg": c.sorted_kg, "net_kg": b.net_kg,
             "label": b.label, "by": c.by, "at": _aware(c.created_at).isoformat()} for c, b in s.execute(q.order_by(BasketCalibration.id))]


def basket_corrections(s: Session, bmu: str) -> dict[str, dict]:
    return correction_factors(calibrations(s, bmu))


def likely_species(s: Session, bmu: str, month: int, top: int = 6) -> list[str]:
    """Species with the most landed weight at this BMU in this calendar month, from the county returns (a hint for the model)."""
    q = (select(MonthlyLanding.species_local, func.sum(MonthlyLanding.weight_kg))
         .where(MonthlyLanding.bmu == bmu, MonthlyLanding.month == month, MonthlyLanding.weight_kg > 0)
         .group_by(MonthlyLanding.species_local).order_by(func.sum(MonthlyLanding.weight_kg).desc()).limit(top))
    return [sp for sp, _ in s.execute(q)]


def list_baskets(s: Session, bmu: str | None = None, limit: int = 50) -> list[dict]:
    q = select(Basket)
    if bmu:
        q = q.where(Basket.bmu == bmu)
    done = set(s.scalars(select(BasketCalibration.basket_id)))
    return [{"basket_id": b.id, "report_id": b.report_id, "bmu": b.bmu, "landing_site": b.landing_site, "net_kg": b.net_kg,
             "label": b.label, "estimated": b.estimated, "calibrated": b.id in done, "created_at": _aware(b.created_at).isoformat()}
            for b in s.scalars(q.order_by(Basket.id.desc()).limit(limit))]
