"""Soil parameters from FAO/IIASA HWSD v2.0 (30 arc-second soil mapping units,
each with ranked soil components, 7 layers to 200 cm).

Outputs (data/processed/):
  soil_district.parquet  district-level 0-100 cm texture/OC/BD/pH (area x component-share
                         weighted), soil-group shares, dominant farmer soil class
  soil_classes.parquet   hydraulic parameters for the four farmer-facing soil classes

Hydraulic properties use the Saxton & Rawls (2006, SSSAJ 70:1569-1578) pedotransfer
functions (theta at -33 kPa = field capacity, -1500 kPa = wilting point). HWSD's own
AWC class is reported next to them for comparison.

Farmer soil class -> HWSD reference component (Vidarbha SMUs):
  deep_black    : Vertisols (VR)
  medium_black  : vertic Cambisols (CMv)
  shallow       : Leptosols (LP)
  red_lateritic : Luvisols/Lixisols (LVx, LXf)
Rooting-depth caps follow the farmer categories' own definitions (>90, 45-90, <45 cm)
and are MODEL ASSUMPTIONS, not measurements. Curve numbers follow USDA-NRCS TR-55
(1986) Table 2-2b, row crops, straight row, good condition, by assumed hydrologic group.
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_mask

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL, PROCESSED, VIDARBHA_DISTRICTS  # noqa: E402
import spatial  # noqa: E402

HW = EXTERNAL / "fao_hwsd2"
TOP_LAYERS = ["D1", "D2", "D3", "D4", "D5"]          # 0-100 cm, 20 cm each

CLASS_DEF = {
    "deep_black":    {"components": ["VR"],        "zr_cap_m": None, "hsg": "D", "cn": 89},
    "medium_black":  {"components": ["CMv"],       "zr_cap_m": 0.75, "hsg": "D", "cn": 89},
    "shallow":       {"components": ["LPq"],       "zr_cap_m": 0.40, "hsg": "C", "cn": 85},
    "red_lateritic": {"components": ["LVx", "LXf"], "zr_cap_m": 0.90, "hsg": "B", "cn": 78},
}
GROUP_TO_CLASS = {"VR": "deep_black", "CM": "medium_black", "KS": "medium_black", "LP": "shallow",
                  "LV": "red_lateritic", "LX": "red_lateritic", "NT": "red_lateritic", "PT": "red_lateritic",
                  "GL": "medium_black"}


def saxton_rawls(sand, clay, om):
    """sand, clay as fractions; om in % by weight. Returns (theta_wp, theta_fc, theta_sat)."""
    S, C, OM = sand, clay, om
    t1500t = -0.024 * S + 0.487 * C + 0.006 * OM + 0.005 * S * OM - 0.013 * C * OM + 0.068 * S * C + 0.031
    t1500 = t1500t + (0.14 * t1500t - 0.02)
    t33t = -0.251 * S + 0.195 * C + 0.011 * OM + 0.006 * S * OM - 0.027 * C * OM + 0.452 * S * C + 0.299
    t33 = t33t + (1.283 * t33t ** 2 - 0.374 * t33t - 0.015)
    ts33t = 0.278 * S + 0.034 * C + 0.022 * OM - 0.018 * S * OM - 0.027 * C * OM - 0.584 * S * C + 0.078
    ts33 = ts33t + (0.636 * ts33t - 0.107)
    tsat = t33 + ts33 - 0.097 * S + 0.043
    return t1500, t33, tsat


def component_profiles():
    L = pd.read_parquet(HW / "HWSD2_LAYERS.parquet")
    L = L[L.LAYER.isin(TOP_LAYERS)].copy()
    for c in ["SAND", "CLAY", "ORG_CARBON", "BULK", "PH_WATER"]:
        L[c] = L[c].where(L[c] >= 0)
    prof = L.groupby(["HWSD2_SMU_ID", "SEQUENCE"]).agg(
        share=("SHARE", "first"), wrb2=("WRB2", "first"), fao90=("FAO90", "first"), awc_mm_m=("AWC", "first"),
        sand=("SAND", "mean"), clay=("CLAY", "mean"), oc=("ORG_CARBON", "mean"), bd=("BULK", "mean"),
        ph=("PH_WATER", "mean")).reset_index()
    return prof


def main():
    prof = component_profiles()
    polys = spatial.district_polygons()
    rows = []
    with rasterio.open(HW / "HWSD2_vidarbha_smu.tif") as src:
        smu = src.read(1)
        for d, poly in polys.items():
            inside = ~geometry_mask([poly.__geo_interface__], smu.shape, src.transform, all_touched=False)
            ids, counts = np.unique(smu[inside], return_counts=True)
            frac = pd.Series(counts / counts.sum(), index=ids)
            p = prof[prof.HWSD2_SMU_ID.isin(ids)].copy()
            p["w"] = p.HWSD2_SMU_ID.map(frac) * p.share / 100
            p = p[p.sand.notna()]
            w = p.w / p.w.sum()
            groups = p.groupby("wrb2").w.sum() / p.w.sum()
            cls = groups.rename(index=GROUP_TO_CLASS).groupby(level=0).sum()
            rows.append({"district": d, "n_pixels": int(inside.sum()),
                         **{k: float((p[k] * w).sum()) for k in ["sand", "clay", "oc", "bd", "ph", "awc_mm_m"]},
                         **{f"share_{g}": round(float(v), 3) for g, v in groups.items()},
                         "dominant_soil_class": cls.idxmax()})
    sd = pd.DataFrame(rows).fillna(0)
    wp, fc, sat = saxton_rawls(sd.sand / 100, sd.clay / 100, sd.oc * 1.724)
    sd["theta_wp"], sd["theta_fc"], sd["theta_sat"] = wp, fc, sat
    sd.to_parquet(PROCESSED / "soil_district.parquet", index=False)

    vid_smus = set(np.unique(smu)) - {65535}
    crow = []
    for name, spec in CLASS_DEF.items():
        p = prof[prof.HWSD2_SMU_ID.isin(vid_smus) & prof.fao90.isin(spec["components"]) & prof.sand.notna()]
        p = p.drop_duplicates(["fao90", "sand", "clay"])
        sand, clay, oc = p.sand.mean(), p.clay.mean(), p.oc.mean()
        wp, fc, sat = saxton_rawls(sand / 100, clay / 100, oc * 1.724)
        crow.append({"soil_class": name, "hwsd_components": ",".join(spec["components"]),
                     "sand": sand, "clay": clay, "oc": oc, "bd": p.bd.mean(), "ph": p.ph.mean(),
                     "theta_wp": wp, "theta_fc": fc, "theta_sat": sat, "awc_ptf_mm_m": 1000 * (fc - wp),
                     "awc_hwsd_mm_m": p.awc_mm_m.mean(), "zr_cap_m": spec["zr_cap_m"],
                     "hydrologic_group": spec["hsg"], "curve_number": spec["cn"]})
    sc = pd.DataFrame(crow)
    sc.to_parquet(PROCESSED / "soil_classes.parquet", index=False)
    pd.set_option("display.width", 200)
    print(sd[["district", "sand", "clay", "oc", "ph", "theta_fc", "theta_wp", "dominant_soil_class"]].round(3))
    print(sc.round(3).to_string())


if __name__ == "__main__":
    main()
