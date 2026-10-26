"""Review queue: every pending draft, grouped by the report it came from, next to its source."""
from itertools import groupby

import api_client as api
import streamlit as st
from common import KINDS, context, kind_label, media, reference, review_card, show_source

ref = reference()
bmu, collector = context()

st.title("Review queue")
st.caption("Drafts waiting for a collector. Check each one against its source, correct flagged fields and approve.")

a, b = st.columns([1, 2], vertical_alignment="bottom")
scope = a.segmented_control("Show", ["This BMU", "All BMUs"], default="This BMU", required=True)
kinds = b.pills("Input", [k for k in KINDS if k != "form"], selection_mode="multi", format_func=kind_label)

items = api.get("/drafts/pending", **({"bmu": bmu} if scope == "This BMU" else {}))
if kinds:
    items = [i for i in items if i["kind"] in kinds]

if not items:
    st.success("Nothing waiting for review.", icon=":material/task_alt:")
    st.stop()

reports = [(rid, list(g)) for rid, g in groupby(sorted(items, key=lambda i: -i["report_id"]), key=lambda i: i["report_id"])]
st.caption(f"{len(items)} draft(s) from {len(reports)} report(s)")

for rid, drafts in reports:
    first = drafts[0]
    with st.container(border=True):
        head = st.container(horizontal=True, vertical_alignment="center")
        head.markdown(f"**{kind_label(first['kind'])}** · report {rid}")
        head.badge(ref["bmus"].get(first["bmu"], {}).get("name", first["bmu"]), icon=":material/location_on:", color="gray")
        head.badge(first["collector"], icon=":material/person:", color="gray")
        head.badge(first["engine"] or "", icon=":material/memory:", color="blue")
        src, rev = st.columns([2, 3], gap="large")
        with src:
            data = media(rid) if first.get("has_media") else None
            text = first.get("source_text")
            show_source(first["kind"], data=data, text=None if first["kind"] == "document" else text,
                        ocr_text=text if first["kind"] == "document" else None)
            if not data and not text:
                st.caption("No source stored for this report.")
        with rev:
            for item in drafts:
                review_card(item, ref, collector)
