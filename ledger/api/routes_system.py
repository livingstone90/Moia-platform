from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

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
    return {"species": reference.species(), "gear": reference.gear(), "vessels": reference.vessels(), "bmus": reference.bmus(),
            "fishbase": {k: reference.fishbase_profile(k) for k in reference.species()}}


@router.get("/reference/fishbase/{species_key}", summary="Kenyan FishBase / SeaLifeBase species in a glossary group")
def fishbase_group(species_key: str):
    """Every species recorded in Kenya that the glossary key covers, with Swahili names, sizes and reference photos."""
    if species_key not in reference.species():
        raise HTTPException(404, f"Unknown species key '{species_key}'")
    return {"key": species_key, "source": reference.fishbase()["source"], "species": reference.fishbase_group(species_key)}
