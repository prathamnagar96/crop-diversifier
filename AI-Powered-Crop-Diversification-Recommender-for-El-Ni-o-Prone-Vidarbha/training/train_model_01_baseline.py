"""MODEL 1 BASELINE - Generic Crop Recommendation Random Forest (assigned baseline).

Data: Dataset/Model1/baseline_crop_features.csv = the widely circulated Kaggle
"Crop Recommendation" table (22 crops x 100 rows; no district, year or source).
It has no time dimension, so a stratified random split is the only possible
evaluation. Its accuracy measures how separable the 22 synthetic-looking class
clusters are - NOT agricultural performance in Vidarbha. It is kept only as a
comparison point and is never used by the integrated system.
"""
import sys
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import ROOT, SEED, save_json, set_seeds  # noqa: E402

OUT = ROOT / "models" / "baselines"


def main():
    set_seeds()
    df = pd.read_csv(ROOT / "Dataset/Model1/baseline_crop_features.csv")
    X, y = df.drop(columns="label"), df.label
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, stratify=y, random_state=SEED)
    rf = RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1).fit(Xtr, ytr)
    p = rf.predict(Xte)
    cv = cross_val_predict(RandomForestClassifier(n_estimators=300, random_state=SEED, n_jobs=-1), X, y,
                           cv=StratifiedKFold(5, shuffle=True, random_state=SEED))
    res = {"holdout_accuracy": accuracy_score(yte, p), "holdout_macro_f1": f1_score(yte, p, average="macro"),
           "holdout_macro_precision": precision_score(yte, p, average="macro"),
           "holdout_macro_recall": recall_score(yte, p, average="macro"),
           "cv5_accuracy": accuracy_score(y, cv), "n_rows": len(df), "n_classes": int(y.nunique()),
           "vidarbha_kharif_crops_in_label_set": sorted(set(y) & {"cotton", "pigeonpeas", "maize", "rice",
                                                                    "mungbean", "blackgram"}),
           "soybean_in_label_set": "soybean" in set(y),
           "caveat": "random split on a dataset without time/space keys; not comparable to Model 1 metrics"}
    OUT.mkdir(parents=True, exist_ok=True)
    joblib.dump(rf, OUT / "kaggle_rf_baseline.joblib")
    save_json(res, OUT / "kaggle_rf_baseline_results.json")
    pd.DataFrame({"feature": X.columns, "importance": rf.feature_importances_}).sort_values(
        "importance", ascending=False).to_csv(OUT / "kaggle_rf_feature_importance.csv", index=False)
    print({k: (round(v, 4) if isinstance(v, float) else v) for k, v in res.items()})


if __name__ == "__main__":
    main()
