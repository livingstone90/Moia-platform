"""Synthetic landing history for development and demos. No real people, boats or catches.

Deterministic for a given seed and end date. Planted patterns give the analytics something to find:
  * parrotfish (pono) catch per fisher at Takaungu falls about 10% a week  -> early warning
  * rabbitfish (tafi) beach price rises about 2% a week                     -> price trend
  * the share of AI drafts corrected by collectors falls week by week       -> model improving
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from . import reference

SPECIES_SHARE = {"tafi": .22, "changu": .16, "pweza": .15, "pono": .14, "kolekole": .11, "mkundaji": .09, "ngisi": .08, "kamba mawe": .05}
GEAR = ["handline", "gillnet", "basket trap", "speargun", "ring net"]
VESSELS = ["Baraka", "Neema", "Upendo", "Tumaini", "Imani", "Furaha", "Subira", "Amani", "Rehema", "Bahati", "Jasiri", "Pendo"]
SOURCES = {"voice": .45, "text": .25, "photo": .12, "document": .10, "form": .08}


def generate(end: datetime | None = None, weeks: int = 6, seed: int = 20261013) -> list[dict]:
    end = end or datetime.now(timezone.utc)
    rnd = random.Random(seed)
    species = reference.species()
    start = (end - timedelta(weeks=weeks)).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for d in range(weeks * 7):
        day = start + timedelta(days=d)
        if day.weekday() == 4 and rnd.random() < .7:        # fewer trips on Fridays
            continue
        week = d // 7
        for b in reference.pilot_bmus().values():
            for _ in range(4 + rnd.randrange(3)):
                sp = rnd.choices(list(SPECIES_SHARE), weights=list(SPECIES_SHARE.values()))[0]
                s = species[sp]
                crew = 2 + rnd.randrange(4)
                lo, hi = s["typical_weight_kg"]
                kg = (lo + hi) / 2 * rnd.lognormvariate(0, 0.35) * crew / 3.5
                if sp == "pono" and b["id"] == "takaungu":
                    kg *= 1 - week * .15
                kg = min(max(kg, lo * 0.5), hi * 1.6)
                price = rnd.uniform(*s["price_kes_per_kg"]) * (1 + week * .022 if sp == "tafi" else 1)
                landed = day.replace(hour=5, minute=30) + timedelta(hours=rnd.uniform(0, 5))
                if landed > end:
                    continue
                out.append({
                    "bmu": b["id"], "landing_site": b["landing_site"], "collector": rnd.choice(b["collectors"]),
                    "vessel": rnd.choice(VESSELS), "crew": crew, "gear": rnd.choice(GEAR), "species_local": sp,
                    "weight_kg": round(kg, 1), "price_kes_per_kg": float(round(price / 5) * 5),
                    "source": rnd.choices(list(SOURCES), weights=list(SOURCES.values()))[0],
                    "landed_at": landed, "verified_at": min(end, landed + timedelta(hours=0.4 + rnd.random() * rnd.random() * 18)),
                    "corrected": rnd.random() < .30 - week * .038, "synthetic": True})
    return out


def as_dicts(rows: list[dict]) -> list[dict]:
    """Same rows with ISO timestamps, the shape the analytics functions take."""
    return [r | {"landed_at": r["landed_at"].isoformat(), "verified_at": r["verified_at"].isoformat()} for r in rows]
