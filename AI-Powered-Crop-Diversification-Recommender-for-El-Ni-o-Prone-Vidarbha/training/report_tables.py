"""Render model_comparison.csv files as markdown tables (so report numbers are copied by code,
not by hand). Usage: python training/report_tables.py > reports/_tables.md"""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def md(df, cols, fmt=3):
    d = df[cols].copy()
    for c in cols:
        if pd.api.types.is_float_dtype(d[c]):
            d[c] = d[c].map(lambda v: f"{v:.{fmt}f}" if pd.notna(v) else "")
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "\n".join("| " + " | ".join(str(v) for v in r) + " |" for r in d.values)


def main():
    out = []
    m1 = pd.read_csv(ROOT / "models/model_01/model_comparison.csv")
    out += ["## Model 1", md(m1, ["algorithm", "role", "anom_rmse", "anom_mae", "anom_r2", "yield_mae_kg_ha",
                                  "yield_rmse_kg_ha", "yield_r2", "yield_mape_pct", "crop_rank_spearman_mean",
                                  "training_time_s", "selected"])]
    for issue in ("jun1", "jul1"):
        p = ROOT / f"models/model_02/{issue}/model_comparison.csv"
        if p.exists():
            m2 = pd.read_csv(p)
            out += [f"## Model 2 ({issue})", md(m2, ["algorithm", "role", "dep_rmse", "dep_mae", "dep_r2", "dep_corr",
                                                      "skill_rmse_vs_climatology", "brier_deficient", "bss_vs_climatology",
                                                      "roc_auc_deficient", "training_time_s", "selected"])]
    for sub, name in (("", "Y7 (>=7 days)"), ("severe_Y10/", "Y10 (>=10 days)")):
        p = ROOT / f"models/model_03/{sub}model_comparison.csv"
        if p.exists():
            m3 = pd.read_csv(p)
            out += [f"## Model 3 {name} - validation", md(m3, ["algorithm", "role", "val_roc_auc", "val_pr_auc", "val_brier",
                                                              "val_bss", "val_precision", "val_recall", "val_f1",
                                                              "val_threshold", "selected"]),
                    f"## Model 3 {name} - test", md(m3, ["algorithm", "test_roc_auc", "test_pr_auc", "test_brier", "test_bss",
                                                        "test_precision", "test_recall", "test_f1", "test_base_rate",
                                                        "training_time_s"])]
    p = ROOT / "models/model_04/model_comparison.csv"
    if p.exists():
        m4 = pd.read_csv(p)
        out += ["## Model 4", md(m4, ["algorithm", "role", "val_mae", "val_rmse", "val_r2", "val_nrmse", "test_mae",
                                      "test_rmse", "test_r2", "test_nrmse", "training_time_s", "selected"], 4)]
    print("\n\n".join(out))


if __name__ == "__main__":
    main()
