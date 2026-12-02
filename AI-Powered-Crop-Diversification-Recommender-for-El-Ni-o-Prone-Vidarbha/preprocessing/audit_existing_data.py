"""Reproducible audit of the existing project datasets (Dataset/) and of the
authoritative external sources fetched by fetch_external.py.

Nothing here trains a model. Correlations and base rates computed below are
exploratory data checks used to justify architecture decisions; they are
written to reports/audit_outputs/ and summarised in reports/dataset_audit.md.

Usage:  python preprocessing/audit_existing_data.py
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import (AUDIT_OUT, DLD_UNAPPORTIONED_NAME, DLD_VIDARBHA, DRY_DAY_MM, EXTERNAL, IMD_LAT0,  # noqa: E402
                    IMD_LON0, IMD_MISSING, IMD_NX, IMD_NY, IMD_RAIN_DIR, IMD_RES,
                    KHARIF_CROPS, RAW, RAW_SNAPSHOT)

AUDIT_OUT.mkdir(parents=True, exist_ok=True)
S = {}  # summary, dumped to audit_summary.json

LONS = IMD_LON0 + IMD_RES * np.arange(IMD_NX)
LATS = IMD_LAT0 + IMD_RES * np.arange(IMD_NY)

# District headquarters (approximate town coordinates). Used ONLY for the audit's
# 3x3-cell (0.75 deg) proxy; the pipeline will use geoBoundaries ADM2 polygons.
HQ = {
    "Nagpur": (21.15, 79.09), "Wardha": (20.74, 78.60), "Bhandara": (21.17, 79.65),
    "Gondia": (21.46, 80.20), "Chandrapur": (19.95, 79.30), "Gadchiroli": (20.18, 80.00),
    "Amravati": (20.93, 77.75), "Akola": (20.71, 77.00), "Washim": (20.11, 77.13),
    "Buldhana": (20.53, 76.18), "Yavatmal": (20.39, 78.12),
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_grd(year: int) -> np.ndarray:
    a = np.fromfile(IMD_RAIN_DIR / f"{year}.grd", dtype="<f4")
    a = a.reshape(a.size // (IMD_NX * IMD_NY), IMD_NY, IMD_NX)
    return np.where(a <= IMD_MISSING + 1, np.nan, a)


def cell(lat, lon):
    return int(np.argmin(abs(LATS - lat))), int(np.argmin(abs(LONS - lon)))


def profile(df: pd.DataFrame) -> dict:
    return {
        "rows": int(len(df)), "cols": int(df.shape[1]),
        "missing_by_col": {c: int(v) for c, v in df.isna().sum().items() if v},
        "sentinel_-999_by_col": {c: int(v) for c, v in (df == -999).sum().items() if v},
        "duplicate_rows": int(df.duplicated().sum()),
    }


def load_dld(name: str) -> pd.DataFrame:
    j = json.loads((EXTERNAL / "icrisat_dld" / name).read_text(encoding="utf-8"))
    cols = [f"{h['header']} ({h['unit']})" if h.get("unit") else h["header"] for h in j["headers"]]
    d = pd.DataFrame(j["data"], columns=cols)
    d = d[(d["State Name"] == "Maharashtra") & d["Dist Name"].isin(DLD_VIDARBHA)].copy()
    d["Year"] = d["Year"].astype(int)
    return d


# ---------------------------------------------------------------- 0. manifest
def manifest():
    rows = []
    for p in sorted(RAW_SNAPSHOT.rglob("*")):
        if p.is_file():
            rows.append({"path": str(p.relative_to(RAW_SNAPSHOT.parent)).replace("\\", "/"),
                         "bytes": p.stat().st_size, "sha256": sha256(p)})
    m = pd.DataFrame(rows)
    m.to_csv(RAW / "MANIFEST_snapshot.csv", index=False)
    grd = m[m.path.str.endswith(".grd")]
    S["manifest"] = {"files": len(m), "grd_files": len(grd),
                     "grd_sizes": grd.bytes.value_counts().to_dict()}


# ------------------------------------------------------------ 1. Model1 files
def audit_model1():
    b = pd.read_csv(RAW_SNAPSHOT / "Model1/baseline_crop_features.csv")
    vc = b.label.value_counts()
    S["baseline_crop_features"] = {
        **profile(b), "n_classes": int(vc.size), "per_class_counts": sorted(set(vc.tolist())),
        "labels": sorted(vc.index.tolist()),
        "non_vidarbha_labels": [l for l in vc.index if l in
                                {"coffee", "apple", "coconut", "grapes", "jute", "papaya", "pomegranate",
                                 "orange", "mango", "banana", "watermelon", "muskmelon", "lentil",
                                 "kidneybeans", "mothbeans"}],
        "has_district_or_year": False,
    }
    m = pd.read_csv(RAW_SNAPSHOT / "Model1/master_crop_climate_vidarbha.csv")
    piv = m.pivot(index="Year", columns="District", values="monsoon_rainfall")
    S["master_crop_climate_vidarbha"] = {
        **profile(m), "districts": sorted(m.District.unique().tolist()),
        "years": [int(m.Year.min()), int(m.Year.max())],
        "crop_columns_present": [c for c in m.columns if "crop" in c.lower() or "yield" in c.lower()],
        "date_column_is_mean_of_yyyymmdd": bool((m.date % 1 != 0).any()),
        "lowest_monsoon_values": m.nsmallest(3, "monsoon_rainfall")[["Year", "District", "monsoon_rainfall"]]
                                 .round(1).to_dict("records"),
        "district_corr_monsoon": piv.corr().round(2).to_dict(),
    }


# ------------------------------------------------------------ 2. Model2 files
def audit_model2():
    oni = pd.read_csv(RAW_SNAPSHOT / "Model2/noaa_oni_1978_2023.csv")
    thr = np.select([oni.ANOM >= 0.5, oni.ANOM <= -0.5], ["El Nino", "La Nina"], "Neutral")
    cpc = pd.read_csv(EXTERNAL / "noaa_cpc/oni.ascii.txt", sep=r"\s+").rename(columns={"YR": "YEAR"})
    mm = oni.merge(cpc, on=["SEAS", "YEAR"], suffixes=("", "_cpc"))
    diff = (mm.ANOM - mm.ANOM_cpc).abs()
    S["noaa_oni_1978_2023"] = {
        **profile(oni), "years": [int(oni.YEAR.min()), int(oni.YEAR.max())],
        "phase_is_single_season_threshold": bool((thr == oni.ENSO_Phase).all()),
        "vs_current_CPC_ONI": {"n": int(len(mm)), "n_abs_diff_gt_0.01": int((diff > 0.01).sum()),
                               "max_abs_diff": round(float(diff.max()), 3)},
        "CPC_latest": cpc.tail(3).to_dict("records"),
    }

    dmi = pd.read_csv(RAW_SNAPSHOT / "Model2/iod_dmi_monthly.csv")
    rows = []
    for line in (EXTERNAL / "noaa_psl/dmi.had.long.data").read_text().splitlines()[1:]:
        p = line.split()
        if len(p) == 13 and p[0].isdigit():
            rows += [(int(p[0]), i + 1, float(v)) for i, v in enumerate(p[1:]) if float(v) > -99]
    psl = pd.DataFrame(rows, columns=["YEAR", "MONTH", "psl"])
    x = dmi.merge(psl, on=["YEAR", "MONTH"], how="left")
    S["iod_dmi_monthly"] = {
        **profile(dmi), "range": [f"{dmi.YEAR.iloc[0]}-{dmi.MONTH.iloc[0]:02d}",
                                  f"{dmi.YEAR.iloc[-1]}-{dmi.MONTH.iloc[-1]:02d}"],
        "matches_NOAA_PSL_HadISST_DMI_exactly": bool(np.allclose(x.DMI_ANOM, x.psl)),
        "mean_by_period": {f"{a}-{b}": round(float(dmi[(dmi.YEAR >= a) & (dmi.YEAR <= b)].DMI_ANOM.mean()), 3)
                           for a, b in [(1870, 1900), (1951, 1980), (1981, 2010), (1991, 2020)]},
    }

    mc = pd.read_csv(RAW_SNAPSHOT / "Model2/macro_climate_train.csv")
    mst = pd.read_csv(RAW_SNAPSHOT / "Model1/master_crop_climate_vidarbha.csv")
    reg = mst.groupby("Year").monsoon_rainfall.mean()
    dep = (reg / reg.mean() - 1) * 100
    z = mc.set_index("YEAR").join(dep.rename("dep"), how="inner")
    S["macro_climate_train"] = {
        **profile(mc), "n_seasons": int(len(mc)),
        "drought_label_rate": round(float(mc.drought_label.mean()), 3),
        "dry_spell_target_values": sorted(mc.dry_spell_risk_target.unique().tolist()),
        "dry_spell_target_is_function_of_drought_label": bool(
            mc.groupby("drought_label").dry_spell_risk_target.nunique().max() == 1),
        "label_vs_3district_deficit": {
            "labelled_1_but_dep_gt_0": z[(z.drought_label == 1) & (z.dep > 0)].index.tolist(),
            "labelled_0_but_dep_lt_-20": z[(z.drought_label == 0) & (z.dep < -20)].index.tolist(),
        },
    }


# ------------------------------------------------------------ 3. Model3 files
def audit_model3():
    w = pd.read_csv(RAW_SNAPSHOT / "Model3/nasa_power_weather_vidarbha_1981_2023.csv")
    w["dt"] = pd.to_datetime(w.Date.astype(str))
    S["nasa_power_weather"] = {
        **profile(w.drop(columns="dt")), "districts": sorted(w.District.unique().tolist()),
        "range": [str(w.dt.min().date()), str(w.dt.max().date())],
        "radiation_first_valid": str(w[w.ALLSKY_SFC_SW_DWN > -900].dt.min().date()),
        "variables": [c for c in w.columns if c not in ("Date", "District", "dt")],
        "missing_for_penman_monteith": ["WS2M (wind speed)", "precipitation (IMD used instead)"],
        "date_gaps": int(sum((g.dt.diff().dt.days > 1).sum() for _, g in w.groupby("District"))),
    }

    s = pd.read_csv(RAW_SNAPSHOT / "Model3/subseasonal_downscaler_train.csv")
    s["dt"] = pd.to_datetime(s.Date.astype(str))
    g = s[s.District == "AKOLA"].reset_index(drop=True)
    rev = lambda x: x[::-1].rolling(14, min_periods=1).sum()[::-1]  # noqa: E731
    dry = (g.rainfall_mm < DRY_DAY_MM).astype(int)
    # Which window reproduces the file's forward targets?
    win = {
        "t..t+13": float(np.isclose(rev(g.rainfall_mm), g.rain_14d_forward_sum).mean()),
        "t+1..t+14": float(np.isclose(rev(g.rainfall_mm).shift(-1), g.rain_14d_forward_sum).mean()),
        "dry(<2.5mm) t..t+13": float((rev(dry) == g.dry_days_next_14d).mean()),
    }
    # Is the rainfall a single nearest IMD cell?
    i, j = cell(20.71, 77.00)
    near = []
    for y in (1990, 2010):
        a = load_grd(y)
        off = 151 + (a.shape[0] == 366)
        near.append(np.corrcoef(a[off:off + 183, i, j],
                                g[g.dt.dt.year == y].rainfall_mm.values)[0, 1])
    jun1 = g[(g.dt.dt.month == 6) & (g.dt.dt.day == 1)].index[1]
    S["subseasonal_downscaler_train"] = {
        **profile(s.drop(columns="dt")), "months": sorted(s.dt.dt.month.unique().tolist()),
        "target_rate_overall": round(float(s.dry_spell_14d_target.mean()), 3),
        "target_rate_by_month": s.groupby(s.dt.dt.month).dry_spell_14d_target.mean().round(2).to_dict(),
        "target_definition": "dry_days_next_14d >= 10 (count, not consecutive)"
        if (s.dry_spell_14d_target == (s.dry_days_next_14d >= 10)).all() else "unknown",
        "forward_window_match_fraction": {k: round(v, 3) for k, v in win.items()},
        "LEAK_day_t_in_both_features_and_target": win["t..t+13"] > 0.99,
        "rolling_features_cross_season_gap_example": {
            "date": int(g.Date[jun1]), "dry_days_past_7d": float(g.dry_days_past_7d[jun1]),
            "rain_today": float(g.rainfall_mm[jun1]),
            "note": "on 1 June the 7-day window already contains 6 dry days -> taken from late November",
        },
        "radiation_pre1984_unique_values": int(s[s.dt.dt.year < 1984].ALLSKY_SFC_SW_DWN.nunique()),
        "corr_with_nearest_IMD_cell_AKOLA": [round(float(c), 4) for c in near],
    }


# ------------------------------------------------------------ 4. Model4 files
def audit_model4():
    w = pd.read_csv(RAW_SNAPSHOT / "Model4/synthetic_soil_water_balance.csv")
    w["dt"] = pd.to_datetime(w.Date.astype(str))
    g = w[w.District == "AKOLA"].reset_index(drop=True)
    b = g[g.dt.dt.strftime("%m%d") == "0601"].index[1]
    S["synthetic_soil_water_balance"] = {
        **profile(w.drop(columns="dt")),
        "ET0_mm_day": {"mean": round(float(w.ET0_mm.mean()), 2), "max": round(float(w.ET0_mm.max()), 2),
                       "by_month": w.groupby(w.dt.dt.month).ET0_mm.mean().round(2).to_dict()},
        "frac_theta_below_PWP": round(float((w.theta_current < w.theta_pwp).mean()), 3),
        "theta_floor": float(w.theta_current.min()),
        "state_carried_across_season_gap": bool(np.isclose(g.theta_next[b - 1], g.theta_current[b])),
        "Kc_rootdepth_not_reset_each_season": {"Kc_on_1_Jun_1982": float(g.Kc[b]),
                                               "root_depth_on_1_Jun_1982": float(g.root_depth_mm[b])},
    }
    sp = pd.read_csv(RAW_SNAPSHOT / "Model4/vidarbha_soil_properties.csv")
    S["vidarbha_soil_properties"] = {**profile(sp), "districts": sp.District.tolist(),
                                     "note": "3 hand-rounded rows; SoilGrids/NBSS&LUP query not reproducible"}


# ------------------------------------------------ 5. IMD grid + climate signal
def audit_imd_and_signal():
    years = sorted(int(p.stem) for p in IMD_RAIN_DIR.glob("*.grd"))
    i0, i1 = np.searchsorted(LATS, 18.5), np.searchsorted(LATS, 21.8)
    j0, j1 = np.searchsorted(LONS, 76.0), np.searchsorted(LONS, 80.8)
    box, cells, dist_daily = {}, {}, {d: {} for d in HQ}
    for y in years:
        a = load_grd(y)
        off = 151 + (a.shape[0] == 366)
        sub = a[off:off + 122, i0:i1, j0:j1]
        box[y] = float(np.nanmean(sub.sum(0)))
        cells[y] = sub.sum(0)
        for d, (la, lo) in HQ.items():
            i, j = cell(la, lo)
            dist_daily[d][y] = np.nanmean(a[off:off + 136, i - 1:i + 2, j - 1:j + 2], axis=(1, 2))  # Jun 1 - Oct 14
    clim = np.mean(list(cells.values()), axis=0)
    artifacts = {y: int((c / clim < 0.4).sum()) for y, c in cells.items() if (c / clim < 0.4).sum() > 3}
    ts = pd.Series(box)
    dep = (ts / ts.mean() - 1) * 100
    S["imd_grid"] = {"years": [years[0], years[-1]], "n_years": len(years),
                     "vidarbha_box_cells": int((i1 - i0) * (j1 - j0)),
                     "vidarbha_box_JJAS_mean_mm": round(float(ts.mean()), 0),
                     "JJAS_CV_pct": round(float(ts.std() / ts.mean() * 100), 1),
                     "years_with_gt3_cells_below_40pct_of_cell_climatology": artifacts}

    # ENSO / IOD vs Vidarbha JJAS rainfall (exploratory)
    cpc = pd.read_csv(EXTERNAL / "noaa_cpc/oni.ascii.txt", sep=r"\s+").pivot(index="YR", columns="SEAS", values="ANOM")
    n34 = pd.read_csv(EXTERNAL / "noaa_cpc/ersst5.nino.mth.91-20.ascii", sep=r"\s+").pivot(index="YR", columns="MON", values="ANOM")
    dmi = pd.read_csv(RAW_SNAPSHOT / "Model2/iod_dmi_monthly.csv").pivot(index="YEAR", columns="MONTH", values="DMI_ANOM")
    preds = {"ONI_DJF": cpc.DJF, "ONI_MAM": cpc.MAM, "Nino34_May": n34[5],
             "ONI_JJA_concurrent": cpc.JJA, "ONI_JAS_concurrent": cpc.JAS,
             "DMI_May": dmi[5], "DMI_Aug_concurrent": dmi[8]}
    corr = {}
    for k, v in preds.items():
        d = pd.concat([dep, v], axis=1).dropna()
        r, p = stats.pearsonr(d.iloc[:, 0], d.iloc[:, 1])
        corr[k] = {"r": round(float(r), 2), "p": round(float(p), 3), "n": int(len(d))}
    el = cpc.JAS.reindex(dep.index) >= 0.5
    S["enso_signal"] = {
        "corr_with_vidarbha_JJAS_departure": corr,
        "el_nino_JAS_years": dep.index[el].tolist(),
        "P(dep<-10%|El Nino JAS)": round(float((dep[el] < -10).mean()), 2),
        "P(dep<-10%|not El Nino)": round(float((dep[~el] < -10).mean()), 2),
    }
    # ENSO persistence: can the JAS state be anticipated at sowing time?
    pe = pd.DataFrame({"may": n34[5], "jun": n34[6], "jas": cpc.JAS}).dropna().loc[:2025]
    S["enso_persistence_r"] = {
        f"{a}-{b}": {"Nino34_May->ONI_JAS": round(float(pe.loc[a:b].corr().loc["may", "jas"]), 2),
                     "Nino34_Jun->ONI_JAS": round(float(pe.loc[a:b].corr().loc["jun", "jas"]), 2)}
        for a, b in [(1950, 1980), (1981, 2025)]}

    # Dry-spell base rates at district scale, window t+1..t+14, issue days 1 Jun - 30 Sep
    def max_run(x):
        best = run = 0
        for v in x:
            run = run + 1 if v else 0
            best = max(best, run)
        return best
    rates = {}
    for d, per_year in dist_daily.items():
        c10 = r7 = r10 = n = 0
        for s in per_year.values():
            dry = s < DRY_DAY_MM
            for t in range(0, 122):
                w = dry[t + 1:t + 15]
                c10 += w.sum() >= 10
                m = max_run(w)
                r7 += m >= 7
                r10 += m >= 10
                n += 1
        rates[d] = {"count>=10": round(c10 / n, 3), "consec>=7": round(r7 / n, 3), "consec>=10": round(r10 / n, 3)}
    S["dry_spell_base_rates_JJAS_issue"] = rates


# --------------------------------------------------------------- 6. ICRISAT DLD
def audit_dld():
    a = load_dld("area-production-yield.json")
    out = {}
    for key, col in KHARIF_CROPS.items():
        ar = a[f"{col} AREA (1000 ha)"].astype(float)
        yl = a[f"{col} YIELD (Kg per ha)"].astype(float)
        ok = (ar > 0) & (yl > 0)
        out[key] = {
            "valid_district_years_1966_2017": int(ok.sum()),
            "valid_district_years_1984_2017": int((ok & (a.Year >= 1984)).sum()),
            "first_valid_year": int(a.Year[ok].min()),
            "mean_area_2010_2017_1000ha": round(float(ar[a.Year >= 2010].clip(lower=0).sum() / 8), 1),
            "median_yield_kg_ha": round(float(yl[ok].median()), 0),
        }
    S["dld_apy"] = {"districts": sorted(a["Dist Name"].unique().tolist()),
                    "years": [int(a.Year.min()), int(a.Year.max())], "rows": int(len(a)), "crops": out}
    shares = a.assign(dec=a.Year // 10 * 10).groupby("dec")[
        [f"{c} AREA (1000 ha)" for c in KHARIF_CROPS.values()]].apply(lambda g: g.astype(float).clip(lower=0).sum())
    shares.columns = list(KHARIF_CROPS)
    (shares.div(shares.sum(axis=1), axis=0) * 100).round(1).to_csv(AUDIT_OUT / "dld_kharif_area_share_by_decade.csv")

    ir = load_dld("cropwise-irrigated-area.json")
    icols = [c for c in ir.columns if "IRRIGATED AREA" in c]
    valid = ir[icols].astype(float).gt(-1).any(axis=1)
    S["dld_irrigation"] = {"years": [int(ir.Year.min()), int(ir.Year.max())],
                           "last_year_with_any_crop_irrigation_value": int(ir.Year[valid].max())}

    # Year convention: does the DLD year Y match the JJAS rainfall of Y or Y-1?
    mst = pd.read_csv(RAW_SNAPSHOT / "Model1/master_crop_climate_vidarbha.csv")
    rain = mst[mst.District != "AMRAVATI"].groupby("Year").monsoon_rainfall.mean()  # skip 2009 cell artifact
    res = {}
    for key in ("soybean", "cotton", "kharif_sorghum", "pigeonpea"):
        col = KHARIF_CROPS[key]
        y = a[a["Dist Name"].isin(["Akola", "Nagpur"])].copy()
        y["yl"] = y[f"{col} YIELD (Kg per ha)"].astype(float)
        y = y[y.yl > 0].groupby("Year").yl.mean()
        y = y.loc[1985:]
        anom = y / y.rolling(7, center=True, min_periods=3).median() - 1  # exploratory detrend only
        res[key] = {lag: round(float(pd.concat([anom, rain.shift(lag)], axis=1).dropna().corr().iloc[0, 1]), 2)
                    for lag in (0, 1)}
    S["dld_year_convention_check_corr"] = {"note": "corr(yield anomaly in DLD year Y, JJAS rain of Y-lag)", **res}


def audit_dld_unapportioned():
    j = json.loads((EXTERNAL / "icrisat_dld/unapportioned/area-production-yield.json").read_text(encoding="utf-8"))
    d = pd.DataFrame(j["data"], columns=[h["header"] for h in j["headers"]])
    names = list(DLD_UNAPPORTIONED_NAME.values())
    d = d[(d["State Name"].str.contains("Maharashtra", case=False)) & d["Dist Name"].isin(names)].copy()
    d["Year"] = d.Year.astype(int)
    crops = {}
    for key, col in KHARIF_CROPS.items():
        ar, yl = d[f"{col} AREA"].astype(float), d[f"{col} YIELD"].astype(float)
        crops[key] = int(((ar > 0) & (yl > 0)).sum())
    # Year convention: Vidarbha-wide soybean yield in known Kharif drought / El Nino years
    soy = d[d["SOYABEAN YIELD"].astype(float) > 0].groupby("Year")["SOYABEAN YIELD"].apply(
        lambda s: s.astype(float).median())
    ratio = (soy / soy.rolling(7, center=True, min_periods=3).median()).round(2)
    S["dld_unapportioned_apy"] = {
        "districts_found": sorted(d["Dist Name"].unique().tolist()),
        "n_districts": int(d["Dist Name"].nunique()),
        "years": [int(d.Year.min()), int(d.Year.max())],
        "valid_district_years_per_crop": crops,
        "soybean_yield_ratio_to_7yr_median_in_drought_years": {int(y): float(ratio.get(y, np.nan))
                                                               for y in (2002, 2009, 2014, 2015)},
    }


def main():
    for f in (manifest, audit_model1, audit_model2, audit_model3, audit_model4, audit_imd_and_signal, audit_dld,
              audit_dld_unapportioned):
        print("running", f.__name__)
        f()
    (AUDIT_OUT / "audit_summary.json").write_text(json.dumps(S, indent=2, default=str))
    print("wrote", AUDIT_OUT / "audit_summary.json")


if __name__ == "__main__":
    main()
