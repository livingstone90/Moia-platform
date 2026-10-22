"""County dashboard metrics, computed only from approved records."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from .. import reference


def to_frame(records: list[dict]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    if df.empty:
        return df
    df["landed_at"] = pd.to_datetime(df["landed_at"], utc=True, format="ISO8601")
    df["verified_at"] = pd.to_datetime(df["verified_at"], utc=True, format="ISO8601")
    return df


def window(df: pd.DataFrame, now: datetime, weeks: int = 6) -> pd.DataFrame:
    start = now - timedelta(weeks=weeks)
    out = df[(df["landed_at"] >= start) & (df["landed_at"] <= now)].copy()
    out["week"] = ((out["landed_at"] - start).dt.days // 7).clip(0, weeks - 1)
    return out


def cpue(frame: pd.DataFrame) -> float | None:
    """Catch per unit effort: kg landed per fisher per trip (records with crew only)."""
    f = frame.dropna(subset=["crew"])
    return float(f["weight_kg"].sum() / f["crew"].sum()) if len(f) and f["crew"].sum() else None


def weekly(df: pd.DataFrame, by: str, value: str, agg: str, weeks: int) -> dict[str, list]:
    out = {}
    for key, g in df.groupby(by):
        s = g.groupby("week")[value].agg(agg)
        out[str(key)] = [None if pd.isna(s.get(w)) else round(float(s.get(w)), 2) for w in range(weeks)]
    return out


def early_warnings(df: pd.DataFrame, weeks: int = 6, drop: float = 0.3, min_t: float = 3.5,
                   min_records: int = 12) -> list[dict]:
    """Flag BMU/species pairs with a sustained, statistically clear fall in catch per fisher.

    For each pair we fit a straight line to log catch per fisher (log of kg / crew, one
    point per landing) against week; the log scale suits catch data, whose noise is
    multiplicative. A pair is flagged when the fitted fall across the window
    exceeds `drop` AND the slope is clearly below zero (t-statistic below -`min_t`),
    so ordinary week-to-week noise does not raise alarms. Thresholds are pilot
    defaults, to be tuned with KMFRI on real data; alerts go to people for review,
    never straight to action.
    """
    alerts = []
    for (bmu, sp), g in df.dropna(subset=["crew"]).groupby(["bmu", "species_local"]):
        if len(g) < min_records or g["week"].nunique() < 3:
            continue
        x = g["week"].to_numpy(dtype=float)
        y = np.log((g["weight_kg"] / g["crew"]).clip(lower=1e-6).to_numpy(dtype=float))
        xm, ym = x.mean(), y.mean()
        sxx = ((x - xm) ** 2).sum()
        slope = ((x - xm) * (y - ym)).sum() / sxx
        intercept = ym - slope * xm
        resid = y - (intercept + slope * x)
        se = (resid @ resid / (len(x) - 2) / sxx) ** 0.5
        change = float(np.exp(slope * (weeks - 1)) - 1)          # fitted change across the window
        if se > 0 and slope / se < -min_t and change < -drop:
            start = float(np.exp(intercept))
            end = start * (1 + change)
            alerts.append({"bmu": bmu, "species_local": sp, "species": reference.species()[sp]["english"],
                           "cpue_before": round(cpue(g[g["week"] <= 1]) or start, 2),
                           "cpue_after": round(cpue(g[g["week"] >= weeks - 2]) or end, 2),
                           "change_pct": round(change * 100), "t_stat": round(float(slope / se), 2)})
    return sorted(alerts, key=lambda x: x["change_pct"])


def dashboard(records: list[dict], now: datetime | None = None, weeks: int = 6) -> dict:
    now = now or datetime.now(timezone.utc)
    df = to_frame(records)
    if df.empty:
        return {"records": 0}
    w = window(df, now, weeks)
    live = w[w["source"] != "log"]
    hours = (live["verified_at"] - live["landed_at"]).dt.total_seconds() / 3600
    cpue_by_bmu = {}
    for bmu, g in w.groupby("bmu"):
        cpue_by_bmu[bmu] = [None if (v := cpue(g[g["week"] == k])) is None else round(v, 2) for k in range(weeks)]
    return {
        "window_weeks": weeks,
        "records": int(len(w)),
        "total_kg": round(float(w["weight_kg"].sum()), 1),
        "median_hours_to_verified": round(float(hours.median()), 1) if len(hours) else None,
        "correction_rate": round(float(w["corrected"].mean()), 3),
        "landings_kg_by_species": weekly(w, "species_local", "weight_kg", "sum", weeks),
        "avg_price_by_species": weekly(w, "species_local", "price_kes_per_kg", "mean", weeks),
        "cpue_by_bmu": cpue_by_bmu,
        "correction_rate_by_week": [round(float(w[w["week"] == k]["corrected"].mean()), 3) if (w["week"] == k).any() else None for k in range(weeks)],
        "kg_by_bmu_zone": {b: round(float(g["weight_kg"].sum()), 1) for b, g in w.groupby("bmu")},
        "early_warnings": early_warnings(w, weeks),
    }
