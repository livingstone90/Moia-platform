"""County dashboard metrics, weekly BMU summaries and forecasting backtests."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import repository as repo
from ..analytics.forecast import compare, linear_trend, moving_average, weekly_cpue
from ..analytics.metrics import dashboard, to_frame
from ..analytics.summary import weekly_summary
from .deps import check_bmu, get_session

router = APIRouter(tags=["analytics"])


def _rows(s: Session, include_synthetic: bool, bmu: str | None = None) -> list[dict]:
    return [repo.record_dict(r) for r in repo.list_records(s, bmu=bmu, include_synthetic=include_synthetic)]


@router.get("/dashboard", summary="Metrics for the county dashboard")
def get_dashboard(weeks: int = 6, include_synthetic: bool = True, s: Session = Depends(get_session)):
    return dashboard(_rows(s, include_synthetic), weeks=weeks)


@router.get("/summary/{bmu}", summary="Weekly summary message for a BMU (Swahili + English)")
def get_summary(bmu: str, include_synthetic: bool = True, s: Session = Depends(get_session)):
    check_bmu(bmu)
    return weekly_summary(_rows(s, include_synthetic, bmu), bmu)


@router.get("/forecast/backtest", summary="Phase 2 groundwork: baselines vs simple models")
def backtest(bmu: str, species: str, s: Session = Depends(get_session)):
    check_bmu(bmu)
    series = weekly_cpue(to_frame(_rows(s, True, bmu)), bmu, species)
    if len(series) < 5:
        return {"bmu": bmu, "species": species, "weeks": len(series), "result": None, "note": "Not enough weeks of data"}
    res = compare(series, [moving_average(3), linear_trend])
    return {"bmu": bmu, "species": species, "weeks": len(series),
            "series": {str(k.date()): round(float(v), 2) for k, v in series.items()}, "result": res}
