"""Weekly summary sent back to each BMU (WhatsApp/SMS), in Swahili and English.

The Swahili wording is a template for BMU review before field use.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .. import reference
from .metrics import early_warnings, to_frame, window


def weekly_summary(records: list[dict], bmu_id: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    bmu = reference.bmus()[bmu_id]
    df = to_frame([r for r in records if r["bmu"] == bmu_id and r["source"] != "log"])
    if df.empty:
        return {"bmu": bmu_id, "sw": "", "en": "", "stats": {}}
    cur = df[df["landed_at"] > now - timedelta(days=7)]
    prev = df[(df["landed_at"] <= now - timedelta(days=7)) & (df["landed_at"] > now - timedelta(days=14))]
    kg, kg_prev = float(cur["weight_kg"].sum()), float(prev["weight_kg"].sum())
    top = cur.groupby("species_local")["weight_kg"].sum().sort_values(ascending=False).head(3)
    lead = top.index[0] if len(top) else "tafi"
    p_now = cur[cur["species_local"] == lead]["price_kes_per_kg"].mean()
    p_prev = prev[prev["species_local"] == lead]["price_kes_per_kg"].mean()
    p_change = round((p_now / p_prev - 1) * 100) if p_prev and p_prev == p_prev and p_now == p_now else None
    trips = cur.assign(day=cur["landed_at"].dt.date).groupby(["vessel", "day"]).ngroups
    warn = [a for a in early_warnings(window(df, now, 6)) if a["bmu"] == bmu_id]

    sp = reference.species()

    def sign(x):
        return f"{'+' if x > 0 else ''}{x}%"

    sw_lines = [f"Muhtasari wa wiki: {bmu['name']}", "",
                f"Samaki waliorekodiwa: {kg:,.0f} kg (safari {trips}).",
                "Wengi zaidi: " + ", ".join(f"{k.capitalize()} {v:,.0f} kg" for k, v in top.items()) + "."]
    en_lines = [f"Weekly summary: {bmu['name']}", "",
                f"Fish recorded: {kg:,.0f} kg ({trips} trips).",
                "Top catches: " + ", ".join(f"{sp[k]['english'].lower()} {v:,.0f} kg" for k, v in top.items()) + "."]
    if p_now == p_now:
        sw_lines.append(f"Bei ya wastani ya {lead}: KES {p_now:,.0f} kwa kilo" + (f" ({sign(p_change)} kuliko wiki iliyopita)." if p_change is not None else "."))
        en_lines.append(f"Average {sp[lead]['english'].lower()} price: KES {p_now:,.0f} per kg" + (f" ({sign(p_change)} vs last week)." if p_change is not None else "."))
    for a in warn:
        sw_lines += ["", f"Tahadhari: {a['species_local']} wanaovuliwa kwa kila mvuvi wamepungua katika wiki sita zilizopita. Tujadili katika mkutano wa BMU."]
        en_lines += ["", f"Alert: {a['species'].lower()} catch per fisher has dropped over the last six weeks. Let us discuss at the BMU meeting."]
    sw_lines += ["", "Asanteni kwa kurekodi. Takwimu hizi ni zenu."]
    en_lines += ["", "Thank you for recording. This data belongs to you."]
    return {"bmu": bmu_id, "sw": "\n".join(sw_lines), "en": "\n".join(en_lines),
            "stats": {"records": int(len(cur)), "kg": round(kg, 1), "kg_change_pct": round((kg / kg_prev - 1) * 100) if kg_prev else None,
                      "trips": trips, "lead_species": lead, "lead_price": None if p_now != p_now else round(float(p_now)),
                      "collectors": int(cur["collector"].nunique())}}
