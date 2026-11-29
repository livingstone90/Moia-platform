"""County catch-return workbooks: both layouts, the data-quality checks, and the import endpoint. Workbooks are built here."""
import io

import openpyxl
import pytest

from ledger.county_import import import_workbooks

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SPECIES = [("Rabbit fish", "Tafi", "Siganus spp."), ("Little Mackerel", "Una/Mbono", "Rastrelliger kanagurta"),
           ("Crabs", "Kaa", "Scylla serrata")]


def month_sheet(wb, name, rows, grand_total=None, header_bmu="KILIFI CENTRAL"):
    """Financial-year layout: one sheet per month, KGS / KSHS (price) / VALUE, a second BMU block left empty."""
    ws = wb.create_sheet(name)
    ws.append([None, None, "BMU", header_bmu, None, None, "MNARANI"])
    ws.append([None, None, None, "KGS", "KSHS", "VALUE", "KGS", "KSHS", "VALUE"])
    ws.append(["Common name", "Local name", "Scientific Names"])
    ws.append(["Demersal"])
    for (common, local, sci), (kg, price) in zip(SPECIES, rows):
        ws.append([common, local, sci, kg, price, kg * price])
    ws.append(["TOTAL", None, None, sum(kg for kg, _ in rows)])
    ws.append(["GRAND TOTAL", None, None, grand_total if grand_total is not None else sum(kg for kg, _ in rows)])


def fy_workbook(sheets) -> bytes:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for args in sheets:
        month_sheet(wb, *args[:2], **args[2] if len(args) > 2 else {})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def calendar_workbook() -> bytes:
    """2021 layout: one sheet, months across, KGS + KSHS where KSHS is the value."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "2021"
    ws.append(["KILIFI CENTRAL BMU FISH LANDINGS FOR 2021"])
    ws.append([None, None, None, "JANUARY", None, "FEBRUARY", None, "TOTAL"])
    ws.append([None, None, None, "KGS", "KSHS", "KGS", "KSHS", "KGS", "KSHS"])
    ws.append(["Common name", "Local name", "Scientific Names"])
    ws.append(["Rabbit fish", "Tafi", "Siganus spp.", 100, 30000, 0, 0, 100, 30000])
    ws.append(["Little Mackerel", "Una/Mbono", "Rastrelliger kanagurta", 400, 80000, 0, 0, 400, 80000])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def codes(res):
    return {(i["code"], i["period"]) for i in res.issues}


def test_financial_year_months_and_checks():
    data = fy_workbook([("JULY", [(120, 300), (900, 250), (0, 0)]),
                        ("AUGUST", [(120, 300), (900, 250), (0, 0)]),                       # copy of July
                        ("OCTOBER", [(80, 350), (700, 250), (3000, 2000)], {"grand_total": 900}),
                        ("JANUARY", [(60, 300), (500, 250), (0, 0)], {"header_bmu": "TAKAUNGU"})])
    res = import_workbooks([("KCBMU CATCH DATA 2024-2025.xlsx", data)])
    assert [m.period for m in res.months] == ["2024-07", "2024-08", "2024-10", "2025-01"]
    assert {m.bmu for m in res.months} == {"kilifi_central"}          # the empty MNARANI blocks are skipped
    assert res.months[0].rows[1]["species_local"] == "una"
    assert {("duplicate_month", "2024-08"), ("total_mismatch", "2024-10"), ("price_out_of_range", "2024-10"),
            ("missing_months", "2024-09"), ("missing_months", "2024-11")} <= codes(res)
    assert any("headed Takaungu BMU" in n for n in res.notes)          # January block headed with another BMU
    crab = next(r for r in res.months[2].rows if r["species_local"] == "kaa")
    assert crab["flags"] == ["price_out_of_range"] and crab["kg"] == 3000      # flagged, never changed


def test_calendar_layout_derives_price_and_flags_empty_month():
    res = import_workbooks([("KCBMU CATCH DATA 2021.xlsx", calendar_workbook())])
    assert [m.period for m in res.months] == ["2021-01", "2021-02"]               # the TOTAL column is not a month
    assert res.months[0].rows[0]["price_kes_per_kg"] == 300
    assert ("empty_month", "2021-02") in codes(res)


@pytest.mark.parametrize("dry_run", [True, False])
def test_import_endpoint(client, dry_run):
    data = fy_workbook([("JULY", [(120, 300), (900, 250), (0, 0)])])
    r = client.post("/landings/import", data={"imported_by": "County office", "dry_run": str(dry_run).lower()},
                    files=[("files", ("KCBMU CATCH DATA 2024-2025.xlsx", data, XLSX))])
    assert r.status_code == 200 and r.json()["rows"] == 3 and "# Catch returns import report" in r.json()["report_markdown"]
    rows = client.get("/landings/monthly", params={"bmu": "kilifi_central"}).json()
    assert len(rows) == (0 if dry_run else 3)
    if not dry_run:   # importing the same file again replaces its rows
        client.post("/landings/import", data={"imported_by": "County office"}, files=[("files", ("KCBMU CATCH DATA 2024-2025.xlsx", data, XLSX))])
        assert len(client.get("/landings/monthly").json()) == 3
        assert client.get("/landings/imports/latest").json()["rows"] == 3


def test_import_rejects_other_files(client):
    r = client.post("/landings/import", data={"imported_by": "x"}, files=[("files", ("notes.txt", b"hello", "text/plain"))])
    assert r.status_code == 422
