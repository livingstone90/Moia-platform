"""Import BMU catch returns from the county's Excel workbooks: monthly totals per species (kg, KSh/kg, value).

The workbooks follow the BMU daily catch form (45 species rows grouped demersal, pelagic, sharks/rays/sardines,
molluscs, crustaceans), but the layout changes between years:
  * one sheet per year with months across (2021: KGS + KSHS where KSHS is the value; 2022-23: KGS, KSHS, VALUE)
  * one sheet per month (financial-year files, July-June) with one block per BMU, usually only one filled
  * columns move: some sheets have no local-name column
so every column is found by its header text, never by position. Nothing here changes a figure: checks only flag.
"""
from __future__ import annotations

import difflib
import io
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from . import reference

MONTHS = ["JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST", "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER"]
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


@dataclass
class MonthReturn:
    """One BMU's return for one month, as found in one block of one sheet."""
    bmu: str
    year: int
    month: int
    source_file: str
    source_sheet: str
    rows: list[dict] = field(default_factory=list)   # county_category, species_local, kg, price_kes_per_kg, value_kes, flags
    stated_total_kg: float | None = None
    price_derived: bool = False

    @property
    def period(self) -> str:
        return f"{self.year}-{self.month:02d}"

    @property
    def total_kg(self) -> float:
        return round(sum(r["kg"] or 0 for r in self.rows), 3)


@dataclass
class ImportResult:
    months: list[MonthReturn]
    issues: list[dict]
    notes: list[str]

    def rows(self) -> list[dict]:
        return [r | {"bmu": m.bmu, "year": m.year, "month": m.month, "source_file": m.source_file, "source_sheet": m.source_sheet}
                for m in self.months for r in m.rows]


def _text(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip() if v is not None else ""


def _num(v) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def _bmu_by_name(text: str) -> str | None:
    t = _text(text).lower().replace(" bmu", "")
    for k, b in reference.bmus().items():
        names = {b["name"].lower().replace(" bmu", ""), k.replace("_", " ")}
        if t in names or any(re.search(rf"\b{re.escape(n)}\b", t) for n in names):
            return k
    return None


def _category_index() -> dict[str, str]:
    """County row label (and English name) -> species key."""
    idx = {}
    for k, s in reference.species().items():
        for label in (s.get("county_category"), s["english"]):
            if label:
                idx[_text(label).lower()] = k
    return idx


def _match_category(label: str, idx: dict[str, str]) -> str | None:
    lab = label.lower()
    if lab in idx:
        return idx[lab]
    close = difflib.get_close_matches(lab, list(idx), n=1, cutoff=0.85)   # 'CavIlla jacks', 'Snapppers'
    return idx[close[0]] if close else None


def _years(name: str) -> list[int]:
    return [int(y) for y in re.findall(r"20\d\d", name)]


def read_workbook(source: str | Path | tuple[str, bytes], default_bmu: str | None = None) -> tuple[list[MonthReturn], list[str]]:
    """Read every BMU-month found in one workbook. `source` is a path or (file name, bytes)."""
    name, data = (source if isinstance(source, tuple) else (Path(source).name, Path(source).read_bytes()))
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    years, notes, out = _years(name), [], []
    file_bmu = default_bmu or _bmu_by_name(name.replace("KCBMU", "Kilifi Central"))   # the workbook's own BMU
    idx = _category_index()
    for ws in wb.worksheets:
        grid = [list(r) for r in ws.iter_rows(values_only=True)]
        unit_row = next((i for i, r in enumerate(grid[:8]) if any(_text(v).upper() == "KGS" for v in r)), None)
        if unit_row is None:
            notes.append(f"{name} / {ws.title}: no KGS header row, sheet skipped")
            continue
        units = [_text(v).upper() for v in grid[unit_row]]
        head = grid[:unit_row]
        sheet_month = MONTHS.index(ws.title.strip().upper()) + 1 if ws.title.strip().upper() in MONTHS else None
        top_text = " ".join(_text(v) for r in head for v in r if v is not None)
        sheet_years = _years(top_text) or years
        sheet_bmu = None
        for r in head:
            for j, v in enumerate(r):
                if _text(v).upper() == "BMU":
                    sheet_bmu = next((_bmu_by_name(x) for x in r[j + 1:] if _text(x)), None) or sheet_bmu
        sheet_bmu = sheet_bmu or file_bmu or _bmu_by_name(top_text)

        blocks: list[tuple[MonthReturn, list[str]]] = []
        for j, u in enumerate(units):
            if u != "KGS":
                continue
            nxt = units[j + 1:j + 3] + ["", ""]
            three = nxt[0] == "KSHS" and nxt[1] == "VALUE"
            # month and BMU of this block: nearest label above the KGS column
            month, block_bmu, label = sheet_month, None, ""
            for r in reversed(head):
                for c in range(j, min(j + 3, len(r))):
                    t = _text(r[c]).upper()
                    label = label or t
                    if month is None and t in MONTHS:
                        month = MONTHS.index(t) + 1
                    if block_bmu is None and t and t != "BMU":
                        block_bmu = _bmu_by_name(t)
            if label == "TOTAL":
                continue   # the sheet's own total column
            bmu = block_bmu or sheet_bmu
            if month is None or not sheet_years:
                notes.append(f"{name} / {ws.title} column {j + 1}: month or year not found, block skipped")
                continue
            year = sheet_years[0] if (len(sheet_years) == 1 or month >= 7) else sheet_years[-1]   # July-June files
            m = MonthReturn(bmu=bmu or "", year=year, month=month, source_file=name, source_sheet=ws.title, price_derived=not three)
            unknown = []
            for r in grid[unit_row + 1:]:
                label = _text(r[0]) if r else ""
                if not label or j >= len(r):
                    continue
                kg = _num(r[j])
                if label.upper() == "GRAND TOTAL":
                    m.stated_total_kg = kg
                    continue
                if label.upper() == "TOTAL" or label.lower() == "common name":
                    continue
                key = _match_category(label, idx)
                if three:
                    price, value = _num(r[j + 1]) if j + 1 < len(r) else None, _num(r[j + 2]) if j + 2 < len(r) else None
                else:
                    value = _num(r[j + 1]) if j + 1 < len(r) else None
                    price = round(value / kg, 2) if kg and value else None
                if key is None:
                    if kg or value:
                        unknown.append(label)
                    continue
                m.rows.append({"county_category": label, "species_local": key, "kg": kg, "price_kes_per_kg": price,
                               "value_kes": value, "flags": []})
            blocks.append((m, unknown))

        if sheet_month:   # a month sheet has one block per BMU; usually only this workbook's BMU is filled
            filled = [b for b in blocks if any(r["kg"] or r["value_kes"] for r in b[0].rows)]
            blocks = filled or blocks[:1]
            if len(blocks) == 1 and file_bmu and blocks[0][0].bmu != file_bmu:
                notes.append(f"{name} / {ws.title}: the only filled block is headed "
                             f"{reference.bmus().get(blocks[0][0].bmu, {}).get('name', 'another BMU')}; "
                             f"taken as {reference.bmus()[file_bmu]['name']}, the workbook's BMU. Please confirm")
                blocks[0][0].bmu = file_bmu
        for m, unknown in blocks:
            if not m.bmu:
                notes.append(f"{name} / {ws.title}: BMU not recognised; pass the BMU explicitly")
                continue
            for label in unknown:
                notes.append(f"{name} / {ws.title}: row '{label}' is not a known species category and was skipped")
            out.append(m)
        if blocks and blocks[0][0].price_derived:
            notes.append(f"{name} / {ws.title}: KSHS is the total value here; price per kg was derived as value ÷ kg")
    wb.close()
    return out, notes


def check(months: list[MonthReturn]) -> list[dict]:
    """Data-quality checks across all imported months. Adds flags to the affected rows and returns the issues."""
    issues: list[dict] = []

    def issue(sev, code, m: MonthReturn | None, msg, species=None):
        issues.append({"severity": sev, "code": code, "bmu": m.bmu if m else None, "period": m.period if m else None,
                       "species_local": species, "message": msg, "source": f"{m.source_file} / {m.source_sheet}" if m else None})

    by_bmu: dict[str, list[MonthReturn]] = defaultdict(list)
    for m in months:
        by_bmu[m.bmu].append(m)
    species = reference.species()
    for bmu, ms in by_bmu.items():
        ms.sort(key=lambda m: (m.year, m.month))
        seen: dict[tuple, MonthReturn] = {}
        for m in ms:
            vec = tuple(sorted((r["county_category"], r["kg"] or 0) for r in m.rows))
            if m.total_kg == 0:
                issue("medium", "empty_month", m, "Every species is zero or blank; probably a missing return, not zero catch")
                for r in m.rows:
                    r["flags"].append("empty_month")
            elif vec in seen:
                issue("high", "duplicate_month", m, f"Identical to {seen[vec].period} on every row; probably copied")
                for r in m.rows:
                    r["flags"].append("duplicate_month")
            else:
                seen[vec] = m
            if m.stated_total_kg is not None and abs(m.stated_total_kg - m.total_kg) > 0.5:
                issue("medium", "total_mismatch", m, f"Sheet grand total {m.stated_total_kg:,.1f} kg, rows add up to {m.total_kg:,.1f} kg "
                      f"(difference {m.total_kg - m.stated_total_kg:+,.1f} kg)")
            for r in m.rows:
                if r["kg"] and r["price_kes_per_kg"] and r["value_kes"] is not None and not m.price_derived \
                        and abs(r["kg"] * r["price_kes_per_kg"] - r["value_kes"]) > 1:
                    issue("low", "value_mismatch", m, f"{r['county_category']}: value {r['value_kes']:,.0f} ≠ kg × price", r["species_local"])
                lo, hi = species[r["species_local"]]["price_kes_per_kg"]
                p = r["price_kes_per_kg"]
                if r["kg"] and p and (p < lo * 0.5 or p > hi * 2):
                    r["flags"].append("price_out_of_range")
                    issue("medium", "price_out_of_range", m, f"{r['county_category']}: KSh {p:,.0f}/kg against a usual {lo:,}–{hi:,}",
                          r["species_local"])
        # unusually large monthly volume for a species, against this BMU's own history
        hist: dict[str, list[float]] = defaultdict(list)
        for m in ms:
            if "duplicate_month" not in (m.rows[0]["flags"] if m.rows else []):
                for r in m.rows:
                    if r["kg"]:
                        hist[r["species_local"]].append(r["kg"])
        for m in ms:
            for r in m.rows:
                h = hist.get(r["species_local"], [])
                if r["kg"] and len(h) >= 6 and r["kg"] > 500:
                    p90 = statistics.quantiles(h, n=10)[-1]
                    if r["kg"] > 5 * p90:
                        r["flags"].append("volume_outlier")
                        issue("medium", "volume_outlier", m, f"{r['county_category']}: {r['kg']:,.0f} kg, over 5× its busiest usual "
                              f"month ({p90:,.0f} kg, 90th percentile)", r["species_local"])
        # months missing between the first and last return
        have = {(m.year, m.month) for m in ms}
        y, mo = ms[0].year, ms[0].month
        gap: list[str] = []
        while (y, mo) <= (ms[-1].year, ms[-1].month):
            if (y, mo) not in have:
                gap.append(f"{y}-{mo:02d}")
            elif gap:
                issues.append({"severity": "medium", "code": "missing_months", "bmu": bmu, "period": gap[0], "species_local": None,
                               "message": f"No return for {gap[0]}" + (f" to {gap[-1]}" if len(gap) > 1 else ""), "source": None})
                gap = []
            y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)
    return sorted(issues, key=lambda i: (SEVERITY_ORDER[i["severity"]], i["bmu"] or "", i["period"] or "", i["code"]))


def import_workbooks(sources: list, default_bmu: str | None = None) -> ImportResult:
    months, notes = [], []
    for src in sources:
        ms, ns = read_workbook(src, default_bmu)
        months += ms
        notes += ns
    return ImportResult(months=months, issues=check(months), notes=notes)


def report_markdown(res: ImportResult) -> str:
    """A plain report to send back to the county with the import."""
    bmus = sorted({m.bmu for m in res.months})
    periods = sorted(m.period for m in res.months)
    lines = ["# Catch returns import report", "",
             f"- BMUs: {', '.join(reference.bmus()[b]['name'] for b in bmus) or 'none'}",
             f"- Months: {len(res.months)} ({periods[0]} to {periods[-1]})" if periods else "- Months: 0",
             f"- Species rows: {len(res.rows())}",
             f"- Landed weight: {sum(m.total_kg for m in res.months):,.1f} kg as reported", "",
             "## Issues", ""]
    if not res.issues:
        lines.append("No issues found.")
    else:
        lines += ["| Severity | Period | Check | Detail |", "|---|---|---|---|"]
        lines += [f"| {i['severity']} | {i['period'] or ''} | {i['code'].replace('_', ' ')} | {i['message']} |" for i in res.issues]
    if res.notes:
        lines += ["", "## Notes on the files", ""] + [f"- {n}" for n in res.notes]
    return "\n".join(lines) + "\n"
