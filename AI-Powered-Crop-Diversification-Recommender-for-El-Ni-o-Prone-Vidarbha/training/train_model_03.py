"""MODEL 3 - Sub-seasonal dry-spell risk, next 14 days (11 districts, JJAS issue days).

Targets (dry day = IMD rain < 2.5 mm; window strictly t+1 .. t+14):
  Y7  = 1 if the longest run of consecutive dry days inside t+1..t+14 is >= 7   (PRIMARY)
  Y10 = 1 if that run is >= 10                                                   (secondary, severe)
Issue days: 1 June - 30 September; forecast issued at the end of day t.

Leakage controls:
  * Rain features use days <= t only, computed on the CONTINUOUS calendar series (no
    Nov -> Jun joins: every year's full Jan-Dec record exists).
  * NASA POWER weather is lagged 2 days (operational latency); OMI uses available_from <= t;
    Nino-3.4 uses the latest month published by t.
  * Climatologies (DOY rain normals, climatological P(Y), Markov parameters) are fitted on
    TRAINING years only.
Split (blocked by year): train 1991-2012 | validate 2013-2018 (tuning, calibration,
threshold, selection) | test 2019-last (touched once). OMI starts 1991.
Candidates: Random Forest, XGBoost, LightGBM, CatBoost.
Baselines: DOY climatology, first-order Markov chain (exact DP), logistic regression.
"""
import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALGO_NAMES, ALGOS, ROOT, SEED, Timer, clf_metrics, make_model, save_json, set_seeds  # noqa: E402
from config import DRY_DAY_MM, PROCESSED, VIDARBHA_DISTRICTS  # noqa: E402

OUT = ROOT / "models" / "model_03"
TRAIN, VAL = (1991, 2012), (2013, 2018)
H = 14
# Tuning history (documented in reports/model_03_comparison.md):
#  round 1 = first grid. On VALIDATION every tree model scored below the logistic baseline,
#  i.e. the grid only contained high-capacity settings. Round 2 ADDS strongly regularised
#  settings; the search space is the union and selection is still made on validation only.
GRIDS_ROUND1 = {
    "rf": {"n_estimators": [300], "min_samples_leaf": [20, 80], "max_features": ["sqrt", 0.4]},
    "xgboost": {"n_estimators": [300, 600], "learning_rate": [0.05], "max_depth": [4, 6], "subsample": [0.8],
                "colsample_bytree": [0.8], "min_child_weight": [10]},
    "lightgbm": {"n_estimators": [300, 600], "learning_rate": [0.05], "num_leaves": [15, 31], "min_child_samples": [50],
                 "subsample": [0.8], "subsample_freq": [1], "colsample_bytree": [0.8]},
    "catboost": {"iterations": [500, 1000], "learning_rate": [0.05], "depth": [4, 6]},
}
GRIDS_ROUND2 = {
    "rf": {"n_estimators": [300], "min_samples_leaf": [200, 500], "max_features": [0.2, "sqrt"], "max_depth": [8]},
    "xgboost": {"n_estimators": [150, 300], "learning_rate": [0.03], "max_depth": [2, 3], "subsample": [0.7],
                "colsample_bytree": [0.6], "min_child_weight": [50], "reg_lambda": [10.0]},
    "lightgbm": {"n_estimators": [150, 300], "learning_rate": [0.03], "num_leaves": [4, 8], "min_child_samples": [200],
                 "subsample": [0.7], "subsample_freq": [1], "colsample_bytree": [0.6], "reg_lambda": [10.0]},
    "catboost": {"iterations": [300, 600], "learning_rate": [0.03], "depth": [3, 4], "l2_leaf_reg": [10.0]},
}
GRIDS = {a: [GRIDS_ROUND1[a], GRIDS_ROUND2[a]] for a in GRIDS_ROUND1}


def configs(algo):
    for rnd, grid in enumerate(GRIDS[algo], 1):
        for combo in itertools.product(*grid.values()):
            yield rnd, dict(zip(grid.keys(), combo))


def run_length_ending(dry: np.ndarray) -> np.ndarray:
    out = np.zeros(len(dry), int)
    run = 0
    for i, v in enumerate(dry):
        run = run + 1 if v else 0
        out[i] = run
    return out


def future_max_run(dry: np.ndarray, h: int = H) -> np.ndarray:
    """Longest dry run inside t+1..t+h (NaN if the window is incomplete)."""
    n = len(dry)
    out = np.full(n, np.nan)
    for t in range(n - h):
        best = run = 0
        for v in dry[t + 1:t + 1 + h]:
            run = run + 1 if v else 0
            best = max(best, run)
        out[t] = best
    return out


def build_dataset(r: pd.DataFrame | None = None, w: pd.DataFrame | None = None, inference: bool = False,
                  districts=VIDARBHA_DISTRICTS) -> pd.DataFrame:
    """Training: r/w default to the processed IMD/POWER tables. Inference: pass an extended
    rain table (e.g. IMD + quantile-mapped POWER for the current year) and inference=True to keep
    rows whose 14-day target window is still in the future."""
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet") if r is None else r
    w = pd.read_parquet(PROCESSED / "weather_daily.parquet") if w is None else w
    omi = pd.read_parquet(PROCESSED / "omi_daily.parquet")
    n34 = pd.read_parquet(PROCESSED / "nino34_monthly.parquet").sort_values("available_from")
    last_year = int(r.date.dt.year.max())
    frames = []
    for d in districts:
        s = r[r.district == d].set_index("date").rain_mm.sort_index()
        s = s[s.index.year >= 1990]
        full = pd.date_range(s.index.min(), s.index.max())
        assert len(full) == len(s), "rainfall series must be continuous"
        f = pd.DataFrame(index=s.index)
        f["rain_t"] = s
        for k in (3, 7, 14, 30, 60):
            f[f"rain_sum_{k}"] = s.rolling(k).sum()
        dry = (s < DRY_DAY_MM).values
        for k in (7, 14, 30):
            f[f"rainy_days_{k}"] = pd.Series(~dry, index=s.index).rolling(k).sum()
        f["cur_dry_run"] = run_length_ending(dry)
        big = (s >= 20).values
        last_big = pd.Series(np.where(big, np.arange(len(s)), np.nan), index=s.index).ffill()
        f["days_since_20mm"] = np.arange(len(s)) - last_big.values
        jun1 = pd.to_datetime(s.index.year.astype(str) + "-06-01")
        f["season_cum"] = s.where(s.index >= jun1, 0).groupby(s.index.year).cumsum()
        mr = future_max_run(dry)
        f["future_max_run"] = mr
        f["Y7"] = np.where(np.isnan(mr), np.nan, (mr >= 7).astype(float))
        f["Y10"] = np.where(np.isnan(mr), np.nan, (mr >= 10).astype(float))
        f["today_dry"] = dry.astype(int)
        f["district"] = d
        # NASA POWER, lagged 2 days
        wd = w[w.district == d].set_index("date").sort_index()
        met = wd[["tmax", "tmin", "rh", "u2", "rs", "vpd_kpa", "et0_mm", "gwetroot"]].shift(2)
        for c in ["tmax", "tmin", "rh", "u2", "rs", "vpd_kpa", "et0_mm"]:
            f[f"{c}_l2"] = met[c].reindex(f.index)
            f[f"{c}_7d"] = met[c].rolling(7).mean().reindex(f.index)
        f["rh_change3"] = (met.rh - met.rh.shift(3)).reindex(f.index)
        frames.append(f)
    df = pd.concat(frames).reset_index().rename(columns={"index": "date"})
    df = df.merge(r.groupby("date").rain_mm.mean().rolling(7).sum().rename("region_rain_7").reset_index(), on="date")
    # OMI (available 2 days after date): use value at t-2
    om = omi.set_index("date")[["pc1", "pc2", "amp", "omi_sin", "omi_cos"]]
    om.index = om.index + pd.Timedelta(days=2)
    df = df.merge(om.add_prefix("omi_"), left_on="date", right_index=True, how="left")
    # latest Nino-3.4 published by date t
    df = df.sort_values("date")
    df["date"] = pd.DatetimeIndex(pd.to_datetime(df["date"])).as_unit("ns")
    n34["available_from"] = pd.DatetimeIndex(pd.to_datetime(n34["available_from"])).as_unit("ns")
    nino = n34[["available_from", "nino34_anom"]].rename(columns={"available_from": "date"})
    nino["date"] = pd.DatetimeIndex(nino["date"]).as_unit("ns")
    df = pd.merge_asof(df, nino,
                       on="date", direction="backward")
    df["year"], df["month"] = df.date.dt.year, df.date.dt.month
    df["day_of_season"] = (df.date - pd.to_datetime(df.year.astype(str) + "-06-01")).dt.days
    doy = df.date.dt.dayofyear
    df["doy_sin"], df["doy_cos"] = np.sin(2 * np.pi * doy / 365.25), np.cos(2 * np.pi * doy / 365.25)
    if inference:
        return df.reset_index(drop=True)
    df = df[(df.month.between(6, 9)) & (df.year >= 1991) & df.Y7.notna()].copy()
    df.attrs["last_year"] = last_year
    return df.reset_index(drop=True)


def add_climatology(df, train_mask, target):
    """District x day-of-season climatological P(target) and rain normals from training years."""
    tr = df[train_mask]
    p = tr.groupby(["district", "day_of_season"])[target].mean()
    p = p.groupby(level=0).transform(lambda x: x.rolling(15, center=True, min_periods=1).mean())
    df["clim_prob"] = pd.MultiIndex.from_frame(df[["district", "day_of_season"]]).map(p).astype(float)
    n7 = tr.groupby(["district", "day_of_season"]).rain_sum_7.mean()
    df["rain_7_anom"] = df.rain_sum_7 - pd.MultiIndex.from_frame(df[["district", "day_of_season"]]).map(n7).astype(float)
    nc = tr.groupby(["district", "day_of_season"]).season_cum.mean()
    df["season_cum_anom"] = df.season_cum - pd.MultiIndex.from_frame(df[["district", "day_of_season"]]).map(nc).astype(float)
    return df


def markov_probability(df, train_mask, k):
    """P(max dry run >= k within t+1..t+H) under a first-order Markov chain whose transition
    probabilities are estimated per district x month on training years (exact DP)."""
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet")
    r = r[r.date.dt.year.isin(df[train_mask].year.unique())].sort_values(["district", "date"])
    r["dry"] = r.rain_mm < DRY_DAY_MM
    r["prev_dry"] = r.groupby("district").dry.shift(1)
    r["month"] = r.date.dt.month
    r = r.dropna(subset=["prev_dry"])
    pdd = r[r.prev_dry == True].groupby(["district", "month"]).dry.mean()      # noqa: E712
    pwd = r[r.prev_dry == False].groupby(["district", "month"]).dry.mean()     # noqa: E712
    out = np.zeros(len(df))
    for i, (d, m, today) in enumerate(zip(df.district, df.month, df.today_dry)):
        a, b = pdd.get((d, m), 0.5), pwd.get((d, m), 0.5)
        # state: current run length within the window (0..k-1); absorbing 'hit'
        dist = np.zeros(k)
        hit = 0.0
        p_dry_first = a if today else b
        dist[1 if k > 1 else 0] += p_dry_first
        dist[0] += 1 - p_dry_first
        if k == 1:
            hit = p_dry_first
        for _ in range(H - 1):
            new = np.zeros(k)
            new[0] = dist[0] * (1 - b) + dist[1:].sum() * (1 - a)
            new[1] += dist[0] * b
            for rl in range(1, k - 1):
                new[rl + 1] += dist[rl] * a
            hit += dist[k - 1] * a
            dist = new
        out[i] = hit + 0.0
    return out


FEATURES = ["rain_t", "rain_sum_3", "rain_sum_7", "rain_sum_14", "rain_sum_30", "rain_sum_60", "rainy_days_7",
            "rainy_days_14", "rainy_days_30", "cur_dry_run", "days_since_20mm", "season_cum", "season_cum_anom",
            "rain_7_anom", "region_rain_7", "tmax_l2", "tmin_l2", "rh_l2", "u2_l2", "rs_l2", "vpd_kpa_l2", "et0_mm_l2",
            "tmax_7d", "tmin_7d", "rh_7d", "u2_7d", "rs_7d", "vpd_kpa_7d", "et0_mm_7d", "rh_change3",
            "omi_pc1", "omi_pc2", "omi_amp", "omi_omi_sin", "omi_omi_cos", "nino34_anom", "day_of_season",
            "doy_sin", "doy_cos", "clim_prob"]


def matrix(df, algo):
    X = df[FEATURES].copy()
    if algo == "catboost":
        X["district"] = df.district.astype(str)
    else:
        for d in VIDARBHA_DISTRICTS:
            X[f"dist_{d}"] = (df.district == d).astype(float)
    return X


def fit(algo, params, X, y):
    m = make_model(algo, "clf", params)
    if algo == "catboost":
        m.fit(X, y, cat_features=["district"])
    else:
        m.fit(X, y)
    return m


def best_f1_threshold(y, p):
    grid = np.linspace(0.05, 0.9, 86)
    f = [f1_score(y, p >= t, zero_division=0) for t in grid]
    return float(grid[int(np.argmax(f))])


def run(target="Y7"):
    set_seeds()
    out = OUT if target == "Y7" else OUT / "severe_Y10"
    out.mkdir(parents=True, exist_ok=True)
    df = build_dataset()
    last = df.year.max()
    trm, vam, tem = df.year.between(*TRAIN), df.year.between(*VAL), df.year > VAL[1]
    df = add_climatology(df, trm, target)
    y = df[target].astype(int)
    print(f"[{target}] rows {len(df):,}; train {trm.sum():,} val {vam.sum():,} test {tem.sum():,} "
          f"(test years {VAL[1] + 1}-{last}); base rates train {y[trm].mean():.3f} val {y[vam].mean():.3f} "
          f"test {y[tem].mean():.3f}", flush=True)
    comp, preds, tuning, best, models, calib = [], {}, [], {}, {}, {}
    k = 7 if target == "Y7" else 10

    def record(name, key, role, pv, pt, secs, params=None, note=""):
        thr = best_f1_threshold(y[vam], pv)
        mv, mt = clf_metrics(y[vam], pv, thr), clf_metrics(y[tem], pt, thr)
        comp.append({"algorithm": name, "algo_key": key, "role": role,
                     "validation_method": f"blocked by year: train {TRAIN[0]}-{TRAIN[1]}, validate {VAL[0]}-{VAL[1]}, "
                                          f"test {VAL[1] + 1}-{last}",
                     **{f"val_{m}": v for m, v in mv.items()}, **{f"test_{m}": v for m, v in mt.items()},
                     "training_time_s": round(secs, 1), "hyperparameters": params, "notes": note})
        preds[key] = (pv, pt)
        print(f"{key:12s} val PR-AUC={mv['pr_auc']:.3f} AUC={mv['roc_auc']:.3f} BSS={mv['bss']:+.3f} | test PR-AUC="
              f"{mt['pr_auc']:.3f} AUC={mt['roc_auc']:.3f} BSS={mt['bss']:+.3f} recall={mt['recall']:.3f} "
              f"F1={mt['f1']:.3f}", flush=True)

    with Timer() as t:
        pc = df.clim_prob.values
    record("DOY climatology", "climatology", "baseline", pc[vam], pc[tem], t.s)
    with Timer() as t:
        pm = markov_probability(df, trm, k)
    record("Markov chain (1st order)", "markov", "baseline", pm[vam], pm[tem], t.s)
    with Timer() as t:
        Xl = matrix(df, "rf").fillna(0)
        lr = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, C=0.5)).fit(Xl[trm], y[trm])
        pl = lr.predict_proba(Xl)[:, 1]
    record("Logistic regression", "logistic", "baseline", pl[vam], pl[tem], t.s)

    for algo in ALGOS:
        with Timer() as t:
            X = matrix(df, algo)
            bestp = None
            for rnd, params in configs(algo):
                m = fit(algo, params, X[trm], y[trm])
                pr = average_precision_score(y[vam], m.predict_proba(X[vam])[:, 1])
                tuning.append({"algorithm": algo, "round": rnd, **params, "val_pr_auc": pr})
                if bestp is None or pr > bestp[1]:
                    bestp = (params, pr, m)
            best[algo], m = bestp[0], bestp[2]
            raw = m.predict_proba(X)[:, 1]
            iso = IsotonicRegression(out_of_bounds="clip").fit(raw[vam], y[vam])   # calibrated on validation
            p = iso.predict(raw)
            models[algo], calib[algo] = m, iso
        record(ALGO_NAMES[algo], algo, "candidate", p[vam], p[tem], t.s, best[algo],
               "isotonic calibration fitted on validation years")

    comp = pd.DataFrame(comp)
    c = comp[comp.role == "candidate"]
    sel = c.loc[c.val_pr_auc.idxmax(), "algo_key"]
    comp["selected"] = comp.algo_key == sel
    comp.to_csv(out / "model_comparison.csv", index=False)
    pd.DataFrame(tuning).to_csv(out / "tuning_results.csv", index=False)
    vr = pd.concat([df.loc[vam, ["district", "date", "year", target]], df.loc[tem, ["district", "date", "year", target]]])
    for key, (pv, pt) in preds.items():
        vr[f"p_{key}"] = np.concatenate([pv, pt])
    vr.to_csv(out / "validation_results.csv", index=False)
    imps = []
    for algo in ALGOS:
        names = list(matrix(df.head(1), algo).columns)
        v = models[algo].get_feature_importance() if algo == "catboost" else models[algo].feature_importances_
        v = np.asarray(v, float) / np.sum(v)
        imps += [{"algorithm": algo, "feature": f, "importance_normalised": x} for f, x in zip(names, v)]
        joblib.dump({"model": models[algo], "calibrator": calib[algo]}, out / f"candidate_{algo}.joblib")
    pd.DataFrame(imps).to_csv(out / "feature_importance.csv", index=False)
    thr = float(comp.loc[comp.selected, "val_threshold"].iloc[0])
    tr = df[trm]
    clim_tab = tr.groupby(["district", "day_of_season"])[target].mean().groupby(level=0).transform(
        lambda x: x.rolling(15, center=True, min_periods=1).mean())
    joblib.dump({"model": models[sel], "calibrator": calib[sel], "algo": sel, "features": FEATURES,
                 "districts": VIDARBHA_DISTRICTS, "threshold": thr, "target": target,
                 "clim_prob": clim_tab.to_dict(),
                 "rain7_normal": tr.groupby(["district", "day_of_season"]).rain_sum_7.mean().to_dict(),
                 "season_cum_normal": tr.groupby(["district", "day_of_season"]).season_cum.mean().to_dict()},
                out / "best_model.joblib")
    save_json({"target": target, "definition": f"longest run of days with rain < {DRY_DAY_MM} mm within t+1..t+{H} "
                                               f">= {k}", "features": FEATURES, "seed": SEED, "train": TRAIN,
               "validate": VAL, "test": [VAL[1] + 1, int(last)], "grids": GRIDS, "best_params": best, "selected": sel,
               "selection_metric": "highest validation PR-AUC (after isotonic calibration on validation)",
               "decision_threshold": thr, "threshold_rule": "maximise F1 on validation years",
               "leakage_controls": ["rain features <= t", "POWER lag 2 days", "OMI available_from <= t",
                                    "Nino-3.4 by publication date", "climatologies from training years only",
                                    "target window t+1..t+14"]}, out / "training_config.json")
    save_json(FEATURES, out / "feature_list.json")
    df.loc[:, ["district", "date", "year"] + FEATURES + ["Y7", "Y10"]].to_parquet(PROCESSED / "m3_dataset.parquet", index=False)
    print("selected:", sel)


if __name__ == "__main__":
    run(sys.argv[1] if len(sys.argv) > 1 else "Y7")
