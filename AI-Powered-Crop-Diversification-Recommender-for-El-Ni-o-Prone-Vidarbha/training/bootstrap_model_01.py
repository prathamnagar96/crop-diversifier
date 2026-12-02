"""Paired block bootstrap (years as blocks) of Model 1 test-set squared errors.
Districts within a year share the same monsoon, so years - not rows - are resampled.
Output: models/model_01/bootstrap_comparison.csv"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PAIRS = [("xgboost", "ridge"), ("trend_only", "xgboost"), ("trend_only", "ridge"), ("rf", "xgboost"),
         ("lightgbm", "xgboost"), ("catboost", "xgboost")]


def main(B=5000, seed=42):
    p = pd.read_csv(ROOT / "models/model_01/test_predictions.csv")
    w = p.pivot_table(index=["district", "year", "crop"], columns="algorithm", values="pred")
    w = w.join(p.drop_duplicates(["district", "year", "crop"]).set_index(["district", "year", "crop"]).y_anom)
    se = {a: (w[a] - w.y_anom) ** 2 for a in w.columns if a != "y_anom"}
    years = w.index.get_level_values("year").unique().values
    rng = np.random.default_rng(seed)
    rows = []
    for a, b in PAIRS:
        d = (se[a] - se[b]).groupby(level="year").agg(["sum", "count"])
        boots = np.array([d.loc[s]["sum"].sum() / d.loc[s]["count"].sum()
                          for s in (rng.choice(years, len(years)) for _ in range(B))])
        rows.append({"model_a": a, "model_b": b, "rmse_a_minus_b": np.sqrt(se[a].mean()) - np.sqrt(se[b].mean()),
                     "mse_diff_ci95_low": np.quantile(boots, 0.025), "mse_diff_ci95_high": np.quantile(boots, 0.975),
                     "p_a_worse": (boots > 0).mean(), "n_test_years": len(years), "bootstrap_reps": B})
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "models/model_01/bootstrap_comparison.csv", index=False)
    print(out.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
