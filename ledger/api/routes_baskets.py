"""Basket photos: list them, add calibration baskets (sorted and weighed by species) and see the correction factors."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import repository as repo
from ..basket import MIN_CALIBRATIONS
from ..schemas import CalibrationIn
from .deps import check_bmu, get_session

router = APIRouter(prefix="/baskets", tags=["basket photos"])


@router.get("", summary="Recent basket photos with their estimated species mix")
def baskets(bmu: str | None = None, limit: int = 50, s: Session = Depends(get_session)):
    return repo.list_baskets(s, bmu, limit)


@router.post("/{basket_id}/calibration", summary="Calibration basket: the photographed basket, sorted and weighed by species")
def calibrate(basket_id: int, body: CalibrationIn, s: Session = Depends(get_session)):
    try:
        c = repo.add_calibration(s, basket_id, body.sorted_kg, body.by)
    except LookupError as exc:
        raise HTTPException(404, str(exc))
    except repo.ApprovalError as exc:
        raise HTTPException(422, str(exc))
    return {"calibration_id": c.id, "sorted_kg": c.sorted_kg, "corrections": repo.basket_corrections(s, c.bmu)}


@router.get("/corrections", summary="Correction factor per species for a BMU, and how far photo estimates were off")
def corrections(bmu: str, s: Session = Depends(get_session)):
    check_bmu(bmu)
    return {"bmu": bmu, "min_baskets": MIN_CALIBRATIONS, "species": repo.basket_corrections(s, bmu),
            "calibrations": repo.calibrations(s, bmu)}
