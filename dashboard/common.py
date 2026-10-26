"""Shared pieces for the dashboard pages: reference data, source previews and the draft review card."""
from __future__ import annotations

import api_client as api
import streamlit as st

KINDS = ["photo", "voice", "text", "document", "form"]
KIND_LABEL = {"photo": "Catch photo", "voice": "Voice note", "text": "Text message", "document": "Logbook page", "form": "Form"}
KIND_ICON = {"photo": ":material/photo_camera:", "voice": ":material/mic:", "text": ":material/sms:",
             "document": ":material/menu_book:", "form": ":material/edit_note:"}
FIELD_LABEL = {"species_local": "Species", "weight_kg": "Weight (kg)", "price_kes_per_kg": "Price (KES/kg)", "landing_site": "Landing site",
               "vessel": "Boat", "crew": "Crew", "gear": "Gear", "date": "Date"}


@st.cache_data(ttl=300, show_spinner=False)
def reference() -> dict:
    return api.get("/reference")


@st.cache_data(max_entries=64, show_spinner=False)
def media(report_id: int) -> bytes | None:
    try:
        return api.get_bytes(f"/reports/{report_id}/media")
    except api.APIError:
        return None


def context() -> tuple[str, str]:
    """BMU and collector chosen in the sidebar."""
    return st.session_state["bmu"], st.session_state["collector"]


def kind_label(kind: str) -> str:
    return f"{KIND_ICON.get(kind, '')} {KIND_LABEL.get(kind, kind)}"


def species_label(key: str | None, ref: dict) -> str:
    sp = ref["species"].get(key) if key else None
    return f"{key.capitalize()} ({sp['english']})" if sp else (key or "")


def show_source(kind: str, *, data: bytes | None = None, text: str | None = None, ocr_text: str | None = None):
    """The original input, shown next to the drafts so the collector can check them against it."""
    if kind in ("photo", "document") and data:
        st.image(data, width="stretch", caption="Catch photo" if kind == "photo" else "Logbook page")
    elif kind == "voice" and data:
        st.audio(data)
    if text:
        st.markdown(f"**{'Transcript' if kind == 'voice' else 'Message'}**" if kind in ("voice", "text") else "**Text**")
        st.markdown(f"> {text}")
    if ocr_text:
        with st.expander("OCR text", icon=":material/text_snippet:"):
            st.code(ocr_text, language=None)


def show_fishbase(key: str | None, ref: dict):
    """FishBase / SeaLifeBase reference for the chosen species, to compare against the catch photo."""
    fb = (ref.get("fishbase") or {}).get(key) if key else None
    if not fb:
        return
    with st.container(border=True):
        img, txt = st.columns([1, 2], vertical_alignment="center")
        if fb.get("photo"):
            img.image(fb["photo"]["url"], width="stretch")
        txt.markdown(f"**{fb['db']} reference** · *{fb['scientific']}*" + (f" ({fb['english']})" if fb.get("english") else ""))
        facts = []
        if fb.get("swahili"):
            facts.append("Swahili: " + ", ".join(fb["swahili"][:3]))
        if fb["group_size"] > 1:
            facts.append(f"one of {fb['group_size']} {fb['group_taxon']} species recorded in Kenya")
        if fb.get("max_length_cm"):
            facts.append(f"max length {fb['max_length_cm']:g} cm")
        txt.caption(" · ".join(facts))
        txt.markdown(f"[Open in {fb['db']}]({fb['page']})")
        if fb.get("photo"):
            txt.caption(f"Photo: {fb['photo']['author'] or 'unknown'} · licence: {fb['photo']['licence'] or 'not stated'}")


def _label(field: str, flags: dict) -> str:
    return f":orange[:material/flag:] {FIELD_LABEL[field]}" if field in flags else FIELD_LABEL[field]


@st.fragment
def review_card(item: dict, ref: dict, collector: str, *, show_kind: bool = False):
    """Editable draft. Flagged fields are marked; the collector corrects them and approves or discards."""
    did, d, flags = item["draft_id"], item["draft"], item.get("flags") or {}
    done: dict = st.session_state.setdefault("done_drafts", {})
    with st.container(border=True):
        head = st.container(horizontal=True, vertical_alignment="center")
        title = f"**Draft {did}**" + (f" · row {d['row']}" if d.get("row") else "")
        if show_kind and item.get("kind"):
            title = f"{kind_label(item['kind'])} · " + title
        head.markdown(title)
        if did in done:
            head.badge(done[did], icon=":material/check_circle:", color="green")
            return
        if flags:
            head.badge(f"{len(flags)} to confirm", icon=":material/flag:", color="orange")
        else:
            head.badge("Checks passed", icon=":material/check:", color="green")
        if flags:
            st.warning(" · ".join(f"**{FIELD_LABEL.get(k, k)}**: {v}" for k, v in flags.items()), icon=":material/flag:")
        if d.get("note"):
            st.caption(d["note"])

        k = f"draft{did}_"
        sp_keys, gears = list(ref["species"]), list(ref["gear"])
        sites = [b["landing_site"] for b in ref["bmus"].values()]
        species = st.selectbox(_label("species_local", flags), sp_keys, key=k + "species",
                               index=sp_keys.index(d["species_local"]) if d.get("species_local") in sp_keys else None,
                               placeholder="Choose species", format_func=lambda x: species_label(x, ref))
        show_fishbase(species, ref)

        a, b = st.columns(2)
        kg = a.number_input(_label("weight_kg", flags), min_value=0.0, value=d.get("weight_kg"), step=0.5, key=k + "kg")
        price = b.number_input(_label("price_kes_per_kg", flags), min_value=0.0, value=d.get("price_kes_per_kg"), step=10.0, key=k + "price")
        a, b = st.columns(2)
        site = a.selectbox(_label("landing_site", flags), sites, key=k + "site", placeholder="Choose site",
                           index=sites.index(d["landing_site"]) if d.get("landing_site") in sites else None)
        vessel = b.text_input(_label("vessel", flags), d.get("vessel") or "", key=k + "vessel")
        a, b = st.columns(2)
        crew = a.number_input(_label("crew", flags), min_value=0, max_value=30, value=d.get("crew"), step=1, key=k + "crew")
        gear = b.selectbox(_label("gear", flags), gears, key=k + "gear", placeholder="Choose gear",
                           index=gears.index(d["gear"]) if d.get("gear") in gears else None)
        date = st.text_input(_label("date", flags) + " (dd/mm/yy)", d.get("date") or "", key=k + "date") if d.get("date") is not None else None

        actions = st.container(horizontal=True)
        approve = actions.button("Approve", type="primary", icon=":material/check:", key=k + "approve")
        discard = actions.button("Discard", type="tertiary", icon=":material/delete:", key=k + "discard")

    if approve:
        new = {"landing_site": site, "vessel": vessel or None, "crew": int(crew) if crew is not None else None,
               "gear": gear, "species_local": species, "weight_kg": kg, "price_kes_per_kg": price}
        if date is not None:
            new["date"] = date or None
        changed = {f: v for f, v in new.items() if v != d.get(f) and not (v is None and d.get(f) in (None, ""))}
        try:
            r = api.post_json(f"/drafts/{did}/approve", {"approved_by": collector, "fields": changed})
            done[did] = f"Saved as record {r['record_id']}" + (" with corrections" if r["corrected"] else "")
            st.rerun()
        except api.APIError as exc:
            st.error(str(exc), icon=":material/error:")
    if discard:
        try:
            api.post_form(f"/drafts/{did}/discard", {"by": collector})
            done[did] = "Discarded"
            st.rerun()
        except api.APIError as exc:
            st.error(str(exc), icon=":material/error:")
