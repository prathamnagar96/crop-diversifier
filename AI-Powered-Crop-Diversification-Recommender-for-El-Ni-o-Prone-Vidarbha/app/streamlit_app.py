"""Minimal farmer-facing interface (prototype). Run:  streamlit run app/streamlit_app.py"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "integration"))
from recommender import FarmerInput, format_text, recommend  # noqa: E402

DISTRICTS = ["Akola", "Amravati", "Buldhana", "Washim", "Yavatmal", "Nagpur", "Wardha", "Bhandara", "Gondia",
             "Chandrapur", "Gadchiroli"]
SOILS = {"Deep black (> 90 cm)": "deep_black", "Medium black (45-90 cm)": "medium_black",
         "Shallow / gravelly (< 45 cm)": "shallow", "Red / lateritic": "red_lateritic", "Not sure": "unknown"}
CROPS = ["(none / other)", "soybean", "cotton", "pigeonpea", "rice", "kharif_sorghum", "minor_pulses", "maize",
         "groundnut"]

st.set_page_config(page_title="Vidarbha Kharif Planner", layout="centered")
st.title("Kharif crop diversification planner - Vidarbha (research prototype)")
st.caption("Not a guaranteed recommendation. District-level models; consult your KVK before acting.")

with st.form("farm"):
    c1, c2 = st.columns(2)
    district = c1.selectbox("District", DISTRICTS)
    area = c2.number_input("Land area", min_value=0.1, value=5.0, step=0.5)
    unit = c2.radio("Unit", ["acre", "ha"], horizontal=True)
    soil = c1.selectbox("Soil type", list(SOILS))
    irrigation = c1.selectbox("Irrigation", ["none", "protective", "assured"],
                              format_func=lambda x: {"none": "Rainfed", "protective": "Protective (1-2 irrigations)",
                                                     "assured": "Assured"}[x])
    prev = c2.selectbox("Previous Kharif crop", CROPS)
    sowing = c2.selectbox("Sowing period", ["early", "normal", "late", "monsoon_onset"],
                          format_func=lambda x: {"early": "Early (15-30 Jun)", "normal": "Normal (1-15 Jul)",
                                                 "late": "Late (16-31 Jul)", "monsoon_onset": "When monsoon arrives"}[x])
    st.markdown("**Soil Health Card (optional)**")
    s1, s2, s3, s4 = st.columns(4)
    ph = s1.number_input("pH", 0.0, 10.5, 0.0, 0.1)
    n = s2.number_input("N kg/ha", 0.0, 1500.0, 0.0)
    p = s3.number_input("P2O5 kg/ha", 0.0, 400.0, 0.0)
    k = s4.number_input("K2O kg/ha", 0.0, 2000.0, 0.0)
    risk = st.select_slider("Risk preference", ["cautious", "balanced", "return_seeking"], value="balanced")
    year = st.number_input("Season year", 2026, 2026, 2026, help="Latest season with data at the time of the build")
    go = st.form_submit_button("Recommend")

if go:
    f = FarmerInput(district=district, land_area=area, area_unit=unit, soil_type=SOILS[soil], irrigation=irrigation,
                    previous_crop=None if prev.startswith("(") else prev, sowing_period=sowing,
                    ph=ph or None, n_kg_ha=n or None, p_kg_ha=p or None, k_kg_ha=k or None,
                    risk_preference=risk, season_year=int(year))
    with st.spinner("Running the four models and the optimiser..."):
        r = recommend(f)
    st.subheader("Recommended diversification")
    st.table(pd.DataFrame([{"Crop": i["label"], "Share %": round(i["share"] * 100), f"Area ({unit})": round(i["area"], 2)}
                           for i in r["recommended_plan"]["allocation"]]))
    c = st.columns(4)
    c[0].metric("Monsoon risk", r["climate_risk"]["class"], f"{r['climate_risk']['p_deficient_monsoon']*100:.0f}% deficient")
    c[1].metric("Dry spell (14 d)", r["dry_spell_risk"]["class"],
                f"{r['dry_spell_risk']['p_ge7_consecutive_dry_days_next14']*100:.0f}% >=7 dry days")
    c[2].metric("Soil water", r["soil_water"]["class"], f"{r['soil_water']['relative_available_water_in_14d']*100:.0f}% in 14 d")
    c[3].metric("Overall stress", r["overall_climate_stress"]["class"])
    st.markdown("**Why**")
    for line in r["explanation"]:
        st.write("- " + line)
    for w in r["warnings"]:
        st.warning(w)
    with st.expander("Full text report"):
        st.code(format_text(r))
