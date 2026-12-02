"""Shared training utilities: seeds, the four candidate algorithms, metrics, I/O."""
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "preprocessing"))
SEED = 42


def set_seeds(seed: int = SEED) -> None:
    random.seed(seed)
    np.random.seed(seed)
    os.environ["PYTHONHASHSEED"] = str(seed)


def make_model(algo: str, task: str, params: dict | None = None, seed: int = SEED):
    """algo in {rf, xgboost, lightgbm, catboost}; task in {reg, clf}."""
    params = dict(params or {})
    if algo == "rf":
        from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
        cls = RandomForestRegressor if task == "reg" else RandomForestClassifier
        return cls(random_state=seed, n_jobs=-1, **params)
    if algo == "xgboost":
        import xgboost as xgb
        cls = xgb.XGBRegressor if task == "reg" else xgb.XGBClassifier
        return cls(random_state=seed, n_jobs=-1, tree_method="hist", verbosity=0, **params)
    if algo == "lightgbm":
        import lightgbm as lgb
        cls = lgb.LGBMRegressor if task == "reg" else lgb.LGBMClassifier
        return cls(random_state=seed, n_jobs=-1, verbose=-1, **params)
    if algo == "catboost":
        import catboost as cb
        cls = cb.CatBoostRegressor if task == "reg" else cb.CatBoostClassifier
        return cls(random_seed=seed, verbose=0, thread_count=-1, allow_writing_files=False, **params)
    raise ValueError(algo)


ALGOS = ["rf", "xgboost", "lightgbm", "catboost"]
ALGO_NAMES = {"rf": "Random Forest", "xgboost": "XGBoost", "lightgbm": "LightGBM", "catboost": "CatBoost",
              "mlp": "MLP (neural network)"}


def reg_metrics(y, p) -> dict:
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = p - y
    ss_res, ss_tot = (err ** 2).sum(), ((y - y.mean()) ** 2).sum()
    return {"mae": float(np.abs(err).mean()), "rmse": float(np.sqrt((err ** 2).mean())),
            "r2": float(1 - ss_res / ss_tot) if ss_tot > 0 else float("nan")}


def mape(y, p) -> float:
    y, p = np.asarray(y, float), np.asarray(p, float)
    m = y > 0
    return float(np.mean(np.abs(p[m] - y[m]) / y[m]) * 100)


def clf_metrics(y, prob, threshold=0.5) -> dict:
    from sklearn.metrics import (accuracy_score, average_precision_score, brier_score_loss, f1_score,
                                 precision_score, recall_score, roc_auc_score)
    y = np.asarray(y).astype(int)
    prob = np.asarray(prob, float)
    pred = (prob >= threshold).astype(int)
    base = y.mean()
    brier = brier_score_loss(y, prob)
    return {"roc_auc": float(roc_auc_score(y, prob)), "pr_auc": float(average_precision_score(y, prob)),
            "brier": float(brier), "brier_climatology": float(base * (1 - base)),
            "bss": float(1 - brier / (base * (1 - base))),
            "accuracy": float(accuracy_score(y, pred)), "precision": float(precision_score(y, pred, zero_division=0)),
            "recall": float(recall_score(y, pred, zero_division=0)), "f1": float(f1_score(y, pred, zero_division=0)),
            "threshold": float(threshold), "base_rate": float(base)}


def save_json(obj, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str))


class Timer:
    def __enter__(self):
        self.t = time.perf_counter()
        return self

    def __exit__(self, *a):
        self.s = time.perf_counter() - self.t
