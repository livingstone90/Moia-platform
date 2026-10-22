"""Forecasting baselines (Phase 2 groundwork).

Rule: a forecasting model goes live only if it beats a simple baseline in a
rolling-origin backtest. This module provides the baselines and the backtest.
Phase 2 adds a gradient-boosting model (LightGBM) with ocean and weather
features; it plugs into `backtest` the same way.
"""
from __future__ import annotations

from collections.abc import Callable

import numpy as np
import pandas as pd

Forecaster = Callable[[pd.Series], float]


def weekly_cpue(df: pd.DataFrame, bmu: str, species: str) -> pd.Series:
    """Weekly catch per fisher per trip for one BMU and species."""
    f = df[(df["bmu"] == bmu) & (df["species_local"] == species)].dropna(subset=["crew"]).copy()
    f["wk"] = f["landed_at"].dt.tz_localize(None).dt.to_period("W").dt.start_time
    g = f.groupby("wk").agg(kg=("weight_kg", "sum"), crew=("crew", "sum"))
    return (g["kg"] / g["crew"]).rename("cpue")


def last_value(history: pd.Series) -> float:
    """Naive baseline: next week looks like this week."""
    return float(history.iloc[-1])


def moving_average(k: int = 3) -> Forecaster:
    def f(history: pd.Series) -> float:
        return float(history.iloc[-k:].mean())
    f.__name__ = f"moving_average_{k}"
    return f


def linear_trend(history: pd.Series) -> float:
    """Simple trend model: least-squares line over the history, one step ahead."""
    y = history.to_numpy(dtype=float)
    x = np.arange(len(y))
    if len(y) < 3:
        return float(y[-1])
    slope, intercept = np.polyfit(x, y, 1)
    return float(max(0.0, slope * len(y) + intercept))


def backtest(series: pd.Series, model: Forecaster, min_train: int = 3) -> dict:
    """Rolling-origin backtest: train on weeks [0..t), predict week t."""
    errors = []
    for t in range(min_train, len(series)):
        pred = model(series.iloc[:t])
        errors.append(abs(pred - float(series.iloc[t])))
    return {"model": getattr(model, "__name__", "model"), "mae": round(float(np.mean(errors)), 3) if errors else None, "n": len(errors)}


def compare(series: pd.Series, candidates: list[Forecaster], baseline: Forecaster = last_value) -> dict:
    base = backtest(series, baseline)
    results = [backtest(series, m) for m in candidates]
    best = min((r for r in results if r["mae"] is not None), key=lambda r: r["mae"], default=None)
    go_live = bool(best and base["mae"] is not None and best["mae"] < base["mae"])
    return {"baseline": base, "candidates": results, "best": best, "go_live": go_live}
