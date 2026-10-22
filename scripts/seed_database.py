"""Load synthetic records into the database at DATABASE_URL.

Usage: python scripts/seed_database.py [--reset] [--weeks 6]
(The API also seeds automatically on first start when LEDGER_SEED_SYNTHETIC=1.)
"""
from __future__ import annotations

import argparse

from sqlalchemy import delete

from ledger import repository as repo
from ledger.config import get_settings
from ledger.db import Record, make_session_factory
from ledger.synthetic import generate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="delete existing synthetic records first")
    ap.add_argument("--weeks", type=int, default=6)
    a = ap.parse_args()
    s = make_session_factory(get_settings().database_url)()
    if a.reset:
        s.execute(delete(Record).where(Record.synthetic.is_(True)))
    rows = generate(weeks=a.weeks)
    repo.bulk_insert(s, rows)
    s.commit()
    print(f"Inserted {len(rows)} synthetic records")


if __name__ == "__main__":
    main()
