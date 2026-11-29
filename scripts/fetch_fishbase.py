"""Download FishBase / SeaLifeBase species for one country and link them to the species glossary.

    pip install -e ".[fishbase]"
    python scripts/fetch_fishbase.py                      # Kenya, snapshot v25.04
    python scripts/fetch_fishbase.py --version v24.07 --refresh

Reads the Parquet snapshots that rfishbase publishes on Hugging Face (cboettig/fishbase).
FishBase covers fishes; octopus, squid and lobster are in SeaLifeBase, so both are fetched.
Raw tables are cached in data/fishbase_cache/ (git-ignored). The output,
data/reference/fishbase_kenya.json, is committed so the API runs offline:
- species: every species recorded in the country, with Swahili names (local and Tanzanian), sizes and a reference photo
- groups: for each key in species.json, the matching species and one representative to show collectors

Photos stay on fishbase.se / sealifebase.se and are linked, not copied. Most are
"non-commercial use" or "permission required": keep the credit next to the photo, and
check each licence before using any photo to train a model.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import httpx
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "fishbase_cache"
REF = ROOT / "data" / "reference"
HF = "https://huggingface.co/datasets/cboettig/fishbase/resolve/main/data/{db}/{version}/parquet/{table}.parquet"
SITE = {"fb": "https://www.fishbase.se", "slb": "https://www.sealifebase.se"}
DB_NAME = {"fb": "FishBase", "slb": "SeaLifeBase"}
TABLES = ["countref", "country", "species", "families", "comnames", "picturesmain", "maturity"]
NOT_PRESENT = {"misidentification", "error", "not established"}
TANZANIA = "834"   # most Swahili names in FishBase are listed under Tanzania


def fetch(db: str, version: str, table: str, refresh: bool) -> pd.DataFrame:
    path = CACHE / db / version / f"{table}.parquet"
    if refresh or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        url = HF.format(db=db, version=version, table=table)
        print(f"  downloading {db}/{table} …", flush=True)
        with httpx.stream("GET", url, follow_redirects=True, timeout=300) as r:
            r.raise_for_status()
            tmp = path.with_suffix(".part")
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes():
                    f.write(chunk)
            tmp.replace(path)
    return pd.read_parquet(path)


def country_code(countref: pd.DataFrame, country: str) -> str:
    if country.isdigit():
        return country.zfill(3)
    hit = countref[countref["PAESE"].str.lower() == country.lower()]
    if hit.empty:
        sys.exit(f"Country '{country}' not found in FishBase countref")
    return str(hit.iloc[0]["C_Code"])


def num(v) -> float | None:
    return None if pd.isna(v) else round(float(v), 1)


def country_species(db: str, t: dict[str, pd.DataFrame], code: str) -> list[dict]:
    occ = t["country"][t["country"]["C_Code"].astype(str) == code]
    occ = occ[~occ["Status"].isin(NOT_PRESENT) & (occ["CurrentPresence"] != "absent")]
    status = occ.drop_duplicates("SpecCode").set_index("SpecCode")["Status"]

    sp = t["species"][t["species"]["SpecCode"].isin(status.index)]
    fam = t["families"].set_index("FamCode")["Family"]

    cn = t["comnames"]
    sw = cn[cn["Language"].astype(str).str.contains("Swahili", na=False)]

    def names(c: str) -> pd.Series:
        return sw[sw["C_Code"].astype(str) == c].groupby("SpecCode")["ComName"].agg(lambda s: list(dict.fromkeys(n.strip() for n in s)))

    swahili, swahili_tz = names(code), names(TANZANIA)

    pics = t["picturesmain"].drop_duplicates("PicName").set_index("PicName")

    mat = t["maturity"].dropna(subset=["Lm"])
    local_lm = mat[mat["C_Code"].astype(str) == code].groupby("Speccode")["Lm"].median()
    any_lm = mat.groupby("Speccode")["Lm"].median()

    out = []
    for r in sp.itertuples(index=False):
        photo = None
        if isinstance(r.PicPreferredName, str) and r.PicPreferredName:
            p = pics.loc[r.PicPreferredName] if r.PicPreferredName in pics.index else None
            photo = {"url": f"{SITE[db]}/images/species/{r.PicPreferredName}",
                     "thumb": f"{SITE[db]}/images/thumbnails/jpg/tn_{r.PicPreferredName}",
                     "author": None if p is None or pd.isna(p["AuthName"]) else p["AuthName"],
                     "licence": None if p is None or pd.isna(p["Copyright"]) else p["Copyright"]}
        lm = local_lm.get(r.SpecCode, any_lm.get(r.SpecCode))
        out.append({
            "id": f"{db}:{r.SpecCode}", "db": DB_NAME[db], "speccode": int(r.SpecCode),
            "scientific": f"{r.Genus} {r.Species}", "genus": r.Genus, "family": fam.get(r.FamCode),
            "english": r.FBname if isinstance(r.FBname, str) else None,
            "swahili": swahili.get(r.SpecCode, []), "swahili_tz": swahili_tz.get(r.SpecCode, []), "status": status[r.SpecCode],
            "importance": r.Importance if isinstance(r.Importance, str) else None,
            "max_length_cm": num(r.Length), "length_type": r.LTypeMaxM if isinstance(r.LTypeMaxM, str) else None,
            "common_length_cm": num(r.CommonLength), "max_weight_kg": num(r.Weight / 1000) if not pd.isna(r.Weight) else None,
            "length_at_maturity_cm": num(lm), "photo": photo, "page": f"{SITE[db]}/summary/{r.SpecCode}",
        })
    return out


IMPORTANCE = ["highly commercial", "commercial", "minor commercial", "subsistence fisheries"]


def link_groups(species: list[dict]) -> dict[str, dict]:
    """Match each glossary entry ('Siganus spp.', 'Scaridae', 'Octopus cyanea') to country species."""
    glossary = json.loads((REF / "species.json").read_text(encoding="utf-8"))
    groups = {}
    for g in glossary:
        if not g["scientific"]:          # mixed categories ('fulusi', 'other pelagics') have no single taxon
            groups[g["key"]] = {"taxon": None, "rank": None, "representative": None, "members": []}
            print(f"  {g['key']:<14} (no taxon)")
            continue
        sci = g["scientific"].replace(" spp.", "").strip()
        if " " in sci:
            rank, members = "species", [s for s in species if s["scientific"] == sci]
        elif sci.endswith("idae"):
            rank, members = "family", [s for s in species if s["family"] == sci]
        else:
            rank, members = "genus", [s for s in species if s["genus"] == sci]

        key = g["key"]
        names = {key, *(a for a in g["aliases"] if a.isalpha())}   # Swahili key plus single-word local aliases

        def score(s: dict) -> tuple:
            # prefer the species called by this name in the country, then in Tanzania, then any with a photo
            local, tz = [n.lower() for n in s["swahili"]], [n.lower() for n in s["swahili_tz"]]
            imp = s["importance"] if s["importance"] in IMPORTANCE else None
            return (key in local, bool(names & set(local)), key in tz, any(n.startswith(key + " ") for n in local + tz),
                    s["photo"] is not None, -IMPORTANCE.index(imp) if imp else -len(IMPORTANCE), s["max_length_cm"] or 0)

        best = max(members, key=score) if members else None
        groups[key] = {"taxon": sci, "rank": rank, "representative": best["id"] if best else None,
                       "members": [s["id"] for s in sorted(members, key=score, reverse=True)]}
        print(f"  {key:<14} {sci:<24} {len(members):>3} species · shown: {best['scientific'] if best else '-'}")
    return groups


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--country", default="Kenya", help="country name or FishBase C_Code (Kenya = 404)")
    ap.add_argument("--version", default="v25.04", help="snapshot version on Hugging Face")
    ap.add_argument("--refresh", action="store_true", help="download again even if cached")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()

    species, code = [], None
    for db in ("fb", "slb"):
        print(f"{DB_NAME[db]} {a.version}")
        t = {name: fetch(db, a.version, name, a.refresh) for name in TABLES}
        code = code or country_code(t["countref"], a.country)
        rows = country_species(db, t, code)
        print(f"  {len(rows)} species recorded in {a.country} (C_Code {code})")
        species += rows

    print("Linking glossary")
    groups = link_groups(species)
    slug = a.country.lower().replace(" ", "_")
    out = a.out or REF / f"fishbase_{slug}.json"
    doc = {"source": {"databases": "FishBase + SeaLifeBase via rfishbase Parquet (huggingface.co/datasets/cboettig/fishbase)",
                      "version": a.version, "country": a.country, "c_code": code, "generated": date.today().isoformat(),
                      "photos": "Linked, not copied. Show author and licence; most are non-commercial use or permission required."},
           "groups": groups,
           "species": sorted(species, key=lambda s: s["scientific"])}
    with out.open("w", encoding="utf-8") as f:   # one species per line, like the other reference files
        f.write("{\n")
        f.write(f'  "source": {json.dumps(doc["source"], ensure_ascii=False)},\n')
        f.write('  "groups": {\n' + ",\n".join(f"    {json.dumps(k)}: {json.dumps(v)}" for k, v in groups.items()) + "\n  },\n")
        f.write('  "species": [\n' + ",\n".join(f"    {json.dumps(s, ensure_ascii=False)}" for s in doc["species"]) + "\n  ]\n}\n")
    print(f"Wrote {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out} ({len(species)} species)")


if __name__ == "__main__":
    main()
