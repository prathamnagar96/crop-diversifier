"""MODEL 1 - Crop yield-response model (district x year x crop, Vidarbha, 1995-2019).

Target: y_anom = log(yield) - causal trend (fitted on prior years only).
Inputs: FAO-56 simulated stage-wise water stress, stage weather, sowing date, soil,
        district rainfall normal (1981-1994, before the panel starts), previous-year
        anomaly, prior trend level, crop.
Candidates: Random Forest, XGBoost, LightGBM, CatBoost (+ baselines: trend-only, ridge).

Validation (time-aware, no shuffling):
  1. Hyperparameter tuning ONLY on 1995-2007: train 1995-2003, validate 2004-2007.
  2. Frozen configs evaluated by expanding-window test: for each Y in 2008..2019,
     train on 1995..Y-1, predict Y. Metrics pooled over all test predictions.
Selection metric: RMSE of y_anom on the expanding-window test predictions.
"""
import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALGO_NAMES, ALGOS, ROOT, SEED, Timer, make_model, mape, reg_metrics, save_json, set_seeds  # noqa: E402
from config import PROCESSED  # noqa: E402
from crop_params import CROP_LIST  # noqa: E402

OUT = ROOT / "models" / "model_01"
NUM_FEATURES = ["sow_doy", "stress_veg", "stress_mid", "stress_late", "eta_etc", "days_ks_lt05", "runoff_season",
                "deep_perc_season", "rain_veg", "rain_mid", "rain_late", "maxdry_veg", "maxdry_mid", "maxdry_late",
                "rain_season", "rainy_days_season", "heavy_days_season", "tmax_mid", "hot_days_mid", "vpd_mid",
                "rs_mid", "rain_jjas", "rain_jjas_dep", "rain_normal_jjas", "soil_clay", "soil_awc",
                "trend_prior", "y_anom_lag1"]
ENSO_FEATURES = ["oni_jja", "oni_jas", "dmi_jjas"]
TUNE_TRAIN, TUNE_VAL = (1995, 2003), (2004, 2007)
TEST_YEARS = list(range(2008, 2020))
GRIDS = {
    "rf": {"n_estimators": [500], "max_depth": [None, 8], "min_samples_leaf": [5, 20], "max_features": [0.33, 0.6]},
    "xgboost": {"n_estimators": [300, 600], "learning_rate": [0.03], "max_depth": [3, 5], "subsample": [0.8],
                "colsample_bytree": [0.8], "min_child_weight": [5]},
    "lightgbm": {"n_estimators": [300, 600], "learning_rate": [0.03], "num_leaves": [7, 15], "min_child_samples": [20],
                 "subsample": [0.8], "subsample_freq": [1], "colsample_bytree": [0.8]},
    "catboost": {"iterations": [500, 1000], "learning_rate": [0.03], "depth": [4, 6]},
}


def load_panel() -> pd.DataFrame:
    p = pd.read_parquet(PROCESSED / "crop_panel.parquet")
    full = p.sort_values("year")
    lag = full[["district", "crop", "year", "y_anom"]].copy()
    lag["year"] += 1
    p = p.merge(lag.rename(columns={"y_anom": "y_anom_lag1"}), on=["district", "crop", "year"], how="left")
    s = pd.read_parquet(PROCESSED / "season_features.parquet")
    df = p.merge(s, on=["district", "year", "crop"], how="inner")
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet")
    r = r[(r.date.dt.month.between(6, 9)) & (r.date.dt.year.between(1981, 1994))]
    normal = r.groupby([r.district, r.date.dt.year]).rain_mm.sum().groupby(level=0).mean()
    df["rain_normal_jjas"] = df.district.map(normal)
    df["rain_jjas_dep"] = df.rain_jjas / df.rain_normal_jjas - 1
    soil = pd.read_parquet(PROCESSED / "soil_district.parquet").set_index("district")
    df["soil_clay"] = df.district.map(soil.clay)
    df["soil_awc"] = df.district.map(soil.theta_fc - soil.theta_wp)
    oni = pd.read_parquet(PROCESSED / "oni_seasonal.parquet")
    for seas in ("JJA", "JAS"):
        df[f"oni_{seas.lower()}"] = df.year.map(oni[oni.SEAS == seas].set_index("year").oni)
    dmi = pd.read_parquet(PROCESSED / "dmi_monthly.parquet")
    df["dmi_jjas"] = df.year.map(dmi[dmi.month.between(6, 9)].groupby("year").dmi.mean())
    return df.sort_values(["year", "district", "crop"]).reset_index(drop=True)


def matrix(df, algo, features):
    X = df[features].copy()
    if algo == "catboost":
        X["crop"] = df.crop.astype(str)
    else:
        for c in CROP_LIST:
            X[f"crop_{c}"] = (df.crop == c).astype(float)
    return X


def fit_predict(algo, params, tr, te, features):
    m = make_model(algo, "reg", params)
    Xtr, Xte = matrix(tr, algo, features), matrix(te, algo, features)
    if algo == "catboost":
        m.fit(Xtr, tr.y_anom, cat_features=["crop"])
    else:
        m.fit(Xtr, tr.y_anom)
    return m, m.predict(Xte)


def tune(df, algo, features):
    tr = df[df.year.between(*TUNE_TRAIN)]
    va = df[df.year.between(*TUNE_VAL)]
    grid = GRIDS[algo]
    best, results = None, []
    for combo in itertools.product(*grid.values()):
        params = dict(zip(grid.keys(), combo))
        _, p = fit_predict(algo, params, tr, va, features)
        rmse = reg_metrics(va.y_anom, p)["rmse"]
        results.append({"algorithm": algo, **params, "val_rmse": rmse})
        if best is None or rmse < best[1]:
            best = (params, rmse)
    return best[0], results


def expanding_window(df, algo, params, features):
    preds, folds = [], []
    for y in TEST_YEARS:
        tr, te = df[df.year < y], df[df.year == y]
        if algo == "trend_only":
            p = np.zeros(len(te))
        elif algo == "ridge":
            Xtr = matrix(tr, "rf", features).fillna(0)
            m = make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 20))).fit(Xtr, tr.y_anom)
            p = m.predict(matrix(te, "rf", features).fillna(0))
        else:
            _, p = fit_predict(algo, params, tr, te, features)
        preds.append(te.assign(pred=p, algorithm=algo))
        folds.append({"algorithm": algo, "test_year": y, "n_train": len(tr), "n_test": len(te),
                      **reg_metrics(te.y_anom, p)})
    return pd.concat(preds), folds


def summarize(pred) -> dict:
    y_true = np.exp(pred.trend_prior + pred.y_anom)
    y_pred = np.exp(pred.trend_prior + pred.pred)
    a = reg_metrics(pred.y_anom, pred.pred)
    yl = reg_metrics(y_true, y_pred)
    rho = []
    for _, g in pred.groupby(["district", "year"]):
        if len(g) >= 3 and g.y_anom.nunique() > 1:
            rho.append(spearmanr(g.pred, g.y_anom).statistic)
    return {"anom_rmse": a["rmse"], "anom_mae": a["mae"], "anom_r2": a["r2"],
            "yield_mae_kg_ha": yl["mae"], "yield_rmse_kg_ha": yl["rmse"], "yield_r2": yl["r2"],
            "yield_mape_pct": mape(y_true, y_pred), "crop_rank_spearman_mean": float(np.nanmean(rho)),
            "n_test": int(len(pred))}


def main():
    set_seeds()
    OUT.mkdir(parents=True, exist_ok=True)
    df = load_panel()
    print(f"panel: {len(df)} rows, {df.year.min()}-{df.year.max()}, {df.district.nunique()} districts, "
          f"{df.crop.nunique()} crops")
    comp, folds_all, preds_all, tuning_all, best_params = [], [], [], [], {}
    for algo in ["trend_only", "ridge"] + ALGOS:
        with Timer() as t:
            if algo in ALGOS:
                best_params[algo], tres = tune(df, algo, NUM_FEATURES)
                tuning_all += tres
            pred, folds = expanding_window(df, algo, best_params.get(algo), NUM_FEATURES)
        s = summarize(pred)
        comp.append({"algorithm": ALGO_NAMES.get(algo, algo), "algo_key": algo, "role":
                     "candidate" if algo in ALGOS else "baseline",
                     "validation_method": "expanding-window test 2008-2019 (train on all prior years); "
                                          "tuning on 1995-2003/2004-2007 only",
                     **s, "training_time_s": round(t.s, 1), "hyperparameters": best_params.get(algo)})
        folds_all += folds
        preds_all.append(pred)
        print(f"{algo:10s} anomRMSE={s['anom_rmse']:.4f} R2={s['anom_r2']:.3f} yieldMAPE={s['yield_mape_pct']:.1f} "
              f"rank_rho={s['crop_rank_spearman_mean']:.3f} ({t.s:.0f}s)")
    comp = pd.DataFrame(comp)
    cands = comp[comp.role == "candidate"]
    sel = cands.loc[cands.anom_rmse.idxmin(), "algo_key"]
    comp["selected"] = comp.algo_key == sel
    comp["notes"] = np.where(comp.role == "baseline", "reference baseline, not eligible for selection", "")
    comp.to_csv(OUT / "model_comparison.csv", index=False)
    pd.DataFrame(folds_all).to_csv(OUT / "validation_results.csv", index=False)
    pd.DataFrame(tuning_all).to_csv(OUT / "tuning_results.csv", index=False)
    pd.concat(preds_all)[["district", "year", "crop", "algorithm", "y_anom", "pred", "trend_prior"]].to_csv(
        OUT / "test_predictions.csv", index=False)

    # Ablation: add concurrent ENSO/IOD indices to the selected algorithm
    abl_pred, _ = expanding_window(df, sel, best_params[sel], NUM_FEATURES + ENSO_FEATURES)
    ablation = {"selected": sel, "without_enso": summarize(pd.concat(preds_all)[lambda d: d.algorithm == sel]),
                "with_enso_indices": summarize(abl_pred)}
    save_json(ablation, OUT / "ablation_enso.json")

    # Final model: refit selected algorithm on all 1995-2019 data; importances of all four
    imps = []
    finals = {}
    for algo in ALGOS:
        m, _ = fit_predict(algo, best_params[algo], df, df.head(1), NUM_FEATURES)
        finals[algo] = m
        names = list(matrix(df.head(1), algo, NUM_FEATURES).columns)
        vals = m.get_feature_importance() if algo == "catboost" else m.feature_importances_
        vals = np.asarray(vals, float) / np.sum(vals)
        imps += [{"algorithm": algo, "feature": f, "importance_normalised": v} for f, v in zip(names, vals)]
    pd.DataFrame(imps).sort_values(["algorithm", "importance_normalised"], ascending=[True, False]).to_csv(
        OUT / "feature_importance.csv", index=False)
    sel_pred = pd.concat(preds_all)[lambda d: d.algorithm == sel]
    resid = (sel_pred.y_anom - sel_pred.pred).groupby(sel_pred.crop).std().to_dict()
    joblib.dump({"model": finals[sel], "algo": sel, "features": NUM_FEATURES, "crop_list": CROP_LIST,
                 "residual_sd_by_crop": resid}, OUT / "best_model.joblib")
    for algo in ALGOS:
        joblib.dump(finals[algo], OUT / f"candidate_{algo}.joblib")
    save_json({"target": "y_anom = log(yield) - causal prior-10-year linear trend", "features": NUM_FEATURES,
               "categorical": "crop (one-hot; native categorical for CatBoost)", "seed": SEED,
               "tuning_split": {"train": TUNE_TRAIN, "validate": TUNE_VAL}, "test_years": TEST_YEARS,
               "grids": GRIDS, "best_params": best_params, "selected": sel,
               "selection_metric": "lowest pooled RMSE of y_anom on expanding-window test predictions",
               "data": ["crop_panel.parquet", "season_features.parquet", "rain_daily.parquet", "soil_district.parquet"]},
              OUT / "training_config.json")
    save_json(NUM_FEATURES, OUT / "feature_list.json")
    print("selected:", sel)
    print("ablation:", {k: round(v["anom_rmse"], 4) for k, v in ablation.items() if isinstance(v, dict)})


if __name__ == "__main__":
    main()
