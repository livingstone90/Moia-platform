"""Database tables (SQLAlchemy 2.0). SQLite locally, PostgreSQL in docker-compose / production."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Report(Base):
    """Raw input exactly as captured, kept for the audit trail."""
    __tablename__ = "reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    text: Mapped[str | None] = mapped_column(Text)              # message, transcript or OCR text
    media_path: Mapped[str | None] = mapped_column(String(500))
    collector: Mapped[str] = mapped_column(String(120))
    bmu: Mapped[str] = mapped_column(String(40))
    engine: Mapped[str | None] = mapped_column(String(120))     # which model(s) processed it
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Draft(Base):
    """AI or rule-based proposal, pending collector review."""
    __tablename__ = "drafts"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id"))
    data: Mapped[dict] = mapped_column(JSON)
    flags: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="pending")   # pending | approved | discarded
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Record(Base):
    """A verified landing. Only collector-approved data lives here."""
    __tablename__ = "records"
    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[int | None] = mapped_column(ForeignKey("drafts.id"))
    bmu: Mapped[str] = mapped_column(String(40), index=True)
    landing_site: Mapped[str] = mapped_column(String(80))
    vessel: Mapped[str | None] = mapped_column(String(80))
    crew: Mapped[int | None] = mapped_column(Integer)
    gear: Mapped[str | None] = mapped_column(String(40))
    species_local: Mapped[str] = mapped_column(String(40), index=True)
    weight_kg: Mapped[float] = mapped_column(Float)
    price_kes_per_kg: Mapped[float] = mapped_column(Float)
    source: Mapped[str] = mapped_column(String(16))
    collector: Mapped[str] = mapped_column(String(120))
    landed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    corrections: Mapped[dict | None] = mapped_column(JSON)
    synthetic: Mapped[bool] = mapped_column(Boolean, default=False)


class MonthlyLanding(Base):
    """A BMU's monthly total for one species, imported from the county's catch returns (not individual landings)."""
    __tablename__ = "monthly_landings"
    id: Mapped[int] = mapped_column(primary_key=True)
    bmu: Mapped[str] = mapped_column(String(40), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)
    species_local: Mapped[str] = mapped_column(String(40), index=True)
    county_category: Mapped[str] = mapped_column(String(80))       # row label as written in the workbook
    weight_kg: Mapped[float | None] = mapped_column(Float)
    price_kes_per_kg: Mapped[float | None] = mapped_column(Float)
    value_kes: Mapped[float | None] = mapped_column(Float)
    flags: Mapped[list] = mapped_column(JSON, default=list)       # data-quality checks this row failed
    source_file: Mapped[str] = mapped_column(String(200))
    source_sheet: Mapped[str] = mapped_column(String(80))
    import_id: Mapped[int] = mapped_column(ForeignKey("imports.id"))


class Import(Base):
    """One import of county workbooks, with the data-quality report sent back to the county."""
    __tablename__ = "imports"
    id: Mapped[int] = mapped_column(primary_key=True)
    files: Mapped[list] = mapped_column(JSON)
    imported_by: Mapped[str] = mapped_column(String(120))
    months: Mapped[int] = mapped_column(Integer)
    rows: Mapped[int] = mapped_column(Integer)
    issues: Mapped[list] = mapped_column(JSON)
    notes: Mapped[list] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Basket(Base):
    """A basket photo with its weighed total and the species split worked out from the photo."""
    __tablename__ = "baskets"
    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id"), index=True)
    bmu: Mapped[str] = mapped_column(String(40), index=True)
    landing_site: Mapped[str | None] = mapped_column(String(80))
    gross_kg: Mapped[float] = mapped_column(Float)
    tare_kg: Mapped[float] = mapped_column(Float, default=0.0)
    net_kg: Mapped[float] = mapped_column(Float)
    label: Mapped[str] = mapped_column(String(80))
    estimated: Mapped[dict] = mapped_column(JSON)        # species -> share seen in the photo, before correction
    split: Mapped[dict] = mapped_column(JSON)            # full split, as shown to the collector
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BasketCalibration(Base):
    """The same basket sorted and weighed by species: the ground truth behind the correction factors."""
    __tablename__ = "basket_calibrations"
    id: Mapped[int] = mapped_column(primary_key=True)
    basket_id: Mapped[int] = mapped_column(ForeignKey("baskets.id"), unique=True)
    bmu: Mapped[str] = mapped_column(String(40), index=True)
    sorted_kg: Mapped[dict] = mapped_column(JSON)
    by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    entity: Mapped[str] = mapped_column(String(16))
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    event: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict | None] = mapped_column(JSON)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def make_session_factory(database_url: str):
    kwargs = {"connect_args": {"check_same_thread": False}} if database_url.startswith("sqlite") else {"pool_pre_ping": True}
    engine = create_engine(database_url, **kwargs)
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
