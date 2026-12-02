"""One figure per model comparing the four candidates with the baselines (from model_comparison.csv).
Output: reports/figures/comparison_model_0X.png"""
from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "reports" / "figures"
BASE, CAND, SEL = "#9aa5b1", "#4c78a8", "#e45756"


def bar(ax, df, col, label_col, title, lower_better):
    d = df.sort_values(col, ascending=not lower_better)
    colors = [SEL if s else (CAND if r == "candidate" else BASE) for s, r in zip(d.selected, d.role)]
    ax.barh(d[label_col], d[col], color=colors)
    ax.set_title(title + (" (lower is better)" if lower_better else " (higher is better)"), fontsize=10)
    ax.invert_yaxis()
    for y, v in enumerate(d[col]):
        ax.text(v, y, f" {v:.3f}", va="center", fontsize=8)


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    specs = {
        "model_01": ("models/model_01/model_comparison.csv", [("anom_rmse", "Yield-anomaly RMSE, test 2008-19", True),
                                                               ("anom_r2", "Yield-anomaly R2, test 2008-19", False)]),
        "model_02_jul1": ("models/model_02/jul1/model_comparison.csv",
                          [("dep_rmse", "JJAS departure RMSE (1 Jul issue), 1981-2025", True),
                           ("bss_vs_climatology", "Brier skill, P(deficient)", False)]),
        "model_03": ("models/model_03/model_comparison.csv", [("val_pr_auc", "PR-AUC validation 2013-18", False),
                                                              ("test_pr_auc", "PR-AUC test 2019-25", False)]),
        "model_04": ("models/model_04/model_comparison.csv", [("val_rmse", "RMSE validation 2009-16", True),
                                                              ("test_rmse", "RMSE test 2017-25", True)]),
    }
    for tag, (path, panels) in specs.items():
        p = ROOT / path
        if not p.exists():
            continue
        df = pd.read_csv(p)
        df = df[~df.role.str.startswith("diagnostic")] if tag.startswith("model_02") else df
        fig, axes = plt.subplots(1, len(panels), figsize=(6 * len(panels), 3.4))
        for ax, (col, title, lb) in zip(axes, panels):
            bar(ax, df, col, "algorithm", title, lb)
        fig.suptitle(f"{tag}: red = selected, blue = candidate, grey = baseline", fontsize=10)
        fig.tight_layout()
        fig.savefig(FIG / f"comparison_{tag}.png", dpi=120)
        plt.close(fig)
        print("saved", tag)


if __name__ == "__main__":
    main()
