# Model Selection Summary (4 models × 4 candidate algorithms = 16 trained candidates)

**Selection rules** (fixed before results were seen, applied only to the four required candidates):

| Model | Selection metric | Data used for selection |
|---|---|---|
| 1 | lowest pooled anomaly RMSE | expanding-window test 2008–2019 (tuning only on 1995–2007) |
| 2 | lowest JJAS-departure RMSE | rolling-origin 1981–2025 (tuning only on 1971–1980) |
| 3 | highest PR-AUC | **validation** 2013–2018; test 2019–2025 reported once |
| 4 | lowest RMSE | **validation** 2009–2016; test 2017–2025 reported once |

Baselines are always reported next to the candidates and are never eligible for selection. Where a baseline is better, this is stated and a recommendation is given.

| Model | Candidates | Selected | Key metric of selected (and best baseline) | Beats simple baselines? |
|---|---|---|---|---|
| **1** Crop yield response | RF, XGBoost, LightGBM, CatBoost | **XGBoost** | Anomaly RMSE 0.460, R² 0.126, yield MAPE 39.8% (trend-only 0.492; ridge 0.457) | Beats trend-only on the point estimate, but **not significantly** (block bootstrap P = 0.88). Indistinguishable from ridge |
| **2** Seasonal climate, 1 June | RF, XGBoost, LightGBM, CatBoost | **Random Forest** | RMSE 22.47 %-pts, skill −2.4% vs climatology (climatology 21.94) | **No.** Spring predictability barrier; no candidate beats climatology |
| **2** Seasonal climate, 1 July | same | **CatBoost** | RMSE 20.81, skill +5.2%, AUC 0.60 (ridge 20.20, +7.9%, BSS +0.053) | Yes on RMSE; probabilities not better than climatology (BSS −0.05). Ridge is better |
| **3** Dry spell ≥ 7 d / 14 d | RF, XGBoost, LightGBM, CatBoost | **XGBoost** | Validation PR-AUC 0.577; test ROC-AUC 0.769, PR-AUC 0.388, BSS +0.084, recall 0.593 (logistic: val 0.583; test PR-AUC 0.434) | Mixed: better ranking than climatology (ROC-AUC), equal Brier skill, lower test PR-AUC; logistic regression is best |
| **3** Dry spell ≥ 10 d (severe) | same | **XGBoost** | Validation PR-AUC 0.448; test BSS −0.010 | **No** on test. Treat as climatological |
| **4** Root-zone water +14 d | RF, XGBoost, LightGBM, MLP | **LightGBM** | Validation RMSE 0.169; test RMSE 0.155, R² 0.777, MAE 0.108 (FAO-56 physics + climatology: RMSE 0.172, R² 0.725, MAE 0.101; persistence: RMSE 0.203) | **Yes**: beats persistence and the physics forecast on RMSE/R² in every soil, crop and irrigation group. Physics keeps a slightly lower MAE |

## Recommendations arising from the comparison (Phase 2)
1. **Model 2:** use ridge as the production seasonal model (it beats every tree model at 1 July), and replace the Gaussian probability layer with a calibrated classifier or quantile regression.
2. **Model 3:** deploy logistic regression or a logistic+GBM ensemble; recalibrate on recent years to handle the wetter 2019–2025 regime.
3. **Model 1:** more data would help more than more model capacity: DES/UPAg yields after 2019, taluka-level data, and crop-insurance yield estimates.
4. **All models:** the four-candidate requirement was met in full. On these small, noisy, climate-driven datasets simple regularised models often match or beat gradient boosting, and the report says so rather than overstating the ML.
