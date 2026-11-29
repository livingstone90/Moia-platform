"""Import county BMU catch-return workbooks (.xlsx) into the database and write the data-quality report.

    python scripts/import_county_workbooks.py "data/county data"                 # every .xlsx in the folder
    python scripts/import_county_workbooks.py file1.xlsx file2.xlsx --dry-run    # checks only, nothing stored
    python scripts/import_county_workbooks.py "data/county data" --report import_report.md

Uses DATABASE_URL like the API. Re-importing a file replaces its earlier rows.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ledger import county_import, reference
from ledger import repository as repo
from ledger.config import get_settings
from ledger.db import make_session_factory


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+", type=Path, help="workbooks, or folders holding them")
    ap.add_argument("--bmu", choices=sorted(reference.bmus()), help="BMU of the workbooks when the file does not say")
    ap.add_argument("--by", default="county import script", help="who is importing (kept in the audit trail)")
    ap.add_argument("--dry-run", action="store_true", help="run the checks and print the report, store nothing")
    ap.add_argument("--report", type=Path, help="also write the report to this Markdown file")
    a = ap.parse_args()

    files = sorted(f for p in a.paths for f in (p.glob("*.xlsx") if p.is_dir() else [p]) if not f.name.startswith("~$"))
    if not files:
        sys.exit("No .xlsx workbooks found")
    res = county_import.import_workbooks(files, default_bmu=a.bmu)
    report = county_import.report_markdown(res)
    sys.stdout.reconfigure(encoding="utf-8")
    print(report)
    if a.report:
        a.report.write_text(report, encoding="utf-8")
        print(f"Report written to {a.report}")
    if a.dry_run:
        print("Dry run: nothing stored")
        return
    with make_session_factory(get_settings().database_url)() as s:
        imp = repo.store_import(s, res, a.by)
        s.commit()
        print(f"Stored import {imp.id}: {imp.rows} rows from {len(imp.files)} files")


if __name__ == "__main__":
    main()
