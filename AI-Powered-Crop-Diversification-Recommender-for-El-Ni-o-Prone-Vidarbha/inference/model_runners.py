"""Load the four SELECTED models and produce their outputs for a farmer query.

Feature construction re-uses the training code (train_model_0X) so that
inference features are computed exactly as in training (no train/serve skew).
Every function respects the issue date: only data available on/before it are used.
"""
import sys
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]
for p in ("preprocessing", "training", "inference"):
    sys.path.insert(0, str(ROOT / p))
import data_access  # noqa: E402
import train_model_01 as t1  # noqa: E402
import train_model_02 as t2  # noqa: E402
import train_model_03 as t3  # noqa: E402
from config import VIDARBHA_DISTRICTS  # noqa: E402
from crop_params import CROPS  # noqa: E402
from fao56_sim import simulate  # noqa: E402

MODELS = ROOT / "models"


@lru_cache(maxsize=None)
def bundle(name: str):
    return joblib.load(MODELS / name)


# ------------------------------------------------------------------ Model 2
def seasonal_risk(year: int, issue: pd.Timestamp) -> pd.DataFrame:
    key = "jul1" if issue >= pd.Timestamp(year, 7, 1) else "jun1"
    b = bundle(f"model_02/{key}/best_model.joblib")
    r = data_access.extended_rain(str(issue.date() - pd.Timedelta(days=1)))
    r = r[r.date < issue]                                   # nothing on/after the issue date
    df = t2.build_dataset(key, r=r[["date", "district", "rain_mm"]], include_year=year)
    d = t2.inference_features(df, year, b)
    pred = b["model"].predict(d[b["features"]])
    sd = b["predictive_sd"]
    out = d[["district", "nino34_latest", "dmi_latest", "tierA_oni_jas", "rain_mam_dep", "prev_jjas_dep"]].copy()
    out["issue_model"] = key
    out["pred_dep"], out["sd"] = pred, sd
    out["p_deficient"] = norm.cdf((b["deficient_threshold"] - pred) / sd)
    out["p_deficient_climatology"] = out.district.map(b["climatological_p_deficient"])
    return out.set_index("district")


# ------------------------------------------------------------------ Model 3
def dry_spell_risk(issue: pd.Timestamp) -> pd.DataFrame:
    """P(>=7 and >=10 consecutive dry days within the 14 days after the issue date), all districts."""
    last_obs = issue - pd.Timedelta(days=1)              # forecast issued at end of the previous day
    r = data_access.extended_rain(str(last_obs.date()))
    r = r[r.date <= last_obs]
    df = t3.build_dataset(r=r[["date", "district", "rain_mm"]], w=data_access.weather(), inference=True)
    row = df[df.date == last_obs].copy()
    data_as_of = last_obs
    if row.empty:
        available = df[df.date < issue]
        if available.empty:
            raise ValueError(f"No weather data is available before {issue.date()} for the selected district")
        data_as_of = available.date.max()
        row = available[available.date == data_as_of].copy()
    if row.empty:
        raise ValueError(f"No weather data is available for the selected district before {issue.date()}")
    res = {}
    for tag, path in (("p7", "model_03/best_model.joblib"), ("p10", "model_03/severe_Y10/best_model.joblib")):
        b = bundle(path)
        key = list(zip(row.district, row.day_of_season.clip(0, 121)))
        row["clim_prob"] = [b["clim_prob"].get(k, np.nan) for k in key]
        row["rain_7_anom"] = row.rain_sum_7 - [b["rain7_normal"].get(k, np.nan) for k in key]
        row["season_cum_anom"] = row.season_cum - [b["season_cum_normal"].get(k, np.nan) for k in key]
        X = t3.matrix(row, b["algo"])
        probabilities = b["model"].predict_proba(X)
        if probabilities.shape[1] < 2:
            raw = np.full(len(X), float(b["model"].classes_[0]))
        else:
            raw = probabilities[:, 1]
        res[tag] = b["calibrator"].predict(raw)
        res[f"{tag}_climatology"] = row.clim_prob.values
    out = pd.DataFrame(res, index=row.district.values)
    out["p10"] = np.minimum(out.p10, out.p7)          # enforce P(>=10) <= P(>=7)
    out["rain_source_last14"] = [
        "power_qm" if (r[(r.district == d) & (r.date > last_obs - pd.Timedelta(days=14))].source == "power_qm").any()
        else "imd" for d in out.index]
    out["data_as_of"] = str(data_as_of.date())
    return out


# ------------------------------------------------------------------ Model 4
def soil_water_forecast(district, crop, soil_row, irrigation, sow_date, issue, rain_obs, et0_obs, rain7_hist):
    """Current simulated root-zone state at the issue date and the ML forecast 14 days ahead."""
    b = bundle("model_04/best_model.joblib")
    year = issue.year
    start = pd.Timestamp(year, 6, 1)
    t = (issue - start).days
    sow = (sow_date - start).days
    n = len(rain_obs)
    sim = simulate(rain_obs[:, None], et0_obs[:, None], np.array([sow]), [crop], [soil_row.theta_fc],
                   [soil_row.theta_wp], [soil_row.zr_cap_m], [soil_row.curve_number], irrigation)
    ti = min(t, n - 1)
    das = ti - sow
    kc_future = sim["kc"][ti, 0]
    L = CROPS[crop]["L"]
    from fao56_sim import kc_curve
    kc14 = float(kc_curve(np.array([das + 14]), CROPS[crop]["kc"], L)[0]) if das + 14 >= 0 else 0.3
    doy = issue.dayofyear
    clim_r = b["clim_rain"][district]
    clim_e = b["clim_et0"][district]
    idx = ((np.arange(1, 15) + doy - 1) % 365) + 1
    feats = {"raw_frac_t": sim["raw_frac"][ti, 0], "dr_t": sim["Dr"][ti, 0], "taw": sim["TAW"][ti, 0],
             "theta_fc": soil_row.theta_fc, "theta_wp": soil_row.theta_wp,
             "zr_cap": soil_row.zr_cap_m if not np.isnan(soil_row.zr_cap_m) else 2.0,
             "cn": soil_row.curve_number, "das": das, "stage": sim["stage"][ti, 0], "kc_t": kc_future,
             "kc_t14": np.nan_to_num(kc14, nan=0.3), "rain_sum_3": rain7_hist[-3:].sum(),
             "rain_sum_7": rain7_hist[-7:].sum(), "rain_sum_14": rain7_hist[-14:].sum(),
             "rain_sum_30": rain7_hist[-30:].sum(), "et0_mean_7": et0_obs[max(ti - 6, 0):ti + 1].mean(),
             "clim_rain_next14": clim_r.loc[idx].sum(), "clim_et0_next14": clim_e.loc[idx].sum(),
             "irrig": {"none": 0, "protective": 1, "assured": 2}[irrigation],
             "doy_sin": np.sin(2 * np.pi * doy / 365.25), "doy_cos": np.cos(2 * np.pi * doy / 365.25)}
    X = pd.DataFrame([feats])
    from crop_params import CROP_LIST
    for c in CROP_LIST:
        X[f"crop_{c}"] = float(c == crop)
    for d in VIDARBHA_DISTRICTS:
        X[f"dist_{d}"] = float(d == district)
    pred = float(np.clip(b["model"].predict(X[b["features"]])[0], 0, 1))
    return {"raw_frac_now": float(feats["raw_frac_t"]), "raw_frac_14d": pred, "das_at_issue": int(das),
            "model": b["algo"]}


# ------------------------------------------------------------------ Model 1
def yield_anomaly(features: pd.DataFrame) -> np.ndarray:
    b = bundle("model_01/best_model.joblib")
    X = t1.matrix(features, b["algo"], b["features"])
    return b["model"].predict(X)


def m1_residual_sd():
    return bundle("model_01/best_model.joblib")["residual_sd_by_crop"]
