# Model 1: Crop Yield-Response Model (comparison of four algorithms)

**Question:** how does each Kharif crop's district yield respond to this season's weather and water stress?
**Data:** ICRISAT DLD unapportioned yields (11 districts, 8 crops), FAO-56 simulated stage-wise water stress, IMD and NASA POWER stage weather, HWSD district soils.
**Rows:** 1,466 district × year × crop, 1995–2019.
**Target:** `y_anom = log(yield) − causal trend`. The trend is a linear fit of log-yield over the previous ≤ 10 years, so a row's target never uses its own or later years.
**Code / artifacts:** `training/train_model_01.py`, `models/model_01/`.

## Validation protocol (time-aware, no shuffling)
1. **Tuning** on 1995–2007 only: train 1995–2003, validate 2004–2007. The grids are in `training_config.json` and the results in `tuning_results.csv`.
2. **Test by expanding window:** for each Y = 2008 … 2019, train on all years < Y with the frozen hyperparameters and predict Y. This gives 12 test years and 720 predictions.
3. **Selection metric:** lowest pooled RMSE of `y_anom` over these test predictions, among the four candidates. Baselines are shown for reference and cannot be selected.

## Results (expanding-window test 2008–2019)
Yield-space metrics back-transform with `exp(trend + anomaly)`. MAPE is well defined because all yields are > 0.

| Algorithm | Role | Anomaly RMSE | Anomaly MAE | Anomaly R² | Yield MAE (kg/ha) | Yield RMSE (kg/ha) | Yield R² | Yield MAPE % | Within-district-year crop rank ρ | Train time (s) | Selected |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Trend only (anomaly = 0) | baseline | 0.492 | 0.382 | 0.000 | 302.9 | 421.2 | 0.477 | 42.0 | — | 0.1 | |
| Ridge regression | baseline | 0.457 | 0.358 | 0.137 | 290.6 | 407.0 | 0.512 | 40.1 | 0.238 | 1.2 | |
| Random Forest | candidate | 0.476 | 0.373 | 0.061 | 291.5 | 401.4 | 0.525 | 40.9 | 0.080 | 38.9 | |
| **XGBoost** | candidate | **0.460** | 0.361 | 0.126 | 286.5 | 395.0 | 0.540 | 39.8 | 0.164 | 30.5 | **✔** |
| LightGBM | candidate | 0.468 | 0.364 | 0.095 | 289.8 | 403.3 | 0.521 | 40.6 | 0.153 | 5.2 | |
| CatBoost | candidate | 0.464 | 0.360 | 0.111 | 281.1 | 389.9 | 0.552 | 39.8 | 0.134 | 554.2 | |

Yield-space R² (0.48–0.55) is inflated by between-crop and between-district level differences that the trend already captures. The **anomaly R²** is the honest measure of weather-driven skill.

## Is the selection meaningful? (paired block bootstrap over test years, 5,000 reps)
From `bootstrap_comparison.csv`:

| Comparison | RMSE difference | 95% CI of MSE difference | P(first is worse) |
|---|---|---|---|
| Trend-only vs XGBoost | +0.032 | [−0.020, +0.085] | 0.88 |
| XGBoost vs Ridge | +0.003 | [−0.030, +0.032] | 0.58 |
| RF vs XGBoost | +0.017 | [−0.001, +0.035] | 0.97 |
| LightGBM vs XGBoost | +0.008 | [+0.001, +0.014] | 0.98 |
| CatBoost vs XGBoost | +0.004 | [−0.004, +0.013] | 0.81 |

**Interpretation:**
- XGBoost is the best of the four required candidates. It is significantly better than LightGBM and almost significantly better than Random Forest.
- **Its advantage over the trend-only baseline is not statistically significant with 12 test years.** It is statistically indistinguishable from a regularised linear model.
- Weather explains roughly 10–14% of the out-of-sample variance of district yield anomalies. The rest comes from factors not in the data: pests (e.g. pink bollworm, yellow mosaic), prices, management and statistical reporting noise.
- This is a realistic finding for district statistics and is the main reason the integration layer treats yields as **distributions**.

## Ablation: concurrent ENSO/IOD indices as extra features (`ablation_enso.json`)
| Feature set | Anomaly RMSE | Anomaly R² |
|---|---|---|
| Weather + stress (selected) | 0.460 | 0.126 |
| + ONI JJA, ONI JAS, DMI JJAS | 0.487 | 0.021 |

Adding ENSO indices *degrades* test performance. ENSO affects yield only through the local weather, which the model already sees, and the extra year-level variables let the trees over-fit year effects. This confirms the architecture decision to exclude ENSO from Model 1 and let it enter through Model 2.

## Assigned baseline: generic Kaggle crop-recommendation RF
`training/train_model_01_baseline.py` gives holdout accuracy 0.993 and 5-fold CV accuracy 0.995 on the Kaggle table (22 classes × 100 rows, random split). This number **cannot be compared** with the metrics above:
- the dataset has no years or districts, so no time-aware validation is possible;
- it contains no soybean, Vidarbha's largest Kharif crop;
- its near-perfect accuracy reflects well-separated, likely synthetic class clusters, not agricultural skill.

It is kept only as the assigned baseline (`models/baselines/`).

## Limitations
- District averages, not farm plots. Farmer N/P/K/pH are therefore **not** learned inputs and are used for advisory notes only.
- Maize has only 69 rows. "Minor pulses" is a DLD aggregate (mainly green gram and black gram).
- Yields end in 2019, so the trend level used operationally is extrapolated one year past the last observation (see methodology §6).
- Irrigation enters only through the FAO-56 stress features. District irrigation statistics were unusable (they end in 2008 and have no soybean).
