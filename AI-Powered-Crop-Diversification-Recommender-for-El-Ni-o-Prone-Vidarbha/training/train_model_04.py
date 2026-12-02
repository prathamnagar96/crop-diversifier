"""MODEL 4 - Root-zone soil-water forecast: relative available water 14 days ahead.

DATA TYPE: the target is SIMULATED. The FAO-56 water-balance simulator
(preprocessing/fao56_sim.py, physics) is driven by OBSERVED weather (IMD rainfall,
NASA POWER ET0) for 11 districts x 1981-last x 8 crops x 4 farmer soil classes x
2 irrigation modes. No field soil-moisture observations exist for Vidarbha in open
data; the simulator is checked separately against MERRA-2 reanalysis root-zone
wetness (see validate_simulator()).

Task: at issue day t (weekly from sowing to end of season) predict
      raw_frac(t+14) = 1 - Dr(t+14)/TAW
using only information available at t: current simulated state, soil, crop stage,
recent weather, and climatological expectations for t+1..t+14 (training years only).
Future rainfall is NOT an input.

Comparators:
  persistence      raw_frac(t+14) = raw_frac(t)
  FAO-56 physics   simulator run 14 days ahead with district day-of-year CLIMATOLOGICAL
                   rain/ET0 (a legitimate physics forecast; not an ML model)
  candidates       Random Forest, XGBoost, LightGBM, MLP (neural network)
Split (blocked by year): train 1981-2008 | validate 2009-2016 | test 2017-last.
"""
import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALGO_NAMES, ROOT, SEED, Timer, make_model, reg_metrics, save_json, set_seeds  # noqa: E402
from config import PROCESSED, VIDARBHA_DISTRICTS  # noqa: E402
from crop_params import CROP_LIST, CROPS  # noqa: E402
from fao56_sim import IRRIGATION, simulate  # noqa: E402
import seasons  # noqa: E402

OUT = ROOT / "models" / "model_04"
TRAIN, VAL = (1981, 2008), (2009, 2016)
H, STEP = 14, 7
SOILS = ["deep_black", "medium_black", "shallow", "red_lateritic"]
IRR = ["none", "protective"]
MAX_TRAIN_ROWS = 250_000
ALGOS4 = ["rf", "xgboost", "lightgbm", "mlp"]
GRIDS = {
    "rf": {"n_estimators": [200], "min_samples_leaf": [10, 40], "max_features": [0.5]},
    "xgboost": {"n_estimators": [400, 800], "learning_rate": [0.05], "max_depth": [6, 8], "subsample": [0.8],
                "colsample_bytree": [0.8]},
    "lightgbm": {"n_estimators": [400, 800], "learning_rate": [0.05], "num_leaves": [31, 63], "subsample": [0.8],
                 "subsample_freq": [1], "colsample_bytree": [0.8]},
    # MLP round 1 used a fixed learning rate of 1e-3 and reached only persistence-level validation
    # RMSE (~0.23); a subset check showed the learning rate was the problem. Round 2 ADDS lower
    # learning rates and stronger L2 (union search, selection on validation only).
    "mlp": [{"hidden_layer_sizes": [(64, 64), (128, 64, 32)], "alpha": [1e-4, 1e-3], "learning_rate_init": [1e-3]},
            {"hidden_layer_sizes": [(64, 64), (128, 64)], "alpha": [1e-3, 1e-2], "learning_rate_init": [3e-4]}],
}


def configs(algo):
    grids = GRIDS[algo] if isinstance(GRIDS[algo], list) else [GRIDS[algo]]
    for rnd, grid in enumerate(grids, 1):
        for combo in itertools.product(*grid.values()):
            yield rnd, dict(zip(grid.keys(), combo))
NUM = ["raw_frac_t", "dr_t", "taw", "theta_fc", "theta_wp", "zr_cap", "cn", "das", "stage", "kc_t", "kc_t14",
       "rain_sum_3", "rain_sum_7", "rain_sum_14", "rain_sum_30", "et0_mean_7", "clim_rain_next14",
       "clim_et0_next14", "irrig", "doy_sin", "doy_cos"]


def climatology_tables(years_train):
    d = seasons.daily_table()
    d = d[d.date.dt.year.isin(years_train)].copy()
    d["doy"] = d.date.dt.dayofyear.clip(upper=365)
    return (d.groupby(["district", "doy"]).rain_mm.mean().unstack(0),
            d.groupby(["district", "doy"]).et0_mm.mean().unstack(0))


def forward_clim(clim, district_list, doy_start):
    """Next-14-day climatological series for each row -> [H, n] (vectorised lookup)."""
    table = clim.reindex(range(1, 366)).to_numpy()              # [365 doy, districts]
    col = {d: j for j, d in enumerate(clim.columns)}
    cols = np.array([col[d] for d in district_list])
    doys = (np.arange(1, H + 1)[:, None] + np.asarray(doy_start)[None, :] - 1) % 365  # 0-based doy index
    return table[doys, cols[None, :]]


def build_dataset(years):
    arr, idx = seasons.season_arrays(years)
    sow = seasons.sowing_index(arr["rain_mm"], idx.year.tolist())
    cls = pd.read_parquet(PROCESSED / "soil_classes.parquet").set_index("soil_class")
    rain, et0 = arr["rain_mm"], arr["et0_mm"]
    rows = []
    for crop in CROP_LIST:
        L = sum(CROPS[crop]["L"])
        for soil in SOILS:
            for irr in IRR:
                R = len(idx)
                sim = simulate(rain, et0, sow, [crop] * R, np.full(R, cls.loc[soil, "theta_fc"]),
                               np.full(R, cls.loc[soil, "theta_wp"]), np.full(R, cls.loc[soil, "zr_cap_m"]),
                               np.full(R, cls.loc[soil, "curve_number"]), irr)
                for k in range(R):
                    ts = np.arange(sow[k], min(sow[k] + L, seasons.SEASON_DAYS - H), STEP)
                    for t in ts:
                        r = rain[:, k]
                        rows.append((idx.district[k], idx.year[k], crop, soil, irr, t, sow[k],
                                     sim["raw_frac"][t, k], sim["Dr"][t, k], sim["TAW"][t, k], sim["stage"][t, k],
                                     sim["kc"][t, k], sim["kc"][t + H, k],
                                     r[max(t - 2, 0):t + 1].sum(), r[max(t - 6, 0):t + 1].sum(),
                                     r[max(t - 13, 0):t + 1].sum(), r[max(t - 29, 0):t + 1].sum(),
                                     et0[max(t - 6, 0):t + 1, k].mean(), sim["raw_frac"][t + H, k],
                                     r[t + 1:t + 1 + H].sum()))
    cols = ["district", "year", "crop", "soil", "irrigation", "t", "sow", "raw_frac_t", "dr_t", "taw", "stage", "kc_t",
            "kc_t14", "rain_sum_3", "rain_sum_7", "rain_sum_14", "rain_sum_30", "et0_mean_7", "target",
            "future_rain_14_NOT_A_FEATURE"]
    df = pd.DataFrame(rows, columns=cols)
    df["das"] = df.t - df.sow
    date = pd.to_datetime(df.year.astype(str) + "-06-01") + pd.to_timedelta(df.t, unit="D")
    df["doy"] = date.dt.dayofyear.clip(upper=365)
    df["doy_sin"], df["doy_cos"] = np.sin(2 * np.pi * df.doy / 365.25), np.cos(2 * np.pi * df.doy / 365.25)
    for c in ("theta_fc", "theta_wp", "curve_number"):
        df[c if c != "curve_number" else "cn"] = df.soil.map(cls[c])
    df["zr_cap"] = df.soil.map(cls.zr_cap_m).fillna(2.0)
    df["irrig"] = df.irrigation.map(IRRIGATION)
    return df


def physics_forecast(df, clim_rain, clim_et0):
    """FAO-56 simulator run t+1..t+14 with climatological forcing (physics baseline)."""
    cls = pd.read_parquet(PROCESSED / "soil_classes.parquet").set_index("soil_class")
    out = np.empty(len(df))
    for (crop, soil, irr), g in df.groupby(["crop", "soil", "irrigation"]):
        n = len(g)
        rf = forward_clim(clim_rain, g.district.tolist(), g.doy.values)
        ef = forward_clim(clim_et0, g.district.tolist(), g.doy.values)
        sim = simulate(rf, ef, -(g.das.values + 1), [crop] * n, np.full(n, cls.loc[soil, "theta_fc"]),
                       np.full(n, cls.loc[soil, "theta_wp"]), np.full(n, cls.loc[soil, "zr_cap_m"]),
                       np.full(n, cls.loc[soil, "curve_number"]), irr, d0=g.dr_t.values)
        out[df.index.get_indexer(g.index)] = sim["raw_frac"][-1]
    return out


def matrix(df, algo):
    X = df[NUM].copy()
    for c in CROP_LIST:
        X[f"crop_{c}"] = (df.crop == c).astype(float)
    for d in VIDARBHA_DISTRICTS:
        X[f"dist_{d}"] = (df.district == d).astype(float)
    return X


def make(algo, params):
    if algo == "mlp":
        return make_pipeline(StandardScaler(), MLPRegressor(max_iter=200, early_stopping=True, random_state=SEED,
                                                            batch_size=512, **params))
    return make_model(algo, "reg", params)


def metrics_block(y, p, prefix):
    m = reg_metrics(y, p)
    m["nrmse"] = m["rmse"] / (np.max(y) - np.min(y))
    return {f"{prefix}_{k}": v for k, v in m.items()}


def validate_simulator(years):
    """Anomaly correlation between simulated fallow/soybean root-zone water and MERRA-2 GWETROOT."""
    w = pd.read_parquet(PROCESSED / "weather_daily.parquet")
    arr, idx = seasons.season_arrays(years)
    sow = seasons.sowing_index(arr["rain_mm"], idx.year.tolist())
    soil = pd.read_parquet(PROCESSED / "soil_district.parquet").set_index("district")
    R = len(idx)
    sim = simulate(arr["rain_mm"], arr["et0_mm"], sow, ["soybean"] * R, soil.loc[idx.district, "theta_fc"].values,
                   soil.loc[idx.district, "theta_wp"].values, np.full(R, np.nan), np.full(R, 89.0), "none")
    res = []
    for d in VIDARBHA_DISTRICTS:
        k = np.where(idx.district == d)[0]
        s_sim, s_m2 = [], []
        for kk in k:
            y = idx.year[kk]
            dates = pd.date_range(f"{y}-06-01", periods=150)
            g = w[(w.district == d) & w.date.isin(dates)].set_index("date").gwetroot.reindex(dates)
            s_sim.append(sim["raw_frac"][:150, kk])
            s_m2.append(g.values)
        a, b = np.array(s_sim), np.array(s_m2)
        a_anom, b_anom = a - np.nanmean(a, 0), b - np.nanmean(b, 0)   # remove day-of-season climatology
        m = ~np.isnan(b_anom)
        res.append({"district": d, "corr_raw": float(np.corrcoef(a[m], b[m])[0, 1]),
                    "corr_anomaly": float(np.corrcoef(a_anom[m], b_anom[m])[0, 1])})
    return pd.DataFrame(res)


def main():
    set_seeds()
    OUT.mkdir(parents=True, exist_ok=True)
    rain_years = set(pd.read_parquet(PROCESSED / "rain_daily.parquet").date.dt.year.unique())
    years = [y for y in range(1981, 2026) if y in rain_years and (y + 1 in rain_years or y == max(rain_years))]
    with Timer() as t:
        df = build_dataset(years)
    last = df.year.max()
    print(f"dataset {len(df):,} rows (simulated targets), years {min(years)}-{last} ({t.s:.0f}s)", flush=True)
    trm, vam, tem = df.year.between(*TRAIN), df.year.between(*VAL), df.year > VAL[1]
    clim_rain, clim_et0 = climatology_tables(range(TRAIN[0], TRAIN[1] + 1))
    df["clim_rain_next14"] = forward_clim(clim_rain, df.district.tolist(), df.doy.values).sum(0)
    df["clim_et0_next14"] = forward_clim(clim_et0, df.district.tolist(), df.doy.values).sum(0)
    rng = np.random.default_rng(SEED)
    tr_idx = np.where(trm)[0]
    if len(tr_idx) > MAX_TRAIN_ROWS:
        tr_idx = np.sort(rng.choice(tr_idx, MAX_TRAIN_ROWS, replace=False))
    va_idx, te_idx = np.where(vam)[0], np.where(tem)[0]
    va_tune = np.sort(rng.choice(va_idx, min(60_000, len(va_idx)), replace=False))
    y = df.target.values
    comp, preds, tuning, best, models = [], {}, [], {}, {}

    def record(name, key, role, p, secs, params=None, note=""):
        row = {"algorithm": name, "algo_key": key, "role": role,
               "validation_method": f"blocked by year: train {TRAIN[0]}-{TRAIN[1]}, validate {VAL[0]}-{VAL[1]}, "
                                    f"test {VAL[1] + 1}-{last}",
               **metrics_block(y[va_idx], p[va_idx], "val"), **metrics_block(y[te_idx], p[te_idx], "test"),
               "training_time_s": round(secs, 1), "hyperparameters": params, "notes": note}
        comp.append(row)
        preds[key] = p
        print(f"{key:10s} val RMSE={row['val_rmse']:.4f} R2={row['val_r2']:.3f} | test RMSE={row['test_rmse']:.4f} "
              f"R2={row['test_r2']:.3f} MAE={row['test_mae']:.4f} ({secs:.0f}s)", flush=True)

    with Timer() as t:
        p = df.raw_frac_t.values
    record("Persistence", "persistence", "baseline", p, t.s)
    with Timer() as t:
        p = physics_forecast(df, clim_rain, clim_et0)
    record("FAO-56 simulator + climatological forcing", "fao56_clim", "physics baseline (not ML)", p, t.s)

    X = matrix(df, "x")
    for algo in ALGOS4:
        with Timer() as t:
            bestp = None
            for rnd, params in configs(algo):
                m = make(algo, params).fit(X.iloc[tr_idx], y[tr_idx])
                rmse = reg_metrics(y[va_tune], m.predict(X.iloc[va_tune]))["rmse"]
                tuning.append({"algorithm": algo, "round": rnd, **{k: str(v) for k, v in params.items()},
                               "val_rmse": rmse})
                print(f"   tune {algo} {params} val_rmse={rmse:.4f}", flush=True)
                if bestp is None or rmse < bestp[1]:
                    bestp = (params, rmse, m)
            best[algo], m = bestp[0], bestp[2]
            p = np.clip(m.predict(X), 0, 1)
            models[algo] = m
        record(ALGO_NAMES[algo], algo, "candidate", p, t.s, best[algo])

    comp = pd.DataFrame(comp)
    c = comp[comp.role == "candidate"]
    sel = c.loc[c.val_rmse.idxmin(), "algo_key"]
    comp["selected"] = comp.algo_key == sel
    comp.to_csv(OUT / "model_comparison.csv", index=False)
    pd.DataFrame(tuning).to_csv(OUT / "tuning_results.csv", index=False)
    ev = df.loc[te_idx, ["district", "year", "crop", "soil", "irrigation", "das", "target"]].copy()
    for k2, p in preds.items():
        ev[f"p_{k2}"] = p[te_idx]
    ev.to_parquet(OUT / "test_predictions.parquet", index=False)
    by = []
    for key in preds:
        for grp in ("district", "crop", "soil", "irrigation"):
            for gname, g in ev.groupby(grp):
                m = reg_metrics(g.target, g[f"p_{key}"])
                by.append({"model": key, "group_by": grp, "group": gname, "n": len(g), **m})
    pd.DataFrame(by).to_csv(OUT / "validation_results.csv", index=False)
    imps = []
    for algo in ("rf", "xgboost", "lightgbm"):
        v = models[algo].feature_importances_
        imps += [{"algorithm": algo, "feature": f, "importance_normalised": x / v.sum()} for f, x in zip(X.columns, v)]
    pd.DataFrame(imps).to_csv(OUT / "feature_importance.csv", index=False)
    for algo in ALGOS4:
        joblib.dump(models[algo], OUT / f"candidate_{algo}.joblib")
    joblib.dump({"model": models[sel], "algo": sel, "features": list(X.columns), "num_features": NUM,
                 "clim_rain": clim_rain, "clim_et0": clim_et0, "horizon_days": H}, OUT / "best_model.joblib")
    sv = validate_simulator([y_ for y_ in years if y_ >= 1981])
    sv.to_csv(OUT / "simulator_vs_merra2.csv", index=False)
    save_json({"target": "raw_frac(t+14) = 1 - Dr/TAW from FAO-56 simulation on observed weather (SIMULATED)",
               "features": NUM + ["crop one-hot", "district one-hot"], "seed": SEED, "train": TRAIN, "validate": VAL,
               "test": [VAL[1] + 1, int(last)], "issue_step_days": STEP, "max_train_rows": MAX_TRAIN_ROWS,
               "grids": {k: str(v) for k, v in GRIDS.items()},
               "best_params": {k: {kk: str(vv) for kk, vv in v.items()} for k, v in best.items()},
               "selected": sel, "selection_metric": "lowest validation RMSE",
               "simulator_vs_merra2_mean_anomaly_corr": float(sv.corr_anomaly.mean())}, OUT / "training_config.json")
    save_json(list(X.columns), OUT / "feature_list.json")
    print("selected:", sel)
    print(sv.round(3).to_string())


if __name__ == "__main__":
    main()
