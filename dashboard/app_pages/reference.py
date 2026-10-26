"""Species reference: the glossary used by the pipeline, linked to FishBase / SeaLifeBase species recorded in Kenya."""
import api_client as api
import pandas as pd
import streamlit as st
from common import reference, species_label

ref = reference()
fb = ref.get("fishbase") or {}

st.title("Species reference")
st.caption("The species names collectors use, each linked to FishBase or SeaLifeBase species recorded in Kenya. "
           "Review cards show the reference photo so collectors can compare it with the catch.")

if not any(fb.values()):
    st.warning("Run `make fishbase` to download the Kenyan species list, then restart the API.", title="FishBase data not loaded",
               icon=":material/cloud_download:")
    st.stop()

rows = [{"key": k, "english": sp["english"], "glossary": sp["scientific"],
         "shown": (fb.get(k) or {}).get("scientific"), "db": (fb.get(k) or {}).get("db"),
         "kenyan species": (fb.get(k) or {}).get("group_size"), "photo": ((fb.get(k) or {}).get("photo") or {}).get("thumb")}
        for k, sp in ref["species"].items()]
st.dataframe(pd.DataFrame(rows), hide_index=True,
             column_config={"key": "Swahili", "english": "English", "glossary": "Glossary taxon", "shown": "Reference species",
                            "db": "Database", "kenyan species": st.column_config.NumberColumn("Kenyan species"),
                            "photo": st.column_config.ImageColumn("Photo")})

st.subheader("Browse a species group")
key = st.selectbox("Species", list(ref["species"]), format_func=lambda k: species_label(k, ref))
group = api.get(f"/reference/fishbase/{key}")["species"]
df = pd.DataFrame([{"photo": (s.get("photo") or {}).get("thumb"), "scientific": s["scientific"], "english": s["english"],
                    "swahili": ", ".join(s["swahili"] + s["swahili_tz"]), "max_length_cm": s["max_length_cm"],
                    "importance": s["importance"], "page": s["page"]} for s in group])
st.dataframe(df, hide_index=True,
             column_config={"photo": st.column_config.ImageColumn("Photo"), "scientific": "Scientific name", "english": "English",
                            "swahili": "Swahili names", "max_length_cm": st.column_config.NumberColumn("Max length", format="%.0f cm"),
                            "importance": "Fishery importance", "page": st.column_config.LinkColumn("FishBase page", display_text="Open")})
st.caption(f"{len(group)} species recorded in Kenya. Photos are linked from FishBase / SeaLifeBase with their credit; "
           "most are licensed for non-commercial use.")
