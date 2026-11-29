"""Basket estimates: one photo of a mixed basket plus its weighed total -> weight per species.

How landings are actually recorded: the catch goes into a crate or basket, someone takes one photo
from above, and the basket is weighed. Only the top layer is visible, so the photo gives the
*species mix* and the scale gives the *total*. The mix is applied to the net weight, the way observers
raise a grab sample to a whole catch.

The top layer is not a fair sample (big fish ride on top, sardines and prawns sink). Calibration
baskets fix that: a collector photographs a basket, then sorts and weighs it by species. Each
species gets a correction factor for its BMU = (its true share of weight) / (its estimated share),
summed over calibration baskets. Until a species has enough calibration baskets its factor is 1.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import reference

MAIN_SHARE = 0.7          # one species is "main" when it holds at least this share
MINOR_SHARE = 0.1         # below this share a species is folded into its group's catch-all line
MIN_CALIBRATIONS = 5      # calibration baskets with a species before its correction factor is used
FACTOR_LIMITS = (0.25, 4.0)

# County catch-all category for each group, used for minor species (the county reports these lines too)
CATCH_ALL = {"pelagic": "other pelagics", "demersal": "fulusi"}


@dataclass
class BasketLine:
    species_local: str | None
    share: float               # share of the net weight after correction
    weight_kg: float
    visible_count: int | None = None
    confidence: float = 0.0
    estimated_share: float = 0.0   # share in the photo before correction
    factor: float = 1.0
    merged: list[str] = field(default_factory=list)   # minor species folded into this line


@dataclass
class BasketSplit:
    gross_kg: float
    tare_kg: float
    net_kg: float
    lines: list[BasketLine]
    label: str                 # "main: una" | "mixed" | "unidentified"
    main_species: str | None
    corrected: bool
    notes: list[str] = field(default_factory=list)
    estimated: dict[str, float] = field(default_factory=dict)   # species -> share in photo, before folding

    def as_dict(self) -> dict:
        return asdict(self)


def net_weight(gross_kg: float, tare_kg: float = 0.0) -> float:
    if gross_kg is None or gross_kg <= 0:
        raise ValueError("Basket weight must be above 0 kg")
    if tare_kg < 0 or tare_kg >= gross_kg:
        raise ValueError("Empty-basket weight must be 0 or more and less than the weighed total")
    return round(gross_kg - tare_kg, 2)


def clean_composition(items: list[dict]) -> list[dict]:
    """Normalise model output: map names to species keys, merge duplicates, derive shares from counts when missing.
    Unrecognised names are kept with species_local=None so the collector can name them."""
    merged: dict[str | None, dict] = {}
    for it in items or []:
        key = reference.normalise_species(str(it.get("species_local") or "")) if it.get("species_local") else None
        share = _num(it.get("share"))
        count = _num(it.get("visible_count"))
        conf = _num(it.get("confidence")) or 0.0
        if (share or 0) <= 0 and (count or 0) <= 0:
            continue
        m = merged.setdefault(key, {"species_local": key, "share": 0.0, "visible_count": 0, "confidence": 0.0,
                                    "_has_share": False, "names": []})
        if share:
            m["share"] += share
            m["_has_share"] = True
        m["visible_count"] += int(count or 0)
        m["confidence"] = max(m["confidence"], min(conf, 1.0))
        m["names"].append(it.get("species_local"))
    rows = list(merged.values())
    if not rows:
        return []
    if not all(r["_has_share"] for r in rows):        # model gave counts only (or a mix): use counts
        total = sum(r["visible_count"] for r in rows) or 1
        for r in rows:
            r["share"] = r["visible_count"] / total
    total = sum(r["share"] for r in rows) or 1
    for r in rows:
        r["share"] = r["share"] / total
        r.pop("_has_share")
    return sorted(rows, key=lambda r: -r["share"])


def split_basket(composition: list[dict], gross_kg: float, tare_kg: float = 0.0,
                 corrections: dict[str, float] | None = None, merge_minor: bool = True) -> BasketSplit:
    """Apply the photo's species mix (after correction factors) to the basket's net weight."""
    net = net_weight(gross_kg, tare_kg)
    rows = clean_composition(composition)
    notes: list[str] = []
    if not rows:
        line = BasketLine(species_local=None, share=1.0, weight_kg=net)
        return BasketSplit(gross_kg, tare_kg, net, [line], "unidentified", None, False,
                           ["No species recognised in the photo; the collector names the catch."])

    estimated = {r["species_local"]: round(r["share"], 4) for r in rows if r["species_local"]}
    corrections = corrections or {}
    for r in rows:
        r["estimated_share"] = r["share"]
        r["factor"] = corrections.get(r["species_local"], 1.0) if r["species_local"] else 1.0
        r["share"] = r["share"] * r["factor"]
    corrected = any(r["factor"] != 1.0 for r in rows)
    total = sum(r["share"] for r in rows)
    for r in rows:
        r["share"] /= total

    lines = [BasketLine(species_local=r["species_local"], share=r["share"], weight_kg=0.0, visible_count=r["visible_count"] or None,
                        confidence=r["confidence"], estimated_share=r["estimated_share"], factor=r["factor"]) for r in rows]
    if merge_minor:
        lines = _fold_minor(lines, notes)

    lines.sort(key=lambda line: -line.share)
    _allocate(lines, net)
    top = lines[0]
    main = top.species_local if top.species_local and top.share >= MAIN_SHARE else None
    label = f"main: {main}" if main else "mixed"
    if corrected:
        notes.append("Shares adjusted with this BMU's calibration factors.")
    else:
        notes.append("No calibration yet: shares are as seen on top of the basket.")
    return BasketSplit(gross_kg, tare_kg, net, lines, label, main, corrected, notes, estimated)


def _fold_minor(lines: list[BasketLine], notes: list[str]) -> list[BasketLine]:
    """Fold species below MINOR_SHARE into their group's county catch-all line ('other pelagics', 'fulusi')."""
    sp = reference.species()
    keep, folded = [], {}
    for line in lines:
        group = sp[line.species_local]["group"] if line.species_local else None
        target = CATCH_ALL.get(group)
        if line.share < MINOR_SHARE and target and line.species_local != target:
            f = folded.setdefault(target, BasketLine(species_local=target, share=0.0, weight_kg=0.0))
            f.share += line.share
            f.estimated_share += line.estimated_share
            f.visible_count = (f.visible_count or 0) + (line.visible_count or 0) or None
            f.confidence = max(f.confidence, line.confidence)
            f.merged.append(line.species_local)
        else:
            keep.append(line)
    for target, f in folded.items():
        existing = next((line for line in keep if line.species_local == target), None)
        if existing:
            existing.share += f.share
            existing.estimated_share += f.estimated_share
            existing.merged += f.merged
        else:
            keep.append(f)
        notes.append(f"Minor species ({', '.join(f.merged)}) recorded under '{target}'.")
    return keep


def _allocate(lines: list[BasketLine], net: float):
    """Weights to 0.1 kg that add up exactly to the net weight (the rounding remainder goes to the largest line)."""
    for line in lines:
        line.weight_kg = round(net * line.share, 1)
    lines[0].weight_kg = round(net - sum(line.weight_kg for line in lines[1:]), 1)


def correction_factors(calibrations: list[dict], min_baskets: int = MIN_CALIBRATIONS) -> dict[str, dict]:
    """Correction factor per species from calibration baskets.

    Each calibration is {"estimated": {species: share in photo}, "sorted_kg": {species: kg after sorting}}.
    factor = sum of true shares / sum of estimated shares, over baskets where the species was seen or found.
    Returns {species: {"factor", "baskets", "mean_abs_error"}}; species with too few baskets get factor 1.
    """
    stats: dict[str, dict] = {}
    for c in calibrations:
        est = {k: float(v) for k, v in (c.get("estimated") or {}).items() if k}
        kg = {k: float(v) for k, v in (c.get("sorted_kg") or {}).items() if k and float(v) >= 0}
        total = sum(kg.values())
        if total <= 0:
            continue
        for sp in set(est) | set(kg):
            s = stats.setdefault(sp, {"est": 0.0, "true": 0.0, "abs_err": 0.0, "baskets": 0})
            e, t = est.get(sp, 0.0), kg.get(sp, 0.0) / total
            s["est"] += e
            s["true"] += t
            s["abs_err"] += abs(t - e)
            s["baskets"] += 1
    out = {}
    lo, hi = FACTOR_LIMITS
    for sp, s in stats.items():
        ready = s["baskets"] >= min_baskets and s["est"] > 0
        factor = min(max(s["true"] / s["est"], lo), hi) if ready else 1.0
        out[sp] = {"factor": round(factor, 3), "baskets": s["baskets"], "ready": ready,
                   "mean_abs_error": round(s["abs_err"] / s["baskets"], 3)}
    return out


def _num(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None
