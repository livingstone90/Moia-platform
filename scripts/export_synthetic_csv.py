"""Write the synthetic dataset to data/synthetic/landings.csv (for inspection in Excel, pandas, etc.)."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone

from ledger.config import DATA_DIR
from ledger.synthetic import as_dicts, generate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--end", help="YYYY-MM-DD (default: now)")
    a = ap.parse_args()
    end = datetime.fromisoformat(a.end).replace(tzinfo=timezone.utc) if a.end else None
    rows = as_dicts(generate(end))
    out = DATA_DIR / "synthetic" / "landings.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {len(rows)} rows to {out}")


if __name__ == "__main__":
    main()
