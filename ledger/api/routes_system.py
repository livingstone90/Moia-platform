from __future__ import annotations

from fastapi import APIRouter, Request

from .. import __version__, reference
from ..schemas import ModelInfo

router = APIRouter(tags=["system"])


@router.get("/health")
def health(request: Request):
    return {"ok": True, "version": __version__}


@router.get("/models", response_model=list[ModelInfo], summary="Models used at each processing stage")
def models(request: Request):
    """Which engine and model runs each stage, its licence, and whether it is reachable."""
    return request.app.state.models.info()


@router.get("/reference")
def ref():
    return {"species": reference.species(), "gear": reference.gear(), "bmus": reference.bmus()}
