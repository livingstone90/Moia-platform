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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import api_client as api  # noqa: E402
from common import reference  # noqa: E402

st.set_page_config(page_title="MOAI Catch Ledger", page_icon=str(HERE / "assets" / "icon.svg"), layout="wide")
st.logo(str(HERE / "assets" / "logo.svg"), icon_image=str(HERE / "assets" / "icon.svg"), size="large")

if not api.healthy():
    st.error("Start it with `docker compose up` (or `uvicorn ledger.api.main:app`), then refresh this page.",
             title=f"The API is not reachable at {api.API_URL}", icon=":material/cloud_off:")
    st.stop()

ref = reference()
pilots = [k for k, b in ref["bmus"].items() if b["collectors"]]
if st.session_state.get("bmu") not in pilots:
    st.session_state["bmu"] = "kilifi_central" if "kilifi_central" in pilots else pilots[0]

try:
    pending = len(api.get("/drafts/pending", bmu=st.session_state["bmu"]))
except api.APIError:
    pending = 0

pages = {
    "Overview": [
        st.Page("app_pages/insights.py", title="Insights", icon=":material/monitoring:", default=True),
    ],
    "Field work": [
        st.Page("app_pages/capture.py", title="Capture", icon=":material/add_a_photo:", url_path="capture"),
        st.Page("app_pages/review.py", title=f"Review queue · {pending}" if pending else "Review queue",
                icon=":material/fact_check:", url_path="review"),
    ],
    "Data": [
        st.Page("app_pages/records.py", title="Records", icon=":material/table_rows:", url_path="records"),
        st.Page("app_pages/reference.py", title="Species reference", icon=":material/menu_book:", url_path="species"),
    ],
}
nav = st.navigation(pages)

with st.sidebar:
    st.space("small")
    with st.container(border=True):
        st.markdown(":material/person: **Working as**")
        bmu = st.selectbox("BMU", pilots, format_func=lambda b: ref["bmus"][b]["name"], key="bmu")
        if st.session_state.get("collector") not in ref["bmus"][bmu]["collectors"]:
            st.session_state.pop("collector", None)
        st.selectbox("Collector", ref["bmus"][bmu]["collectors"], key="collector")
    with st.expander("System status", icon=":material/dns:"):
        st.caption(f":green[:material/check_circle:] API connected · {api.API_URL}")
        try:
            for m in api.get("/models"):
                mark = ":green[:material/check_circle:]" if m["ready"] else ":orange[:material/error:]"
                st.caption(f"{mark} {m['stage'].replace('_', ' ').capitalize()}: {m['engine']}")
        except api.APIError:
            st.caption("Model status unavailable")

nav.run()
