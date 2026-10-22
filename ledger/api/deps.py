"""Shared dependencies: database session, pipeline, settings."""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import HTTPException, Request
from sqlalchemy.orm import Session

from .. import reference


def get_session(request: Request) -> Iterator[Session]:
    s: Session = request.app.state.session_factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def check_bmu(bmu: str):
    if bmu not in reference.bmus():
        raise HTTPException(422, f"Unknown BMU '{bmu}'. Known: {sorted(reference.bmus())}")
