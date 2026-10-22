"""MOAI Catch Ledger dashboard (Streamlit).

Run the API first, then:  streamlit run dashboard/app.py
All processing (OCR, speech-to-text, extraction, validation) happens in the API;
this app only uploads, displays and lets collectors approve.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, time, timezone
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api_client as api  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "samples"
PALETTE = ["#16707F", "#13294B", "#C9772E", "#6F9A3B", "#8C6BB1", "#9AA8B3", "#B9502F", "#4C8DAE"]

st.set_page_config(page_title="MOAI Catch Ledger", page_icon="🐟", layout="wide")


# ---------------------------------------------------------------- helpers
@st.cache_data(ttl=300)
def reference() -> dict:
    return api.get("/reference")


def species_label(key: str | None, ref: dict) -> str:
    if not key:
        return "Choose species"
    sp = ref["species"].get(key)
    return f"{key.capitalize()} ({sp['english']})" if sp else key


def show_error(exc: Exception):
    st.error(str(exc))


def render_drafts(drafts: list[dict], ref: dict, collector: str, key: str):
    """Editable review card per draft: flagged fields are listed, collector corrects and approves."""
    done: set = st.session_state.setdefault(f"done_{key}", set())
    sites = [b["landing_site"] for b in ref["bmus"].values()]
    sp_keys = list(ref["species"])
    gears = list(ref["gear"])
    for item in drafts:
        did, d, flags = item["draft_id"], item["draft"], item.get("flags", {})
        with st.container(border=True):
            head = f"Draft {did}" + (f" · row {d['row']}" if d.get("row") else "") + (f" · {d['date']}" if d.get("date") else "")
            c1, c2 = st.columns([3, 1])
            c1.markdown(f"**{head}**")
            if did in done:
                c2.success("Saved")
                continue
            c2.markdown(":orange[**%d to confirm**]" % len(flags) if flags else ":green[**Checks passed**]")
            if flags:
                st.warning(" · ".join(f"**{k}**: {v}" for k, v in flags.items()))
            if d.get("note"):
                st.caption(d["note"])
            with st.form(f"form_{key}_{did}"):
                a, b, c, e = st.columns(4)
                site = a.selectbox("Landing site", [""] + sites, index=(sites.index(d["landing_site"]) + 1) if d.get("landing_site") in sites else 0)
                vessel = b.text_input("Boat", d.get("vessel") or "")
                crew = c.number_input("Crew", min_value=0, max_value=30, value=d.get("crew"), step=1)
                gear = e.selectbox("Gear", [""] + gears, index=(gears.index(d["gear"]) + 1) if d.get("gear") in gears else 0)
                a, b, c, e = st.columns(4)
                sp = a.selectbox("Species", [""] + sp_keys, index=(sp_keys.index(d["species_local"]) + 1) if d.get("species_local") in sp_keys else 0,
                                 format_func=lambda k: species_label(k, ref))
                kg = b.number_input("Weight (kg)", min_value=0.0, value=d.get("weight_kg"), step=0.5)
                price = c.number_input("Price (KES/kg)", min_value=0.0, value=d.get("price_kes_per_kg"), step=10.0)
                date = e.text_input("Date (dd/mm/yy)", d.get("date") or "") if d.get("date") is not None else None
                ok_btn, discard_btn = st.columns([1, 5])
                approve = ok_btn.form_submit_button("Approve", type="primary")
                discard = discard_btn.form_submit_button("Discard")
            if approve:
                new = {"landing_site": site or None, "vessel": vessel or None, "crew": int(crew) if crew is not None else None,
                       "gear": gear or None, "species_local": sp or None, "weight_kg": kg, "price_kes_per_kg": price}
                if date is not None:
                    new["date"] = date or None
                changed = {k: v for k, v in new.items() if v != d.get(k) and not (v is None and d.get(k) in (None, ""))}
                try:
                    r = api.post_json(f"/drafts/{did}/approve", {"approved_by": collector, "fields": changed})
                    done.add(did)
                    st.success(f"Saved as record {r['record_id']}" + (f" with corrections to {', '.join(r['corrections'])}" if r["corrected"] else ""))
                    st.rerun()
                except api.APIError as exc:
                    show_error(exc)
            if discard:
                try:
                    api.post_form(f"/drafts/{did}/discard", {"by": collector})
                    done.add(did)
                    st.rerun()
                except api.APIError as exc:
                    show_error(exc)


def show_result(res: dict, ref: dict, collector: str):
    st.divider()
    st.subheader("Draft records")
    st.caption(f"Processed by: `{res['engine']}` · report {res['report_id']}. Nothing is stored until approved.")
    if res.get("transcript"):
        st.info(f"Transcript: “{res['transcript']}”")
    if res.get("ocr_text"):
        with st.expander("OCR text"):
            st.code(res["ocr_text"])
    render_drafts(res["drafts"], ref, collector, key=f"r{res['report_id']}")


def submit(path: str, field: str, name: str, data: bytes, mime: str, bmu: str, collector: str):
    with st.spinner("Processing with the models…"):
        try:
            st.session_state["result"] = api.post_file(path, field, name, data, mime, {"collector": collector, "bmu": bmu})
        except api.APIError as exc:
            st.session_state.pop("result", None)
            show_error(exc)


# ---------------------------------------------------------------- sidebar
st.sidebar.title("🐟 MOAI Catch Ledger")
st.sidebar.caption("Kilifi BMU pilot · synthetic data")
if not api.healthy():
    st.error(f"The API is not reachable at {api.API_URL}. Start it with `uvicorn ledger.api.main:app` "
             "or `docker compose up`, then refresh.")
    st.stop()
ref = reference()
page = st.sidebar.radio("Menu", ["Upload", "Data collection", "Review queue", "Dashboard", "Records", "Models"])
st.sidebar.divider()
bmu = st.sidebar.selectbox("BMU", list(ref["bmus"]), format_func=lambda b: ref["bmus"][b]["name"])
collector = st.sidebar.selectbox("Signed in as", ref["bmus"][bmu]["collectors"])
st.sidebar.caption(f"API: {api.API_URL}")


# ---------------------------------------------------------------- pages
if page == "Upload":
    st.header("Upload")
    st.caption("Send a photo, a document for OCR, a voice note or a text message. The API runs the models and returns draft records for review.")
    t_photo, t_doc, t_audio, t_text = st.tabs(["Catch photo", "Document (OCR)", "Audio", "Text message"])

    with t_photo:
        f = st.file_uploader("Catch photo", type=["jpg", "jpeg", "png", "webp"], key="photo")
        if f:
            st.image(f, width=320)
            if st.button("Process photo", type="primary"):
                submit("/reports/photo", "image", f.name, f.getvalue(), f.type or "image/jpeg", bmu, collector)

    with t_doc:
        src = st.radio("Source", ["Upload a file", "Sample: printed catch sheet", "Sample: handwritten logbook page"], horizontal=True)
        name = data = None
        if src == "Upload a file":
            f = st.file_uploader("Catch sheet or logbook page (image)", type=["png", "jpg", "jpeg", "webp"], key="doc")
            if f:
                name, data = f.name, f.getvalue()
        else:
            p = SAMPLES / ("catch_sheet_printed.png" if "printed" in src else "log_page_handwritten.png")
            name, data = p.name, p.read_bytes()
            if "handwritten" in src:
                st.caption("Handwriting needs the vision LLM OCR engine (see Models). Tesseract reads printed sheets.")
        if data:
            st.image(data, width=560)
            if st.button("Run OCR", type="primary"):
                submit("/reports/document", "image", name, data, "image/png", bmu, collector)

    with t_audio:
        mode = st.radio("Source", ["Sample voice note", "Record now", "Upload a file"], horizontal=True)
        name = data = None
        if mode == "Sample voice note":
            notes = json.loads((SAMPLES / "voice_notes.json").read_text(encoding="utf-8"))
            n = st.selectbox("Sample", notes, format_func=lambda x: f"{x['id']} · {ref['bmus'][x['bmu']]['name']}")
            st.markdown(f"Swahili: *{n['transcript_sw']}*  \nEnglish: {n['translation_en']}")
            name, data = f"{n['id']}.wav", (SAMPLES / "audio" / f"{n['id']}.wav").read_bytes()
        elif mode == "Record now":
            rec = st.audio_input("Record a voice note")
            if rec:
                name, data = "recording.wav", rec.getvalue()
        else:
            f = st.file_uploader("Audio file", type=["wav", "mp3", "m4a", "ogg"], key="audio")
            if f:
                name, data = f.name, f.getvalue()
        if mode != "Sample voice note":
            st.caption("Real recordings need LEDGER_STT_ENGINE=faster_whisper (open-source Whisper). The default simulated engine only knows the samples.")
        if data and st.button("Transcribe and extract", type="primary"):
            submit("/reports/voice", "audio", name, data, "audio/wav", bmu, collector)

    with t_text:
        examples = json.loads((SAMPLES / "text_messages.json").read_text(encoding="utf-8"))
        ex = st.selectbox("Example", [""] + [e["text"] for e in examples])
        txt = st.text_area("Message", ex, placeholder="e.g. Kuruwitu, mashua Baraka, wavuvi 3, changu kilo 9 bei 350")
        if st.button("Extract", type="primary", disabled=not txt.strip()):
            with st.spinner("Processing…"):
                try:
                    st.session_state["result"] = api.post_json("/reports/text", {"text": txt, "collector": collector, "bmu": bmu})
                except api.APIError as exc:
                    show_error(exc)

    if st.session_state.get("result"):
        show_result(st.session_state["result"], ref, collector)


elif page == "Data collection":
    st.header("Data collection")
    st.caption("Manual entry form. The same validation rules run as for AI drafts.")
    sites = [b["landing_site"] for b in ref["bmus"].values()]
    with st.form("collect"):
        a, b, c = st.columns(3)
        day = a.date_input("Landing date", datetime.now().date())
        tm = b.time_input("Landing time", time(7, 0))
        site = c.selectbox("Landing site", sites, index=sites.index(ref["bmus"][bmu]["landing_site"]))
        a, b, c = st.columns(3)
        vessel = a.text_input("Boat name")
        crew = b.number_input("Crew", min_value=1, max_value=30, value=3)
        gear = c.selectbox("Gear", list(ref["gear"]))
        a, b, c = st.columns(3)
        sp = a.selectbox("Species", list(ref["species"]), format_func=lambda k: species_label(k, ref))
        kg = b.number_input("Weight (kg)", min_value=0.1, value=5.0, step=0.5)
        price = c.number_input("Price (KES per kg)", min_value=1.0, value=300.0, step=10.0)
        sent = st.form_submit_button("Save record", type="primary")
    body = {"collector": collector, "bmu": bmu, "landing_site": site, "vessel": vessel or None, "crew": int(crew), "gear": gear,
            "species_local": sp, "weight_kg": kg, "price_kes_per_kg": price,
            "landed_at": datetime.combine(day, tm, tzinfo=timezone.utc).isoformat()}
    if sent:
        try:
            r = api.post_json("/records", body | {"confirm": False})
            if r["saved"]:
                st.success(f"Saved record {r['record_id']}")
                st.session_state.pop("pending_form", None)
            else:
                st.session_state["pending_form"] = (body, r["flags"])
        except api.APIError as exc:
            show_error(exc)
    if st.session_state.get("pending_form"):
        pbody, flags = st.session_state["pending_form"]
        st.warning("Please check: " + " · ".join(f"**{k}**: {v}" for k, v in flags.items()))
        if st.button("Confirm and save anyway"):
            r = api.post_json("/records", pbody | {"confirm": True})
            st.success(f"Saved record {r['record_id']}")
            st.session_state.pop("pending_form", None)


elif page == "Review queue":
    st.header("Review queue")
    scope = st.radio("Show", ["This BMU", "All BMUs"], horizontal=True)
    items = api.get("/drafts/pending", **({"bmu": bmu} if scope == "This BMU" else {}))
    st.caption(f"{len(items)} drafts waiting for approval")
    for it in items:
        st.caption(f"From {it['kind']} by {it['collector']} · engine `{it['engine']}`" + (f" · “{it['source_text'][:120]}”" if it.get("source_text") else ""))
        render_drafts([it], ref, collector, key="queue")


elif page == "Dashboard":
    st.header("Kilifi County dashboard")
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


elif page == "Records":
    st.header("Records and audit trail")
    a, b, c = st.columns(3)
    fb = a.selectbox("BMU", [""] + list(ref["bmus"]), format_func=lambda x: ref["bmus"][x]["name"] if x else "All")
    fs = b.selectbox("Source", ["", "voice", "text", "photo", "document", "form"], format_func=lambda x: x or "All")
    synth = c.toggle("Include synthetic", False)
    rows = api.get("/records", include_synthetic=synth, limit=2000, **({"bmu": fb} if fb else {}), **({"source": fs} if fs else {}))
    st.caption(f"{len(rows)} records")
    if rows:
        df = pd.DataFrame(rows)
        st.dataframe(df[["id", "landed_at", "bmu", "species_local", "weight_kg", "price_kes_per_kg", "source", "collector", "corrected", "synthetic"]],
                     width="stretch", hide_index=True)
        rid = st.selectbox("Open record", df["id"].tolist())
        if rid:
            r = api.get(f"/records/{rid}")
            x, y = st.columns(2)
            with x:
                st.markdown("**Approved record**")
                st.json({k: r[k] for k in ["landing_site", "vessel", "crew", "gear", "species_local", "weight_kg", "price_kes_per_kg", "collector"]})
                if r.get("corrections"):
                    st.markdown("**Corrections made by the collector**")
                    st.json(r["corrections"])
            with y:
                if r.get("source_report"):
                    st.markdown(f"**Source** · {r['source_report']['kind']} · engine `{r['source_report']['engine']}`")
                    if r["source_report"].get("text"):
                        st.code(r["source_report"]["text"])
                    st.markdown("**AI draft**")
                    st.json(r.get("draft", {}))
                st.markdown("**Audit trail**")
                st.dataframe(pd.DataFrame(r["audit"])[["at", "entity", "event"]], hide_index=True, width="stretch")
    else:
        st.info("No records match. Records you approve or enter appear here (turn on synthetic data to see the seeded history).")


elif page == "Models":
    st.header("Models used for data processing")
    st.caption("Reported live by the API at /models. All engines are open source.")
    info = pd.DataFrame(api.get("/models"))
    info["ready"] = info["ready"].map({True: "ready", False: "not ready"})
    st.dataframe(info[["stage", "engine", "model", "licence", "ready", "detail"]], hide_index=True, width="stretch")
    st.markdown("""
**Switching engines** (environment variables for the API, see `.env.example`):

| Stage | Default (CPU, no downloads) | Open-source AI model |
|---|---|---|
| Speech-to-text | `LEDGER_STT_ENGINE=simulated` | `faster_whisper` (Whisper, MIT) |
| Extraction | `LEDGER_EXTRACTOR=rules` | `llm` (Qwen3 via Ollama or vLLM) |
| OCR | `LEDGER_OCR_ENGINE=tesseract` | `vision_llm` (Qwen3-VL via Ollama or vLLM) |
| Species from photo | `LEDGER_SPECIES_ENGINE=manual` | `vision_llm` (Qwen3-VL) |
""")
    st.code("ollama pull qwen3:8b && ollama pull qwen3-vl:8b\n"
            "export LEDGER_EXTRACTOR=llm LEDGER_OCR_ENGINE=vision_llm LEDGER_SPECIES_ENGINE=vision_llm\n"
            "export LEDGER_LLM_BASE_URL=http://localhost:11434/v1", language="bash")
