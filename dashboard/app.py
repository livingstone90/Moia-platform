"""MOAI Catch Ledger dashboard (Streamlit).

Run the API first, then:  streamlit run dashboard/app.py
All processing (OCR, speech-to-text, extraction, validation) happens in the API;
this app only captures inputs, shows drafts next to their source and lets collectors approve.
Pages live in app_pages/; shared pieces in common.py.
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_client as api  # noqa: E402
from common import reference  # noqa: E402

st.set_page_config(page_title="MOAI Catch Ledger", page_icon=":material/set_meal:", layout="wide")

if not api.healthy():
    st.error("Start it with `uvicorn ledger.api.main:app` or `docker compose up`, then refresh.",
             title=f"The API is not reachable at {api.API_URL}", icon=":material/cloud_off:")
    st.stop()

ref = reference()
with st.sidebar:
    st.markdown("### :material/set_meal: MOAI Catch Ledger")
    st.caption("Kilifi BMU pilot · synthetic data")
    bmu = st.selectbox("BMU", list(ref["bmus"]), format_func=lambda b: ref["bmus"][b]["name"], key="bmu")
    st.selectbox("Signed in as", ref["bmus"][bmu]["collectors"], key="collector")

try:
    pending = len(api.get("/drafts/pending", bmu=bmu))
except api.APIError:
    pending = 0

pages = {
    "Ingest": [
        st.Page("app_pages/capture.py", title="Capture", icon=":material/add_a_photo:", default=True),
        st.Page("app_pages/review.py", title=f"Review queue ({pending})" if pending else "Review queue",
                icon=":material/fact_check:", url_path="review"),
    ],
    "Data": [
        st.Page("app_pages/records.py", title="Records", icon=":material/table_rows:"),
        st.Page("app_pages/insights.py", title="Insights", icon=":material/insights:"),
    ],
    "System": [st.Page("app_pages/reference.py", title="Species reference", icon=":material/menu_book:")],
}
st.navigation(pages).run()

with st.sidebar:
    st.caption(f"API: {api.API_URL}")
