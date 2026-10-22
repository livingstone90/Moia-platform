from datetime import datetime, timezone

import pandas as pd

from ledger.analytics.forecast import compare, last_value, linear_trend, moving_average
from ledger.analytics.metrics import dashboard
from ledger.analytics.summary import weekly_summary
from ledger.synthetic import as_dicts, generate

END = datetime(2026, 10, 13, tzinfo=timezone.utc)


def test_synthetic_data_shape():
    rows = generate(END)
    assert 450 < len(rows) < 750 and all(r["synthetic"] for r in rows)


def test_dashboard_detects_planted_decline():
    d = dashboard(as_dicts(generate(END)), now=END)
    assert any(a["bmu"] == "takaungu" and a["species_local"] == "pono" for a in d["early_warnings"])


def test_weekly_summary_has_both_languages():
    s = weekly_summary(as_dicts(generate(END)), "takaungu", now=END)
    assert s["sw"].startswith("Muhtasari") and s["en"].startswith("Weekly summary") and s["stats"]["kg"] > 0


def test_go_live_rule():
    res = compare(pd.Series([10, 9, 8, 7, 6, 5, 4.0]), [moving_average(3), linear_trend], baseline=last_value)
    assert res["best"]["model"] == "linear_trend" and res["go_live"]
