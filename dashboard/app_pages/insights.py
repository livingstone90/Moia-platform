"""Insights for Kilifi County and the BMUs: landings, prices, catch per fisher, early warnings and weekly summaries."""
import api_client as api
import pandas as pd
import plotly.express as px
import streamlit as st
from common import reference, species_label

PALETTE = ["#16707F", "#13294B", "#C9772E", "#6F9A3B", "#8C6BB1", "#9AA8B3", "#B9502F", "#4C8DAE"]
ref = reference()

st.title("Insights")
st.caption("What the verified records show, and the weekly summary returned to each BMU.")
a, b, c = st.columns([1, 1, 2])
weeks = a.slider("Weeks", 4, 12, 6)
synth = b.toggle("Include synthetic data", True)
pick = c.multiselect("BMUs", list(ref["bmus"]), default=list(ref["bmus"]), format_func=lambda x: ref["bmus"][x]["name"])
d = api.get("/dashboard", weeks=weeks, include_synthetic=synth)
df = pd.DataFrame(api.get("/records", include_synthetic=synth, limit=20000))
if df.empty or not d.get("records"):
    st.info("No records yet. Upload or enter data first, or enable synthetic data.")
    st.stop()
df["landed_at"] = pd.to_datetime(df["landed_at"], utc=True, format="ISO8601")
df["verified_at"] = pd.to_datetime(df["verified_at"], utc=True, format="ISO8601")
start = pd.Timestamp.now(tz="UTC") - pd.Timedelta(weeks=weeks)
df = df[(df["landed_at"] >= start) & (df["bmu"].isin(pick))].copy()
df["week"] = df["landed_at"].dt.tz_localize(None).dt.to_period("W").dt.start_time
df["species"] = df["species_local"].map(lambda k: species_label(k, ref))
df["bmu_name"] = df["bmu"].map(lambda b: ref["bmus"][b]["name"])

k1, k2, k3, k4, k5 = st.columns(5)
live = df[df["source"] != "document"]
hours = (live["verified_at"] - live["landed_at"]).dt.total_seconds() / 3600
k1.metric("Verified records", f"{len(df):,}")
k2.metric("Fish recorded", f"{df['weight_kg'].sum() / 1000:,.1f} t")
k3.metric("Landing → verified (median)", f"{hours.median():.1f} h", help="Paper route: about 4–8 weeks")
k4.metric("AI drafts corrected", f"{df['corrected'].mean():.0%}")
k5.metric("Active collectors", df["collector"].nunique())

for w in d.get("early_warnings", []):
    if w["bmu"] in pick:
        st.warning(f"**Early warning for review:** {w['species']} ({w['species_local']}) catch per fisher at "
                   f"{ref['bmus'][w['bmu']]['name']} fell from {w['cpue_before']} to {w['cpue_after']} kg "
                   f"({w['change_pct']}% trend over the window).")

c1, c2 = st.columns([3, 2])
wk = df.groupby(["week", "species"], as_index=False)["weight_kg"].sum()
c1.plotly_chart(px.bar(wk, x="week", y="weight_kg", color="species", title="Weekly landings by species (kg)",
                       color_discrete_sequence=PALETTE, labels={"weight_kg": "kg", "week": ""}), width="stretch")
zones = df.groupby("bmu", as_index=False)["weight_kg"].sum()
zones["lat"] = zones["bmu"].map(lambda b: ref["bmus"][b]["zone_centroid"]["lat"])
zones["lon"] = zones["bmu"].map(lambda b: ref["bmus"][b]["zone_centroid"]["lon"])
zones["name"] = zones["bmu"].map(lambda b: ref["bmus"][b]["name"])
fig = px.scatter_map(zones, lat="lat", lon="lon", size="weight_kg", hover_name="name", size_max=40, zoom=9,
                     color_discrete_sequence=["#16707F"], title="Catch by BMU zone (aggregated, no fishing spots)")
fig.update_layout(map_style="carto-positron", margin=dict(l=0, r=0, t=40, b=0))
c2.plotly_chart(fig, width="stretch")

c1, c2 = st.columns(2)
top = df["species_local"].value_counts().head(4).index
pr = df[df["species_local"].isin(top)].groupby(["week", "species"], as_index=False)["price_kes_per_kg"].mean()
c1.plotly_chart(px.line(pr, x="week", y="price_kes_per_kg", color="species", markers=True, title="Average beach price (KES/kg)",
                        color_discrete_sequence=PALETTE, labels={"price_kes_per_kg": "KES/kg", "week": ""}), width="stretch")
cp = df.dropna(subset=["crew"]).groupby(["week", "bmu_name"]).agg(kg=("weight_kg", "sum"), crew=("crew", "sum")).reset_index()
cp["cpue"] = cp["kg"] / cp["crew"]
c2.plotly_chart(px.line(cp, x="week", y="cpue", color="bmu_name", markers=True, title="Catch per fisher per trip (kg)",
                        color_discrete_sequence=PALETTE, labels={"cpue": "kg per fisher", "week": "", "bmu_name": "BMU"}), width="stretch")

c1, c2 = st.columns(2)
src = df["source"].value_counts().rename_axis("source").reset_index(name="records")
c1.plotly_chart(px.bar(src, x="source", y="records", title="How data came in", color_discrete_sequence=["#13294B"]), width="stretch")
cr = df.groupby("week", as_index=False)["corrected"].mean()
c2.plotly_chart(px.line(cr, x="week", y="corrected", markers=True, title="Share of AI drafts corrected by collectors",
                        color_discrete_sequence=["#C9772E"], labels={"corrected": "share corrected", "week": ""}).update_yaxes(tickformat=".0%"),
                width="stretch")

st.subheader("Weekly summary sent to the BMU")
sb = st.selectbox("BMU summary", list(ref["bmus"]), format_func=lambda x: ref["bmus"][x]["name"])
summ = api.get(f"/summary/{sb}", include_synthetic=synth)
s1, s2 = st.columns(2)
s1.text_area("Swahili", summ["sw"], height=230, disabled=True)
s2.text_area("English", summ["en"], height=230, disabled=True)
st.download_button("Download CSV export for the county", api.get_text("/export.csv", include_synthetic=synth),
                   file_name="kilifi_verified_landings.csv", mime="text/csv")
