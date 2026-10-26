"""Verified records, each with its source, AI draft, corrections and audit trail."""
import api_client as api
import pandas as pd
import streamlit as st
from common import KINDS, kind_label, media, reference, show_source, species_label

ref = reference()

st.title("Records")
st.caption("Only collector-approved data is stored. Open a record to see where it came from and what was corrected.")

a, b, c = st.columns([1, 2, 1], vertical_alignment="bottom")
fb = a.selectbox("BMU", list(ref["bmus"]), index=None, placeholder="All BMUs", format_func=lambda x: ref["bmus"][x]["name"])
fs = b.pills("Source", KINDS, format_func=kind_label)
synth = c.toggle("Include synthetic", False)

rows = api.get("/records", include_synthetic=synth, limit=2000, **({"bmu": fb} if fb else {}), **({"source": fs} if fs else {}))
if not rows:
    st.info("No records match. Records you approve appear here (turn on synthetic data to see the seeded history).", icon=":material/info:")
    st.stop()

df = pd.DataFrame(rows)
df["species"] = df["species_local"].map(lambda k: species_label(k, ref))
event = st.dataframe(
    df[["id", "landed_at", "bmu", "species", "weight_kg", "price_kes_per_kg", "source", "collector", "corrected", "synthetic"]],
    hide_index=True, on_select="rerun", selection_mode="single-row", key="records_table",
    column_config={"id": st.column_config.NumberColumn("ID", format="%d"),
                   "landed_at": st.column_config.DatetimeColumn("Landed", format="D MMM YYYY, HH:mm"),
                   "bmu": "BMU", "species": "Species",
                   "weight_kg": st.column_config.NumberColumn("Weight", format="%.1f kg"),
                   "price_kes_per_kg": st.column_config.NumberColumn("Price", format="%d KES/kg"),
                   "source": "Source", "collector": "Collector", "corrected": "Corrected", "synthetic": "Synthetic"})
st.caption(f"{len(df):,} records · select a row to open it")

sel = event.selection.rows
if sel:
    r = api.get(f"/records/{int(df.iloc[sel[0]]['id'])}")
    st.subheader(f"Record {r['id']}")
    x, y = st.columns(2, gap="large")
    with x:
        st.markdown("**Approved record**")
        st.json({k: r[k] for k in ["landing_site", "vessel", "crew", "gear", "species_local", "weight_kg", "price_kes_per_kg", "collector"]})
        if r.get("corrections"):
            st.markdown("**Corrections made by the collector**")
            st.json(r["corrections"])
        if r.get("draft"):
            with st.expander("AI draft", icon=":material/smart_toy:"):
                st.json(r["draft"])
    with y:
        rep = r.get("source_report")
        if rep:
            st.markdown(f"**Source** · {kind_label(rep['kind'])} · engine `{rep['engine']}`")
            data = media(rep["id"]) if rep.get("media_path") else None
            show_source(rep["kind"], data=data, text=None if rep["kind"] == "document" else rep.get("text"),
                        ocr_text=rep.get("text") if rep["kind"] == "document" else None)
        st.markdown("**Audit trail**")
        st.dataframe(pd.DataFrame(r["audit"])[["at", "entity", "event"]], hide_index=True)
