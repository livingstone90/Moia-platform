"""Insights: the county's catch returns (real data) first, then live pilot records, data quality and the BMU summary."""
import api_client as api
import pandas as pd
import plotly.express as px
import streamlit as st
from common import GROUP_COLOR, GROUP_LABEL, SERIES, page_header, reference, show, species_colors, species_label

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SEVERITY = {"high": "🔴 High", "medium": "🟠 Medium", "low": "🔵 Low"}
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ref = reference()


@st.cache_data(ttl=120, show_spinner=False)
def county_rows() -> pd.DataFrame:
    df = pd.DataFrame(api.get("/landings/monthly"))
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["period"] + "-01")
    df["flagged"] = df["flags"].map(bool)
    df["species"] = df["species_local"].map(lambda k: species_label(k, ref))
    df["group"] = df["species_local"].map(lambda k: GROUP_LABEL.get(ref["species"][k]["group"], "Other"))
    return df


def tonnes(kg: float) -> str:
    return f"{kg / 1000:,.1f} t"


def share_change(df: pd.DataFrame, group: str) -> tuple[int, float, int, float] | None:
    by = df.groupby(["year", "group"])["weight_kg"].sum().unstack(fill_value=0)
    if group not in by or len(by) < 2:
        return None
    sh = by[group] / by.sum(axis=1)
    return int(sh.index[0]), sh.iloc[0], int(sh.index[-1]), sh.iloc[-1]


page_header("Insights", "What the landings data says, from the county's monthly catch returns and the pilot's verified records.")
county_tab, pilot_tab, quality_tab, summary_tab = st.tabs(
    [":material/bar_chart: County landings", ":material/sensors: Pilot records", ":material/rule: Data quality",
     ":material/chat: BMU summary"])

# ---- County landings (real data) --------------------------------------------------------------------------------
with county_tab:
    df = county_rows()
    if df.empty:
        st.info("No county returns imported yet. Import the county workbooks under **Data quality**, or run `make import-county`.",
                icon=":material/upload_file:")
    else:
        bmus = sorted(df["bmu"].unique())
        years = sorted(df["year"].unique())
        f1, f2, f3 = st.columns([2, 3, 2], vertical_alignment="bottom")
        pick = f1.selectbox("BMU", bmus, index=bmus.index(st.session_state["bmu"]) if st.session_state.get("bmu") in bmus else 0,
                            format_func=lambda x: ref["bmus"][x]["name"])
        y0, y1 = f2.select_slider("Years", years, value=(years[0], years[-1])) if len(years) > 1 else (years[0], years[0])
        clean = f3.toggle("Leave out flagged rows", True,
                          help="Duplicated or empty months, implausible prices and volume outliers (see Data quality).")
        v = df[(df["bmu"] == pick) & df["year"].between(y0, y1)]
        shown = v[~v["flagged"]] if clean else v
        monthly = shown.groupby("date", as_index=False).agg(kg=("weight_kg", "sum"), value=("value_kes", "sum"))

        # headline numbers: last 12 months vs the 12 before
        end = monthly["date"].max()
        last = monthly[monthly["date"] > end - pd.DateOffset(months=12)]
        prev = monthly[(monthly["date"] <= end - pd.DateOffset(months=12)) & (monthly["date"] > end - pd.DateOffset(months=24))]
        price_last = last["value"].sum() / last["kg"].sum() if last["kg"].sum() else None
        price_prev = prev["value"].sum() / prev["kg"].sum() if prev["kg"].sum() else None
        with st.container(horizontal=True):
            st.metric("Landed, last 12 months", tonnes(last["kg"].sum()), border=True,
                      delta=f"{last['kg'].sum() / prev['kg'].sum() - 1:+.0%} vs year before" if prev["kg"].sum() else None)
            st.metric("Value, last 12 months", f"KSh {last['value'].sum() / 1e6:,.1f} M", border=True,
                      delta=f"{last['value'].sum() / prev['value'].sum() - 1:+.0%} vs year before" if prev["value"].sum() else None)
            st.metric("Average beach price", f"KSh {price_last:,.0f}/kg" if price_last else "–", border=True,
                      delta=f"{price_last / price_prev - 1:+.0%} vs year before" if price_last and price_prev else None)
            st.metric("Months reported", f"{v['period'].nunique()}", border=True,
                      help=f"{end:%b %Y} is the latest month. Missing months are listed under Data quality.")

        # what stands out
        notes = []
        season = monthly.assign(m=monthly["date"].dt.month).groupby("m")["kg"].mean()
        if len(season) >= 6:
            hi, lo = season.idxmax(), season.idxmin()
            notes.append(f"**Strong seasons.** {MONTHS[hi - 1]} averages {tonnes(season[hi])}, {season[hi] / season[lo]:.1f}× "
                         f"{MONTHS[lo - 1]} ({tonnes(season[lo])}).")
        ch = share_change(shown, GROUP_LABEL["pelagic"])
        if ch:
            notes.append(f"**More pelagic fish.** Pelagics were {ch[1]:.0%} of the landed weight in {ch[0]} and {ch[3]:.0%} in {ch[2]}.")
        top = shown.groupby("species")["weight_kg"].sum().sort_values(ascending=False)
        if len(top):
            notes.append(f"**Top species.** {top.index[0]} is {top.iloc[0] / top.sum():.0%} of all landed weight; "
                         f"the top five make up {top.head(5).sum() / top.sum():.0%}.")
        if notes:
            with st.container(border=True):
                st.markdown(":material/lightbulb: **What stands out**")
                for n in notes:
                    st.markdown(f"- {n}")

        g = shown.groupby(["date", "group"], as_index=False)["weight_kg"].sum()
        g["t"] = g["weight_kg"] / 1000
        fig = px.bar(g, x="date", y="t", color="group", title="Monthly landings by species group (tonnes)",
                     color_discrete_map=GROUP_COLOR, category_orders={"group": list(GROUP_LABEL.values())},
                     labels={"t": "tonnes", "date": "Month", "group": "Group"})
        fig.update_traces(marker_line_width=0, hovertemplate="%{x|%b %Y}<br>%{fullData.name}: %{y:,.1f} t<extra></extra>")
        show(fig, st, height=360)

        c1, c2 = st.columns(2, gap="medium")
        s = season.reset_index().rename(columns={"m": "month", "kg": "kg"})
        s["month"] = s["month"].map(lambda m: MONTHS[m - 1])
        s["t"] = s["kg"] / 1000
        fig = px.bar(s, x="month", y="t", title="The average month (tonnes)", color_discrete_sequence=[SERIES[0]],
                     category_orders={"month": MONTHS})
        fig.update_traces(hovertemplate="%{x}: %{y:,.1f} t<extra></extra>")
        show(fig, c1, legend=False)
        c1.caption("Kaskazi (northeast monsoon, about Nov–Mar) brings the high season; Kusi (southeast monsoon, about May–Sep) the low season.")

        t10 = top.head(10).sort_values().reset_index()
        t10["t"] = t10["weight_kg"] / 1000
        fig = px.bar(t10, x="t", y="species", orientation="h", title="Top 10 species by landed weight (tonnes)",
                     color_discrete_sequence=[SERIES[0]])
        fig.update_traces(hovertemplate="%{y}: %{x:,.1f} t<extra></extra>")
        show(fig, c2, legend=False)

        c1, c2 = st.columns(2, gap="medium")
        yr = shown.groupby(["year", "group"], as_index=False)["weight_kg"].sum()
        yr["share"] = yr["weight_kg"] / yr.groupby("year")["weight_kg"].transform("sum")
        yr["year"] = yr["year"].astype(str)
        fig = px.bar(yr, x="year", y="share", color="group", title="Catch mix by year (share of weight)",
                     color_discrete_map=GROUP_COLOR, category_orders={"group": list(GROUP_LABEL.values())})
        fig.update_traces(marker_line_width=0, hovertemplate="%{x} · %{fullData.name}: %{y:.0%}<extra></extra>")
        show(fig, c1, pct=True)

        pr = shown.dropna(subset=["value_kes"]).groupby("year", as_index=False).agg(kg=("weight_kg", "sum"), value=("value_kes", "sum"))
        pr["price"] = pr["value"] / pr["kg"]
        pr["year"] = pr["year"].astype(str)
        fig = px.line(pr, x="year", y="price", markers=True, title="Average beach price (KSh per kg, all species)",
                      color_discrete_sequence=[SERIES[0]])
        fig.update_traces(hovertemplate="%{x}: KSh %{y:,.0f}/kg<extra></extra>")
        show(fig, c2, legend=False)
        st.caption(f"Years with missing months (for example 2022) are partial; shares and prices are still comparable, totals are not. "
                   f"{'Flagged rows are left out.' if clean else 'All rows shown, including flagged ones.'}")

        with st.expander("Follow one species over time", icon=":material/show_chart:"):
            names = top.index.tolist()
            sel = st.multiselect("Species", names, default=names[:3], max_selections=5)
            sp = shown[shown["species"].isin(sel)].groupby(["date", "species"], as_index=False)["weight_kg"].sum()
            fig = px.line(sp, x="date", y="weight_kg", color="species", markers=True, color_discrete_map=species_colors(names),
                          labels={"weight_kg": "kg", "date": "Month", "species": "Species"})
            fig.update_traces(hovertemplate="%{x|%b %Y} · %{fullData.name}: %{y:,.0f} kg<extra></extra>")
            show(fig, st)

        with st.expander("Monthly figures", icon=":material/table:"):
            tbl = shown[["period", "species", "county_category", "weight_kg", "price_kes_per_kg", "value_kes"]].sort_values(["period", "species"])
            st.dataframe(tbl, hide_index=True, width="stretch", column_config={
                "period": "Month", "species": "Species", "county_category": "As written by the county",
                "weight_kg": st.column_config.NumberColumn("Weight", format="%,.0f kg"),
                "price_kes_per_kg": st.column_config.NumberColumn("Price", format="KSh %,.0f/kg"),
                "value_kes": st.column_config.NumberColumn("Value", format="KSh %,.0f")})
            st.download_button("Download CSV", tbl.to_csv(index=False), f"{pick}_monthly_landings.csv", "text/csv",
                               icon=":material/download:")

# ---- Pilot records (live capture; synthetic history until collectors start) ----------------------------------------
with pilot_tab:
    f1, f2, f3 = st.columns([2, 2, 2], vertical_alignment="bottom")
    pilots = [k for k, b in ref["bmus"].items() if b["collectors"]]
    pick = f1.multiselect("BMUs", pilots, default=pilots, format_func=lambda x: ref["bmus"][x]["name"])
    weeks = f2.select_slider("Period", [4, 6, 8, 12], value=6, format_func=lambda w: f"Last {w} weeks")
    synth = f3.toggle("Include synthetic records", True, help="Seeded demo history. Turn off to see only real approved records.")
    if synth:
        st.caption(":orange[:material/science:] Includes synthetic demo records. Real figures are on the County landings tab.")
    d = api.get("/dashboard", weeks=weeks, include_synthetic=synth)
    pdf = pd.DataFrame(api.get("/records", include_synthetic=synth, limit=20000))
    if pdf.empty or not pick:
        st.info("No verified records yet. Capture and approve landings, or include the synthetic records.", icon=":material/info:")
    else:
        pdf["landed_at"] = pd.to_datetime(pdf["landed_at"], utc=True, format="ISO8601")
        pdf["verified_at"] = pd.to_datetime(pdf["verified_at"], utc=True, format="ISO8601")
        pdf = pdf[(pdf["landed_at"] >= pd.Timestamp.now(tz="UTC") - pd.Timedelta(weeks=weeks)) & pdf["bmu"].isin(pick)].copy()
        pdf["week"] = pdf["landed_at"].dt.tz_localize(None).dt.to_period("W").dt.start_time
        pdf["species"] = pdf["species_local"].map(lambda k: species_label(k, ref))
        pdf["bmu_name"] = pdf["bmu"].map(lambda b: ref["bmus"][b]["name"])
        live = pdf[pdf["source"] != "document"]
        hours = (live["verified_at"] - live["landed_at"]).dt.total_seconds() / 3600
        with st.container(horizontal=True):
            st.metric("Verified records", f"{len(pdf):,}", border=True)
            st.metric("Fish recorded", tonnes(pdf["weight_kg"].sum()), border=True)
            st.metric("Landing → verified", f"{hours.median():.1f} h" if len(hours) else "–", border=True,
                      help="Median time from landing to approval. The paper route takes about 4–8 weeks.")
            st.metric("Drafts corrected", f"{pdf['corrected'].mean():.0%}" if len(pdf) else "–", border=True,
                      help="Share of AI drafts a collector had to correct before approving.")

        for w in d.get("early_warnings", []):
            if w["bmu"] in pick:
                st.warning(f"**Early warning:** {w['species']} ({w['species_local']}) catch per fisher at {ref['bmus'][w['bmu']]['name']} "
                           f"fell from {w['cpue_before']} to {w['cpue_after']} kg ({w['change_pct']}% trend). Check before acting.",
                           icon=":material/trending_down:")

        order = pdf.groupby("species")["weight_kg"].sum().sort_values(ascending=False).index.tolist()
        keep = order[:7]
        pdf["species_top"] = pdf["species"].where(pdf["species"].isin(keep), "Other")
        wk = pdf.groupby(["week", "species_top"], as_index=False)["weight_kg"].sum()
        fig = px.bar(wk, x="week", y="weight_kg", color="species_top", title="Weekly landings by species (kg)",
                     color_discrete_map=species_colors(keep), category_orders={"species_top": keep + ["Other"]})
        fig.update_traces(marker_line_width=0, hovertemplate="Week of %{x|%d %b}<br>%{fullData.name}: %{y:,.0f} kg<extra></extra>")
        show(fig, st, height=340)

        c1, c2 = st.columns(2, gap="medium")
        top4 = order[:4]
        pr = pdf[pdf["species"].isin(top4)].groupby(["week", "species"], as_index=False)["price_kes_per_kg"].mean()
        fig = px.line(pr, x="week", y="price_kes_per_kg", color="species", markers=True, title="Beach price, top 4 species (KSh/kg)",
                      color_discrete_map=species_colors(keep))
        fig.update_traces(hovertemplate="Week of %{x|%d %b} · %{fullData.name}: KSh %{y:,.0f}<extra></extra>")
        show(fig, c1)
        cp = pdf.dropna(subset=["crew"]).groupby(["week", "bmu_name"]).agg(kg=("weight_kg", "sum"), crew=("crew", "sum")).reset_index()
        cp["cpue"] = cp["kg"] / cp["crew"]
        fig = px.line(cp, x="week", y="cpue", color="bmu_name", markers=True, title="Catch per fisher per trip (kg)",
                      color_discrete_sequence=SERIES)
        fig.update_traces(hovertemplate="Week of %{x|%d %b} · %{fullData.name}: %{y:.1f} kg<extra></extra>")
        show(fig, c2)

        with st.expander("How the data came in", icon=":material/input:"):
            c1, c2 = st.columns(2, gap="medium")
            src = pdf["source"].value_counts().rename_axis("source").reset_index(name="records")
            fig = px.bar(src, x="records", y="source", orientation="h", title="Records by input type", color_discrete_sequence=[SERIES[0]])
            show(fig, c1, legend=False, height=260)
            cr = pdf.groupby("week", as_index=False)["corrected"].mean()
            fig = px.line(cr, x="week", y="corrected", markers=True, title="Share of drafts corrected", color_discrete_sequence=[SERIES[0]])
            show(fig, c2, legend=False, pct=True, height=260)

# ---- Data quality ----------------------------------------------------------------------------------------------------
with quality_tab:
    try:
        imp = api.get("/landings/imports/latest")
    except api.APIError:
        imp = None
    if not imp:
        st.info("No county workbooks imported yet.", icon=":material/info:")
    else:
        issues = pd.DataFrame(imp["issues"])
        st.caption(f"Latest import: {len(imp['files'])} workbook(s), {imp['months']} months, {imp['rows']:,} species rows, "
                   f"by {imp['imported_by']}. Checks only flag; figures are kept as the county reported them.")
        with st.container(horizontal=True):
            for sev, label in [("high", "High"), ("medium", "Medium"), ("low", "Low")]:
                n = int((issues["severity"] == sev).sum()) if not issues.empty else 0
                st.metric(f"{label} issues", n, border=True)
        if issues.empty:
            st.success("No issues found.", icon=":material/check_circle:")
        else:
            issues["sev"] = issues["severity"].map(SEVERITY)
            issues["check"] = issues["code"].str.replace("_", " ").str.capitalize()
            issues["source"] = issues["source"].fillna("")
            issues["rank"] = issues["severity"].map({"high": 0, "medium": 1, "low": 2})
            st.dataframe(issues.sort_values(["rank", "period"])[["sev", "period", "check", "message", "source"]], hide_index=True,
                         width="stretch", column_config={"sev": "Severity", "period": "Month", "check": "Check", "message": "Detail",
                                                         "source": "Workbook / sheet"})
        for n in imp["notes"]:
            st.caption(n)

    with st.expander("Import county workbooks", icon=":material/upload_file:"):
        files = st.file_uploader("Catch-return workbooks (.xlsx)", type=["xlsx"], accept_multiple_files=True)
        a, b = st.columns(2)
        bmu = a.selectbox("BMU (when the workbook does not say)", list(ref["bmus"]), index=None, placeholder="Read from the workbook",
                          format_func=lambda x: ref["bmus"][x]["name"])
        dry = b.toggle("Check only, do not store", False)
        if st.button("Import", type="primary", icon=":material/upload:", disabled=not files):
            form = {"imported_by": st.session_state.get("collector") or "dashboard", "dry_run": str(dry).lower()} | ({"bmu": bmu} if bmu else {})
            try:
                with st.spinner("Reading workbooks…"):
                    res = api.post_files("/landings/import", "files", [(f.name, f.getvalue(), XLSX) for f in files], form)
                county_rows.clear()
                st.success(f"{'Checked' if dry else 'Imported'} {res['months']} months, {res['rows']} rows, {len(res['issues'])} issues.",
                           icon=":material/check_circle:")
                st.download_button("Download the quality report", res["report_markdown"], "import_report.md", "text/markdown",
                                   icon=":material/download:")
            except api.APIError as exc:
                st.error(str(exc), icon=":material/error:")

# ---- BMU summary -----------------------------------------------------------------------------------------------------
with summary_tab:
    sb = st.session_state["bmu"]
    st.caption(f"The weekly message sent back to **{ref['bmus'][sb]['name']}** (change the BMU in the sidebar).")
    synth_s = st.toggle("Include synthetic records", True, key="summary_synth")
    summ = api.get(f"/summary/{sb}", include_synthetic=synth_s)
    c1, c2 = st.columns(2, gap="medium")
    with c1.container(border=True):
        st.markdown("**Kiswahili**")
        st.text(summ["sw"])
    with c2.container(border=True):
        st.markdown("**English**")
        st.text(summ["en"])
    st.download_button("Download verified records (CSV)", api.get_text("/export.csv", include_synthetic=synth_s),
                       file_name="kilifi_verified_landings.csv", mime="text/csv", icon=":material/download:")

