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
