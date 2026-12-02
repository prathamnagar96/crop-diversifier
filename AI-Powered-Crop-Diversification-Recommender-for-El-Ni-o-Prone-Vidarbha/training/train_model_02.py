"""MODEL 2 - Seasonal climate risk: district JJAS rainfall departure (11 districts).

Target (continuous): dep = 100 * (JJAS_rain / normal - 1), normal = mean JJAS of the
district over the TRAINING years of each fold (never includes the test year).
Derived risk: P(deficient) = P(dep <= -20%), IMD "deficient" category, from a Gaussian
predictive distribution N(pred, sigma), sigma = RMSE of that algorithm's own earlier
rolling-origin forecasts (causal; climatological SD before any forecasts exist).

Three explicitly separated information sources:
 (A) ENSO/IOD STATE at issue date: Nino-3.4 monthly anomalies, ONI FMA, DMI - only values
     whose publication date <= issue date (data/processed/*available_from*).
 (B) ENSO FORECAST UNCERTAINTY: Tier A = ridge persistence model predicting JAS ONI from (A),
     fitted on prior years only; its error is reported. A "perfect-ENSO" DIAGNOSTIC that uses
     the OBSERVED JAS ONI is reported as an upper bound only - it is NOT a forecast.
 (C) REGIONAL RESPONSE: the four candidate algorithms learn dep from (A)+(B)+local predictors.

Validation: rolling origin. For each test year Y in TEST_YEARS: train on all years < Y.
Hyperparameters chosen once by rolling origin over TUNE_YEARS (before the test period).
Issue dates: 'jun1' (pre-sowing, primary) and 'jul1' (at sowing: adds June rain, May indices).
"""
import argparse
import itertools
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from scipy.stats import norm
from sklearn.linear_model import RidgeCV
from sklearn.metrics import roc_auc_score

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ALGO_NAMES, ALGOS, ROOT, SEED, Timer, make_model, reg_metrics, save_json, set_seeds  # noqa: E402
from config import PROCESSED  # noqa: E402

OUT = ROOT / "models" / "model_02"
DEFICIENT = -20.0
GRIDS = {
    "rf": {"n_estimators": [500], "min_samples_leaf": [10, 30], "max_features": [0.5, 1.0]},
    "xgboost": {"n_estimators": [200, 400], "learning_rate": [0.03], "max_depth": [2, 3], "subsample": [0.8],
                "min_child_weight": [10]},
    "lightgbm": {"n_estimators": [200, 400], "learning_rate": [0.03], "num_leaves": [4, 8], "min_child_samples": [30],
                 "subsample": [0.8], "subsample_freq": [1]},
    "catboost": {"iterations": [300, 600], "learning_rate": [0.03], "depth": [2, 4]},
}


def monthly(name):
    return pd.read_parquet(PROCESSED / f"{name}.parquet")


def available(table, value_col, year, month, issue):
    """Value of (year, month) only if published on/before the issue date, else NaN."""
    r = table[(table.year == year) & (table.month == month)]
    if r.empty or r.available_from.iloc[0] > issue:
        return np.nan
    return float(r[value_col].iloc[0])


def build_dataset(issue_key: str, r: pd.DataFrame | None = None, include_year: int | None = None) -> pd.DataFrame:
    """Training: complete IMD years only. Inference: pass an extended rain table and the
    (incomplete) season year to include; its JJAS target is then partial and must not be used."""
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet") if r is None else r.copy()
    r["year"], r["month"] = r.date.dt.year, r.date.dt.month
    years = sorted(y for y in r.year.unique() if r[r.year == y].month.nunique() == 12)
    if include_year is not None and include_year not in years:
        years.append(include_year)
    jjas = r[r.month.between(6, 9)].groupby(["district", "year"]).rain_mm.sum().rename("jjas")
    pre = r[r.month.between(3, 5)].groupby(["district", "year"]).rain_mm.sum().rename("rain_mam")
    jun = r[r.month == 6].groupby(["district", "year"]).rain_mm.sum().rename("rain_jun")
    n34, dmi, oni = monthly("nino34_monthly"), monthly("dmi_monthly"), monthly("oni_seasonal")
    rows = []
    for y in years:
        issue = pd.Timestamp(y, 6, 1) if issue_key == "jun1" else pd.Timestamp(y, 7, 1)
        f = {"year": y}
        for m in range(1, 7):
            f[f"nino34_m{m}"] = available(n34, "nino34_anom", y, m, issue)
        for m in range(1, 6):
            f[f"dmi_m{m}"] = available(dmi, "dmi", y, m, issue)
        f["oni_fma"] = available(oni, "oni", y, 4, issue)
        f["oni_mam"] = available(oni, "oni", y, 5, issue)
        o = oni[(oni.year == y) & (oni.SEAS == "JAS")]
        f["oni_jas_observed"] = float(o.oni.iloc[0]) if len(o) else np.nan   # TARGET of Tier A / diagnostic only
        rows.append(f)
    idx = pd.DataFrame(rows)
    last_n34 = [c for c in idx.columns if c.startswith("nino34_m")]
    idx["nino34_latest"] = idx[last_n34].ffill(axis=1).iloc[:, -1]
    idx["nino34_tend3"] = idx["nino34_latest"] - idx[last_n34].shift(3, axis=1).bfill(axis=1).iloc[:, 0]
    dcols = [c for c in idx.columns if c.startswith("dmi_m")]
    idx["dmi_latest"] = idx[dcols].ffill(axis=1).iloc[:, -1]
    # built from the pre-monsoon rows so an issue before June still has its (district, year) row;
    # for complete training years this is identical to an inner join on JJAS
    df = pre.reset_index().merge(jjas.reset_index(), on=["district", "year"], how="left").merge(
        jun.reset_index(), on=["district", "year"], how="left").merge(idx, on="year")
    df = df[df.year.isin(years)]
    cent = {"Nagpur": (21.18, 79.09), "Wardha": (20.8, 78.59), "Bhandara": (21.11, 79.77), "Gondia": (21.17, 80.22),
            "Chandrapur": (20.12, 79.44), "Gadchiroli": (19.79, 80.24), "Amravati": (21.19, 77.57),
            "Akola": (20.75, 77.05), "Washim": (20.24, 77.22), "Buldhana": (20.51, 76.41), "Yavatmal": (20.08, 78.16)}
    df["lat"], df["lon"] = df.district.map(lambda d: cent[d][0]), df.district.map(lambda d: cent[d][1])
    return df.sort_values(["year", "district"]).reset_index(drop=True)


BASE_FEATURES = ["nino34_latest", "nino34_tend3", "oni_fma", "dmi_latest", "tierA_oni_jas", "rain_mam_dep",
                 "prev_jjas_dep", "lat", "lon", "normal"]


def add_fold_features(tr: pd.DataFrame, te: pd.DataFrame, issue_key: str):
    """Everything fitted on training years only: normals, anomalies, Tier A."""
    normal = tr.groupby("district").jjas.mean()
    mam_n = tr.groupby("district").rain_mam.mean()
    jun_n = tr.groupby("district").rain_jun.mean()
    out = []
    for d in (tr, te):
        d = d.copy()
        d["normal"] = d.district.map(normal)
        d["dep"] = 100 * (d.jjas / d.normal - 1)
        d["rain_mam_dep"] = 100 * (d.rain_mam / d.district.map(mam_n) - 1)
        d["rain_jun_dep"] = 100 * (d.rain_jun / d.district.map(jun_n) - 1)
        out.append(d)
    tr, te = out
    # previous-year departure (information from year Y-1 only)
    allx = pd.concat([tr, te])[["district", "year", "dep"]].drop_duplicates(["district", "year"]).copy()
    allx["year"] += 1
    for d in (tr, te):
        d["prev_jjas_dep"] = d.merge(allx.rename(columns={"dep": "p"}), on=["district", "year"], how="left").p.values
    # Tier A: JAS ONI from the ENSO state available at issue (year-level, prior years only)
    ya = tr.drop_duplicates("year")
    a_feats = ["nino34_latest", "nino34_tend3", "dmi_latest"]
    ok = ya[a_feats + ["oni_jas_observed"]].dropna()
    tierA = RidgeCV(alphas=np.logspace(-2, 3, 20)).fit(ok[a_feats], ok.oni_jas_observed)
    for d in (tr, te):
        d["tierA_oni_jas"] = tierA.predict(d[a_feats].fillna(0))
    return tr, te, tierA


def inference_features(df: pd.DataFrame, year: int, bundle: dict) -> pd.DataFrame:
    """Features for season `year` using ONLY the stored training normals and Tier-A model."""
    d = df[df.year == year].copy()
    prev = df[df.year == year - 1].set_index("district").jjas
    d["normal"] = d.district.map(bundle["normals"])
    d["rain_mam_dep"] = 100 * (d.rain_mam / d.district.map(bundle["mam_normals"]) - 1)
    d["rain_jun_dep"] = 100 * (d.rain_jun / d.district.map(bundle["jun_normals"]) - 1)
    d["prev_jjas_dep"] = 100 * (d.district.map(prev) / d.normal - 1)
    d["tierA_oni_jas"] = bundle["tierA"].predict(d[bundle["tierA_features"]].fillna(0))
    return d


def features_for(issue_key):
    return BASE_FEATURES + (["rain_jun_dep"] if issue_key == "jul1" else [])


def fit_predict(algo, params, tr, te, feats):
    if algo == "ridge":
        m = RidgeCV(alphas=np.logspace(-1, 4, 30)).fit(tr[feats].fillna(0), tr.dep)
        return m, m.predict(te[feats].fillna(0))
    m = make_model(algo, "reg", params)
    m.fit(tr[feats], tr.dep)
    return m, m.predict(te[feats])


def rolling(df, algo, params, years, issue_key, min_train=20):
    feats = features_for(issue_key)
    preds, past_err = [], []
    for y in years:
        tr0, te0 = df[df.year < y], df[df.year == y]
        if tr0.year.nunique() < min_train or te0.empty:
            continue
        tr, te, tierA = add_fold_features(tr0, te0, issue_key)
        clim_sd = tr.dep.std()
        if algo == "climatology":
            p = np.zeros(len(te))
            prob = np.full(len(te), (tr.dep <= DEFICIENT).mean())
        elif algo == "enso_rule":            # naive "El Nino => drought" using the Tier-A forecast
            elnino = te.tierA_oni_jas >= 0.5
            p = np.where(elnino, DEFICIENT, 0.0)
            prob = elnino.astype(float).values
        elif algo == "perfect_enso_diagnostic":   # NOT A FORECAST: uses observed JAS ONI
            m = RidgeCV(alphas=np.logspace(-1, 4, 30)).fit(tr[["oni_jas_observed", "normal"]], tr.dep)
            p = m.predict(te[["oni_jas_observed", "normal"]])
            sd = np.sqrt(np.mean(past_err)) if past_err else clim_sd
            prob = norm.cdf((DEFICIENT - p) / sd)
        else:
            _, p = fit_predict(algo, params, tr, te, feats)
            sd = np.sqrt(np.mean(past_err)) if len(past_err) >= 55 else clim_sd   # >= 5 prior forecast years
            prob = norm.cdf((DEFICIENT - p) / sd)
        past_err += list((p - te.dep.values) ** 2)
        te = te.assign(pred=p, p_deficient=prob, algorithm=algo,
                       tierA_err=te.tierA_oni_jas - te.oni_jas_observed)
        preds.append(te)
    return pd.concat(preds)


def summarize(pred) -> dict:
    s = reg_metrics(pred.dep, pred.pred)
    y = (pred.dep <= DEFICIENT).astype(int)
    brier = float(np.mean((pred.p_deficient - y) ** 2))
    return {"dep_rmse": s["rmse"], "dep_mae": s["mae"], "dep_r2": s["r2"],
            "dep_corr": float(np.corrcoef(pred.dep, pred.pred)[0, 1]) if pred.pred.std() > 0 else 0.0,
            "brier_deficient": brier,
            "roc_auc_deficient": float(roc_auc_score(y, pred.p_deficient)) if y.nunique() == 2 and
            pred.p_deficient.nunique() > 1 else float("nan"),
            "deficient_rate": float(y.mean()), "n": int(len(pred)), "n_years": int(pred.year.nunique())}


def tune(df, algo, issue_key, tune_years):
    grid, best, res = GRIDS[algo], None, []
    for combo in itertools.product(*grid.values()):
        params = dict(zip(grid.keys(), combo))
        pr = rolling(df, algo, params, tune_years, issue_key)
        rmse = reg_metrics(pr.dep, pr.pred)["rmse"]
        res.append({"algorithm": algo, **params, "tune_rmse": rmse})
        if best is None or rmse < best[1]:
            best = (params, rmse)
    return best[0], res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--issue", default="jun1", choices=["jun1", "jul1"])
    a = ap.parse_args()
    set_seeds()
    out = OUT / a.issue
    out.mkdir(parents=True, exist_ok=True)
    df = build_dataset(a.issue)
    years = sorted(df.year.unique())
    first = years[0]
    tune_years = [y for y in years if first + 20 <= y <= 1980]
    test_years = [y for y in years if y >= 1981]
    print(f"[{a.issue}] {len(df)} district-years, {len(years)} seasons {years[0]}-{years[-1]}; "
          f"tune {tune_years[0]}-{tune_years[-1]}, test {test_years[0]}-{test_years[-1]}")
    comp, preds, tuning, best = [], [], [], {}
    clim = rolling(df, "climatology", None, test_years, a.issue)
    for algo in ["climatology", "enso_rule", "ridge", "perfect_enso_diagnostic"] + ALGOS:
        with Timer() as t:
            if algo in ALGOS:
                best[algo], tr = tune(df, algo, a.issue, tune_years)
                tuning += tr
            pr = rolling(df, algo, best.get(algo), test_years, a.issue)
        s = summarize(pr)
        s["brier_climatology"] = float(np.mean((clim.p_deficient.values - (clim.dep <= DEFICIENT).astype(int).values) ** 2))
        s["bss_vs_climatology"] = 1 - s["brier_deficient"] / s["brier_climatology"]
        s["skill_rmse_vs_climatology"] = 1 - s["dep_rmse"] / reg_metrics(clim.dep, clim.pred)["rmse"]
        role = "candidate" if algo in ALGOS else ("diagnostic (uses observed JAS ONI; not a forecast)"
                                                  if algo == "perfect_enso_diagnostic" else "baseline")
        comp.append({"algorithm": ALGO_NAMES.get(algo, algo), "algo_key": algo, "role": role,
                     "validation_method": f"rolling origin, test {test_years[0]}-{test_years[-1]} (train on all prior "
                                          f"years); tuning by rolling origin {tune_years[0]}-{tune_years[-1]}",
                     **s, "training_time_s": round(t.s, 1), "hyperparameters": best.get(algo)})
        preds.append(pr)
        print(f"{algo:24s} RMSE={s['dep_rmse']:.2f} skill={s['skill_rmse_vs_climatology']:+.3f} "
              f"BSS={s['bss_vs_climatology']:+.3f} AUC={s['roc_auc_deficient']:.3f} ({t.s:.0f}s)")
    comp = pd.DataFrame(comp)
    c = comp[comp.role == "candidate"]
    sel = c.loc[c.dep_rmse.idxmin(), "algo_key"]
    comp["selected"] = comp.algo_key == sel
    comp.to_csv(out / "model_comparison.csv", index=False)
    allp = pd.concat(preds)
    allp[["district", "year", "algorithm", "jjas", "normal", "dep", "pred", "p_deficient", "tierA_oni_jas",
          "oni_jas_observed", "tierA_err"]].to_csv(out / "validation_results.csv", index=False)
    pd.DataFrame(tuning).to_csv(out / "tuning_results.csv", index=False)
    ta = allp[allp.algorithm == sel].drop_duplicates("year")
    tierA_stats = {"tierA_rmse_oni": float(np.sqrt(np.mean(ta.tierA_err ** 2))),
                   "tierA_corr": float(np.corrcoef(ta.tierA_oni_jas, ta.oni_jas_observed)[0, 1]),
                   "n_years": int(len(ta))}
    # Final: refit selected + all candidates on all years (for inference and explainability)
    tr, _, tierA = add_fold_features(df, df.head(1), a.issue)
    feats = features_for(a.issue)
    finals = {}
    imps = []
    for algo in ALGOS:
        m, _ = fit_predict(algo, best[algo], tr, tr.head(1), feats)
        finals[algo] = m
        v = m.get_feature_importance() if algo == "catboost" else m.feature_importances_
        v = np.asarray(v, float) / np.sum(v)
        imps += [{"algorithm": algo, "feature": f, "importance_normalised": x} for f, x in zip(feats, v)]
        joblib.dump(m, out / f"candidate_{algo}.joblib")
    pd.DataFrame(imps).to_csv(out / "feature_importance.csv", index=False)
    sel_rmse = float(comp.loc[comp.algo_key == sel, "dep_rmse"].iloc[0])
    joblib.dump({"model": finals[sel], "algo": sel, "features": feats, "tierA": tierA,
                 "tierA_features": ["nino34_latest", "nino34_tend3", "dmi_latest"],
                 "normals": tr.groupby("district").jjas.mean().to_dict(),
                 "mam_normals": df.groupby("district").rain_mam.mean().to_dict(),
                 "jun_normals": df.groupby("district").rain_jun.mean().to_dict(),
                 "predictive_sd": sel_rmse, "deficient_threshold": DEFICIENT,
                 "climatological_p_deficient": tr.groupby("district").dep.apply(lambda s: (s <= DEFICIENT).mean()).to_dict(),
                 "issue": a.issue}, out / "best_model.joblib")
    save_json({"issue": a.issue, "features": feats, "seed": SEED, "tune_years": [tune_years[0], tune_years[-1]],
               "test_years": [test_years[0], test_years[-1]], "grids": GRIDS, "best_params": best, "selected": sel,
               "selection_metric": "lowest RMSE of JJAS % departure over rolling-origin test years",
               "tierA": tierA_stats, "deficient_threshold_pct": DEFICIENT,
               "availability_rules": "see preprocessing/build_indices.py"}, out / "training_config.json")
    save_json(feats, out / "feature_list.json")
    print("selected:", sel, "| Tier A:", tierA_stats)


if __name__ == "__main__":
    main()
