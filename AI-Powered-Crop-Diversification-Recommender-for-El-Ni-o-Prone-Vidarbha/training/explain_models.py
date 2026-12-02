"""SHAP explainability for the four SELECTED models.

For tree models TreeExplainer is used (exact, fast). For an MLP a model-agnostic
PermutationExplainer on a small background sample is used. Outputs per model:
  reports/figures/shap_model_0X_bar.png, shap_model_0X_beeswarm.png
  models/model_0X/shap_importance.csv (mean |SHAP| per feature)
Usage: python training/explain_models.py [1 2 3 4]
"""
import sys
from pathlib import Path

import joblib
import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import shap  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, SEED  # noqa: E402

FIG = ROOT / "reports" / "figures"
FIG.mkdir(parents=True, exist_ok=True)


def shap_for(model, X, algo, n_bg=200):
    if algo in ("rf", "xgboost", "lightgbm", "catboost"):
        ex = shap.TreeExplainer(model)
        sv = ex.shap_values(X)
        if isinstance(sv, list):          # classifier returning per-class list
            sv = sv[1]
        if sv.ndim == 3:
            sv = sv[:, :, 1]
        return sv
    bg = shap.sample(X, n_bg, random_state=SEED)
    ex = shap.explainers.Permutation(model.predict, bg)
    return ex(X).values


def save(sv, X, tag, title):
    imp = pd.DataFrame({"feature": X.columns, "mean_abs_shap": np.abs(sv).mean(0)}).sort_values(
        "mean_abs_shap", ascending=False)
    plt.figure()
    shap.summary_plot(sv, X, plot_type="bar", max_display=15, show=False)
    plt.title(title)
    plt.tight_layout()
    plt.savefig(FIG / f"shap_{tag}_bar.png", dpi=130)
    plt.close("all")
    plt.figure()
    shap.summary_plot(sv, X, max_display=15, show=False)
    plt.title(title)
    plt.tight_layout()
    plt.savefig(FIG / f"shap_{tag}_beeswarm.png", dpi=130)
    plt.close("all")
    return imp


def model1():
    import train_model_01 as t1
    b = joblib.load(ROOT / "models/model_01/best_model.joblib")
    df = t1.load_panel()
    X = t1.matrix(df, b["algo"], b["features"])
    sv = shap_for(b["model"], X, b["algo"])
    imp = save(sv, X, "model_01", f"Model 1 ({b['algo']}): yield anomaly")
    imp.to_csv(ROOT / "models/model_01/shap_importance.csv", index=False)
    # crop-wise contribution: mean SHAP of top features by crop
    top = imp.feature.head(8).tolist()
    cw = pd.DataFrame(sv, columns=X.columns)[top].assign(crop=df.crop.values).groupby("crop").mean()
    cw.to_csv(ROOT / "models/model_01/shap_by_crop.csv")
    return imp


def model2():
    import train_model_02 as t2
    imps = []
    for issue in ("jun1", "jul1"):
        b = joblib.load(ROOT / f"models/model_02/{issue}/best_model.joblib")
        df = t2.build_dataset(issue)
        tr, _, _ = t2.add_fold_features(df, df.head(1), issue)
        X = tr[b["features"]]
        sv = shap_for(b["model"], X, b["algo"])
        imp = save(sv, X, f"model_02_{issue}", f"Model 2 {issue} ({b['algo']}): JJAS rainfall departure")
        imp.to_csv(ROOT / f"models/model_02/{issue}/shap_importance.csv", index=False)
        imps.append(imp.assign(issue=issue))
    return pd.concat(imps)


def model3():
    import train_model_03 as t3
    b = joblib.load(ROOT / "models/model_03/best_model.joblib")
    df = pd.read_parquet(ROOT / "data/processed/m3_dataset.parquet")
    df = df[df.year >= 2013].sample(4000, random_state=SEED)
    X = t3.matrix(df, b["algo"])
    sv = shap_for(b["model"], X, b["algo"])
    imp = save(sv, X, "model_03", f"Model 3 ({b['algo']}): P(dry spell >= 7 d in next 14 d)")
    imp.to_csv(ROOT / "models/model_03/shap_importance.csv", index=False)
    return imp


def model4():
    import train_model_04 as t4
    b = joblib.load(ROOT / "models/model_04/best_model.joblib")
    df = t4.build_dataset([2019, 2020, 2021])                        # test-period seasons
    df["clim_rain_next14"] = t4.forward_clim(b["clim_rain"], df.district.tolist(), df.doy.values).sum(0)
    df["clim_et0_next14"] = t4.forward_clim(b["clim_et0"], df.district.tolist(), df.doy.values).sum(0)
    df = df.sample(3000 if b["algo"] != "mlp" else 300, random_state=SEED)   # permutation SHAP is costly
    X = t4.matrix(df, b["algo"])[b["features"]]
    sv = shap_for(b["model"], X, b["algo"])
    imp = save(sv, X, "model_04", f"Model 4 ({b['algo']}): root-zone water in 14 days")
    imp.to_csv(ROOT / "models/model_04/shap_importance.csv", index=False)
    return imp


if __name__ == "__main__":
    which = sys.argv[1:] or ["1", "2", "3", "4"]
    for w in which:
        imp = {"1": model1, "2": model2, "3": model3, "4": model4}[w]()
        print(f"model {w} top features:\n", imp.head(10).round(4).to_string(index=False))
