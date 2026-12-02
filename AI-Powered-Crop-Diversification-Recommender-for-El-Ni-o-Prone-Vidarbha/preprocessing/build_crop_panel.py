"""Model 1 target panel from ICRISAT DLD (unapportioned = present-day districts).

Target construction is strictly CAUSAL: for district d, crop c, year Y
   trend_prior(Y) = linear trend of log-yield fitted on the previous <=10 valid
                    years (Y-10 .. Y-1), evaluated at Y; >=5 prior years required
   y_anom(Y)      = log(yield_Y) - trend_prior(Y)
So the target never uses information from year Y or later, and the same
definition applies to training and test rows.

Quality filters (DLD standards page warns that yields of minor crops can be abnormal):
   - area < 1.0 thousand ha in that district-year           -> dropped
   - yield outside crop-specific physical bounds             -> dropped
   - |y_anom| > log(4) (4x above/below trend)                -> dropped as implausible
Outputs: data/processed/crop_panel.parquet, data/processed/prices.parquet
"""
import html
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import DLD_UNAPPORTIONED_NAME, EXTERNAL, KHARIF_CROPS, PROCESSED  # noqa: E402
from crop_params import KAPAS_TO_LINT, MSP_ROWS, PADDY_TO_RICE  # noqa: E402

BOUNDS = {"cotton": (20, 1200)}          # lint kg/ha
DEFAULT_BOUNDS = (50, 6000)              # kg/ha


def causal_trend(years, logy, min_prior=5, window=10):
    out = np.full(len(years), np.nan)
    for i, y in enumerate(years):
        m = (years < y) & (years >= y - window)
        if m.sum() >= min_prior:
            b, a = np.polyfit(years[m], logy[m], 1)
            out[i] = a + b * y
    return out


def build_panel():
    j = json.loads((EXTERNAL / "icrisat_dld/unapportioned/area-production-yield.json").read_text(encoding="utf-8"))
    d = pd.DataFrame(j["data"], columns=[h["header"] for h in j["headers"]])
    inv = {v: k for k, v in DLD_UNAPPORTIONED_NAME.items()}
    d = d[d["State Name"].str.contains("Maharashtra", case=False) & d["Dist Name"].isin(inv)].copy()
    d["district"] = d["Dist Name"].map(inv)
    d["year"] = d.Year.astype(int)
    rows = []
    for crop, col in KHARIF_CROPS.items():
        t = d[["district", "year"]].copy()
        t["crop"] = crop
        t["area_kha"] = d[f"{col} AREA"].astype(float)
        t["prod_kt"] = d[f"{col} PRODUCTION"].astype(float)
        t["yield_kg_ha"] = d[f"{col} YIELD"].astype(float)
        rows.append(t)
    p = pd.concat(rows)
    n0 = len(p)
    p = p[(p.area_kha >= 1.0) & (p.yield_kg_ha > 0)]
    lo_hi = p.crop.map(lambda c: BOUNDS.get(c, DEFAULT_BOUNDS))
    p = p[(p.yield_kg_ha >= lo_hi.str[0]) & (p.yield_kg_ha <= lo_hi.str[1])].copy()
    p["log_yield"] = np.log(p.yield_kg_ha)
    p = p.sort_values(["district", "crop", "year"]).reset_index(drop=True)
    p["trend_prior"] = np.nan
    for (_, _), g in p.groupby(["district", "crop"]):
        p.loc[g.index, "trend_prior"] = causal_trend(g.year.values, g.log_yield.values)
    p["y_anom"] = p.log_yield - p.trend_prior
    n1 = len(p)
    p = p[p.trend_prior.notna() & (p.y_anom.abs() <= np.log(4))]
    p.to_parquet(PROCESSED / "crop_panel.parquet", index=False)
    print(f"crop panel: {n0} raw crop-district-years -> {n1} after area/bounds filters -> {len(p)} with causal "
          f"trend; years {p.year.min()}-{p.year.max()}")
    print(p.groupby("crop").agg(n=("y_anom", "size"), sd=("y_anom", "std"), med_yield=("yield_kg_ha", "median"))
          .round(3).to_string())


def build_prices():
    t = (EXTERNAL / "pib_msp/msp_kharif_2026_27.html").read_text(encoding="utf-8", errors="ignore")
    rows = []
    for r in re.findall(r"<tr.*?</tr>", t, flags=re.S):
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", c))).strip()
                 for c in re.findall(r"<t[dh].*?</t[dh]>", r, flags=re.S)]
        rows.append(cells)
    parsed = {}
    for c in rows:
        nums = [x for x in c if re.fullmatch(r"\d{3,6}", x)]
        label = next((x for x in c[1:3] if x and not re.fullmatch(r"\d+\.?", x)), "")
        if len(nums) >= 2:
            parsed[label] = (float(nums[0]), float(nums[1]))       # (MSP, cost) Rs/quintal
    out = []
    for crop, labels in MSP_ROWS.items():
        vals = [parsed[l] for l in labels]
        msp, cost = np.mean([v[0] for v in vals]), np.mean([v[1] for v in vals])
        factor = {"rice": 1 / PADDY_TO_RICE, "cotton": 1 / KAPAS_TO_LINT}.get(crop, 1.0)
        out.append({"crop": crop, "pib_rows": "+".join(labels), "msp_rs_q": msp, "cost_a2fl_rs_q": cost,
                    "dld_unit_factor": factor,
                    "msp_rs_per_kg_dld_unit": msp / 100 * factor, "cost_rs_per_kg_dld_unit": cost / 100 * factor,
                    "source": "PIB PRID 2260618 (13 May 2026), MSP Kharif Marketing Season 2026-27"})
    pr = pd.DataFrame(out)
    pr.to_parquet(PROCESSED / "prices.parquet", index=False)
    print(pr[["crop", "pib_rows", "msp_rs_q", "cost_a2fl_rs_q", "dld_unit_factor"]].to_string())


if __name__ == "__main__":
    build_panel()
    build_prices()
