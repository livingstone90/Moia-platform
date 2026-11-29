"""Capture: one input in, draft records out, reviewed side by side with the source."""
import json
from datetime import datetime, time, timezone
from pathlib import Path

import api_client as api
import streamlit as st
from common import KINDS, context, kind_label, page_header, reference, review_card, show_source, species_label

SAMPLES = Path(__file__).resolve().parents[2] / "data" / "samples"
ENDPOINT = {"basket": ("/reports/basket", "image"), "photo": ("/reports/photo", "image"), "voice": ("/reports/voice", "audio"), "document": ("/reports/document", "image")}

ref = reference()
bmu, collector = context()
results: dict = st.session_state.setdefault("capture_results", {})

page_header("Capture", "Record a landing. Each input becomes draft records; nothing is saved until you approve it.")

kind = st.segmented_control("What are you recording?", KINDS, format_func=kind_label, default="basket", required=True, key="capture_kind")

src_col, review_col = st.columns([2, 3], gap="large")


def run(kind: str, name: str, data: bytes | None, mime: str | None, text: str | None = None, extra: dict | None = None):
    with st.spinner("Running the pipeline…"):
        try:
            if kind == "text":
                res = api.post_json("/reports/text", {"text": text, "collector": collector, "bmu": bmu})
            else:
                path, field = ENDPOINT[kind]
                res = api.post_file(path, field, name, data, mime, {"collector": collector, "bmu": bmu} | (extra or {}))
        except api.APIError as exc:
            st.error(str(exc), icon=":material/error:")
            return
    results[kind] = {"res": res, "data": data, "text": text}


def basket_summary(b: dict, ref: dict):
    """The species split for a basket, and the calibration form (sort and weigh this basket to improve future estimates)."""
    with st.container(border=True):
        a, c, d = st.columns(3)
        a.metric("Net catch", f"{b['net_kg']} kg", help=f"{b['gross_kg']} kg weighed − {b['tare_kg']} kg basket")
        c.metric("Basket", species_label(b["main_species"], ref) if b["main_species"] else b["label"].capitalize())
        d.metric("Species seen", sum(1 for line in b["lines"] if line["species_local"]))
        rows = [{"Species": species_label(line["species_local"], ref) or "Not named", "Seen on top": line["visible_count"],
                 "Share of weight": line["share"], "kg": line["weight_kg"], "AI confidence": line["confidence"]} for line in b["lines"]]
        st.dataframe(rows, hide_index=True, width="stretch", column_config={
            "Share of weight": st.column_config.ProgressColumn(format="percent", min_value=0, max_value=1),
            "AI confidence": st.column_config.NumberColumn(format="percent")})
        for n in b.get("notes", []) + ([b["model_note"]] if b.get("model_note") else []):
            st.caption(n)
        if b.get("likely_species"):
            st.caption("Hint given to the model (county returns for this month): " + ", ".join(b["likely_species"]))

    with st.expander("Calibration basket: sort and weigh this basket", icon=":material/balance:"):
        st.caption("On calibration days, sort this basket by species and weigh each pile. Comparing the photo estimate with the "
                   "sorted weights gives each species a correction factor for this BMU (used once a species has 5 calibration baskets).")
        seen = [line["species_local"] for line in b["lines"] if line["species_local"]]
        with st.form(f"calib_{b['basket_id']}"):
            picked = st.multiselect("Species found when sorted", list(ref["species"]), default=seen,
                                    format_func=lambda k: species_label(k, ref))
            kg = {sp: st.number_input(f"{species_label(sp, ref)} (kg)", min_value=0.0, step=0.1, key=f"cal_{b['basket_id']}_{sp}")
                  for sp in picked}
            if st.form_submit_button("Save calibration", icon=":material/save:"):
                try:
                    r = api.post_json(f"/baskets/{b['basket_id']}/calibration", {"sorted_kg": kg, "by": collector})
                    st.success(f"Saved. Sorted total {sum(r['sorted_kg'].values()):.1f} kg vs {b['net_kg']} kg weighed.",
                               icon=":material/check_circle:")
                except api.APIError as exc:
                    st.error(str(exc), icon=":material/error:")


with src_col:
    st.markdown("##### 1 · Source")
    name = data = mime = None

    if kind == "basket":
        st.caption("How catches are recorded at the landing: one photo looking down into the basket, then the basket is weighed. "
                   "The fish on top give the species mix; the scale gives the total, which is split across species.")
        src = st.segmented_control("Photo", ["Take photo", "Upload"], default="Upload", required=True, key="basket_mode")
        f = st.camera_input("Basket photo") if src == "Take photo" else st.file_uploader(
            "Basket photo", type=["jpg", "jpeg", "png", "webp"], key="up_basket")
        if f:
            name, data, mime = getattr(f, "name", "basket.jpg") or "basket.jpg", f.getvalue(), f.type or "image/jpeg"
            if src == "Upload":
                st.image(data, width="stretch")
        sites = ref["bmus"][bmu]["landing_sites"]
        site = st.selectbox("Landing site", sites, index=sites.index(ref["bmus"][bmu]["landing_site"]), key="basket_site")
        a, b = st.columns(2)
        gross = a.number_input("Weighed total (kg)", min_value=0.0, value=0.0, step=0.5, help="Basket and fish together, as read on the scale")
        tare = b.number_input("Empty basket (kg)", min_value=0.0, value=st.session_state.get("tare_kg", 0.0), step=0.1,
                              help="Weight of the empty crate or basket. It is remembered for the next basket.")
        st.session_state["tare_kg"] = tare
        ok = bool(data) and gross > tare
        if gross and gross <= tare:
            st.warning("The weighed total must be more than the empty basket.", icon=":material/scale:")
        if st.button("Estimate species and weights", type="primary", icon=":material/play_arrow:", disabled=not ok, width="stretch"):
            run(kind, name, data, mime, extra={"gross_kg": gross, "tare_kg": tare, "landing_site": site})

    elif kind == "photo":
        st.caption("Photograph the catch. A vision model suggests the species; the collector enters weight and price.")
        f = st.file_uploader("Catch photo", type=["jpg", "jpeg", "png", "webp"], key="up_photo")
        if f:
            name, data, mime = f.name, f.getvalue(), f.type or "image/jpeg"
            st.image(data, width="stretch")
        if st.button("Process photo", type="primary", icon=":material/play_arrow:", disabled=not data, width="stretch"):
            run(kind, name, data, mime)

    elif kind == "voice":
        mode = st.segmented_control("Audio", ["Sample", "Record", "Upload"], default="Sample", required=True, key="voice_mode")
        if mode == "Sample":
            notes = json.loads((SAMPLES / "voice_notes.json").read_text(encoding="utf-8"))
            n = st.selectbox("Sample voice note", notes, format_func=lambda x: f"{x['id']} · {ref['bmus'][x['bmu']]['name']}")
            st.markdown(f"*{n['transcript_sw']}*")
            st.caption(n["translation_en"])
            name, data = f"{n['id']}.wav", (SAMPLES / "audio" / f"{n['id']}.wav").read_bytes()
        elif mode == "Record":
            rec = st.audio_input("Record a voice note")
            if rec:
                name, data = "recording.wav", rec.getvalue()
        else:
            f = st.file_uploader("Audio file", type=["wav", "mp3", "m4a", "ogg"], key="up_audio")
            if f:
                name, data = f.name, f.getvalue()
        if data and mode != "Record":
            st.audio(data)
        if mode != "Sample":
            st.caption("Your own recordings need the Whisper speech engine switched on (see docs/TECHNICAL.md). The demo engine only knows the samples.")
        if st.button("Transcribe and extract", type="primary", icon=":material/play_arrow:", disabled=not data, width="stretch"):
            run(kind, name, data, "audio/wav")

    elif kind == "text":
        examples = json.loads((SAMPLES / "text_messages.json").read_text(encoding="utf-8"))
        ex = st.selectbox("Example message", [e["text"] for e in examples], index=None, placeholder="Pick an example or type below")
        txt = st.text_area("Message", ex or "", height=140, placeholder="e.g. Kuruwitu, mashua Baraka, wavuvi 3, changu kilo 9 bei 350")
        if st.button("Extract", type="primary", icon=":material/play_arrow:", disabled=not txt.strip(), width="stretch"):
            run(kind, "message.txt", None, None, text=txt)

    elif kind == "document":
        st.caption("Historical logbook pages and printed catch sheets. Each row becomes a draft, reviewed against the page.")
        mode = st.segmented_control("Page", ["Upload", "Printed sample", "Handwritten sample"], default="Upload", required=True, key="doc_mode")
        if mode == "Upload":
            f = st.file_uploader("Logbook page or catch sheet", type=["png", "jpg", "jpeg", "webp"], key="up_doc")
            if f:
                name, data, mime = f.name, f.getvalue(), f.type or "image/png"
        else:
            p = SAMPLES / ("catch_sheet_printed.png" if mode == "Printed sample" else "log_page_handwritten.png")
            name, data, mime = p.name, p.read_bytes(), "image/png"
            if mode == "Handwritten sample":
                st.caption("Handwriting needs the vision model switched on (see docs/TECHNICAL.md). The default reader handles printed sheets.")
        if data:
            st.image(data, width="stretch")
        if st.button("Read page", type="primary", icon=":material/play_arrow:", disabled=not data, width="stretch"):
            run(kind, name, data, mime)

    else:
        st.caption("Direct entry. The same validation rules run as for AI drafts.")
        sites = ref["bmus"][bmu]["landing_sites"]
        with st.form("collect"):
            a, b = st.columns(2)
            day = a.date_input("Landing date", datetime.now().date())
            tm = b.time_input("Landing time", time(7, 0))
            site = st.selectbox("Landing site", sites, index=sites.index(ref["bmus"][bmu]["landing_site"]))
            a, b = st.columns(2)
            vessel = a.text_input("Boat name")
            crew = b.number_input("Crew", min_value=1, max_value=30, value=3)
            a, b = st.columns(2)
            gear = a.selectbox("Gear", list(ref["gear"]))
            sp = b.selectbox("Species", list(ref["species"]), format_func=lambda k: species_label(k, ref))
            a, b = st.columns(2)
            kg = a.number_input("Weight (kg)", min_value=0.1, value=5.0, step=0.5)
            price = b.number_input("Price (KES/kg)", min_value=1.0, value=300.0, step=10.0)
            sent = st.form_submit_button("Check and save", type="primary", icon=":material/check:", width="stretch")
        if sent:
            body = {"collector": collector, "bmu": bmu, "landing_site": site, "vessel": vessel or None, "crew": int(crew), "gear": gear,
                    "species_local": sp, "weight_kg": kg, "price_kes_per_kg": price,
                    "landed_at": datetime.combine(day, tm, tzinfo=timezone.utc).isoformat()}
            try:
                r = api.post_json("/records", body | {"confirm": False})
                results["form"] = {"body": body, "flags": None if r["saved"] else r["flags"], "record_id": r.get("record_id")}
            except api.APIError as exc:
                st.error(str(exc), icon=":material/error:")

with review_col:
    st.markdown("##### 2 · Check and approve")
    out = results.get(kind)
    if kind == "form":
        if not out:
            st.info("Fill in the form. Values outside the usual ranges are flagged for you to confirm before saving.", icon=":material/info:")
        elif out["flags"] is None:
            st.success(f"Saved as record {out['record_id']}.", icon=":material/check_circle:")
        else:
            st.warning(" · ".join(f"**{k}**: {v}" for k, v in out["flags"].items()), title="Please check before saving", icon=":material/flag:")
            if st.button("Confirm and save anyway", type="primary"):
                r = api.post_json("/records", out["body"] | {"confirm": True})
                results["form"] = {"body": out["body"], "flags": None, "record_id": r["record_id"]}
                st.rerun()
    elif not out:
        st.info("Process an input on the left. Its draft records appear here, next to the source, for you to check and approve.",
                icon=":material/arrow_back:")
    else:
        res = out["res"]
        trace = st.container(horizontal=True)
        trace.badge(f"Report {res['report_id']}", icon=":material/inventory_2:", color="gray")
        trace.badge(res["engine"], icon=":material/memory:", color="blue")
        trace.badge(f"{len(res['drafts'])} draft(s)", icon=":material/description:", color="violet")
        flagged = sum(1 for x in res["drafts"] if x.get("flags"))
        trace.badge(f"{flagged} need checking" if flagged else "All checks passed", icon=":material/flag:",
                    color="orange" if flagged else "green")
        if kind == "basket" and res.get("basket"):
            basket_summary(res["basket"], ref)
        if kind in ("voice", "text", "document") and (res.get("transcript") or out.get("text") or res.get("ocr_text")):
            show_source(kind, text=res.get("transcript") or out.get("text"), ocr_text=res.get("ocr_text"))
        for item in res["drafts"]:
            review_card(item, ref, collector)

