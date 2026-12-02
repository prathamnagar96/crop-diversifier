# Model 3: Sub-seasonal Dry-Spell Risk (comparison of four algorithms)

**Question:** will a damaging dry spell occur in the **next 14 days**?

**Targets** (dry day = IMD district rain < 2.5 mm; window **strictly t+1 … t+14**):
- **Y7 (primary):** the longest run of consecutive dry days in the window is ≥ 7.
- **Y10 (severe):** the same run is ≥ 10.

**Unit:** district × issue day, 1 June – 30 September, 1991–2025 (OMI starts in 1991). 46,970 rows.

**Features (all ≤ t):**
- rain lags and 3/7/14/30/60-day sums, rainy-day counts, current dry-run length, days since ≥ 20 mm, season-to-date rain and its anomaly, 7-day anomaly, regional 7-day rain;
- NASA POWER Tmax/Tmin/RH/wind/radiation/VPD/ET0, lagged 2 days, with 7-day means and RH tendency;
- MJO OMI (PC1, PC2, amplitude, angle);
- latest *published* Niño-3.4;
- day of season and DOY harmonics;
- district, and the climatological probability from training years.

**Code / artifacts:** `training/train_model_03.py`, `models/model_03/` (Y7) and `models/model_03/severe_Y10/`.

## Validation protocol
- **Blocked by year:** train 1991–2012 | validate 2013–2018 | **test 2019–2025, touched once**.
- **Tuning, isotonic calibration, decision threshold (max F1) and algorithm selection** all use the *validation* years only.
- **Selection metric:** validation PR-AUC. It is appropriate for an imbalanced event where missing a dry spell matters.
- **Tuning history (documented):**
  - Round 1 used a high-capacity grid, and on **validation** all four tree models scored below the logistic baseline (archived in `round1_archive/`).
  - Round 2 *added* strongly regularised settings (union search). Selection again used validation only.
  - Round-2 validation PR-AUC (Y7): RF 0.535 → 0.561, XGBoost 0.504 → 0.577, LightGBM 0.483 → 0.570, CatBoost 0.501 → 0.558.

## Y7: ≥ 7 consecutive dry days (base rate: train 0.257, validation 0.283, **test 0.182**)
**Validation (2013–2018)**
| Algorithm | Role | ROC-AUC | PR-AUC | Brier | BSS | Precision | Recall | F1 | Threshold | Selected |
|---|---|---|---|---|---|---|---|---|---|---|
| DOY climatology | baseline | 0.722 | 0.501 | 0.177 | 0.127 | 0.402 | 0.746 | 0.522 | 0.21 | |
| Markov chain (1st order) | baseline | 0.649 | 0.417 | 0.198 | 0.023 | 0.357 | 0.809 | 0.495 | 0.12 | |
| Logistic regression | baseline | 0.757 | **0.583** | 0.166 | 0.181 | 0.446 | 0.730 | 0.554 | 0.23 | |
| Random Forest | candidate | 0.752 | 0.561 | 0.165 | 0.187 | 0.492 | 0.644 | 0.558 | 0.26 | |
| **XGBoost** | candidate | 0.762 | **0.577** | 0.162 | 0.199 | 0.529 | 0.601 | 0.562 | 0.28 | **✔** |
| LightGBM | candidate | 0.765 | 0.570 | 0.162 | 0.202 | 0.509 | 0.643 | 0.568 | 0.26 | |
| CatBoost | candidate | 0.757 | 0.558 | 0.165 | 0.188 | 0.548 | 0.556 | 0.552 | 0.27 | |

**Test (2019–2025, reported once)**
| Algorithm | ROC-AUC | PR-AUC | Brier | BSS | Precision | Recall | F1 |
|---|---|---|---|---|---|---|---|
| DOY climatology | 0.739 | **0.452** | 0.136 | 0.084 | 0.274 | 0.792 | 0.407 |
| Markov chain | 0.676 | 0.300 | 0.144 | 0.034 | 0.238 | 0.839 | 0.371 |
| Logistic regression | **0.796** | 0.434 | **0.132** | **0.110** | 0.352 | 0.768 | 0.482 |
| Random Forest | 0.777 | 0.404 | 0.133 | 0.107 | 0.348 | 0.611 | 0.444 |
| **XGBoost (selected)** | 0.769 | 0.388 | 0.136 | 0.084 | 0.364 | 0.593 | 0.451 |
| LightGBM | 0.772 | 0.398 | 0.137 | 0.079 | 0.365 | 0.612 | 0.457 |
| CatBoost | 0.788 | 0.417 | 0.134 | 0.097 | 0.407 | 0.590 | 0.481 |

## Y10: ≥ 10 consecutive dry days (base rate: train 0.116, validation 0.131, **test 0.071**)
| Algorithm | Val PR-AUC | Val BSS | Test ROC-AUC | Test PR-AUC | Test BSS | Test recall | Test F1 | Selected |
|---|---|---|---|---|---|---|---|---|
| DOY climatology | 0.390 | 0.157 | 0.780 | **0.267** | 0.038 | 0.481 | 0.276 | |
| Markov chain | 0.257 | 0.012 | 0.726 | 0.153 | **0.043** | 0.303 | 0.220 | |
| Logistic regression | **0.542** | **0.250** | **0.820** | 0.235 | 0.007 | 0.489 | **0.311** | |
| Random Forest | 0.446 | 0.222 | 0.778 | 0.183 | −0.001 | 0.171 | 0.192 | |
| **XGBoost** | 0.448 | 0.216 | 0.759 | 0.175 | −0.010 | 0.232 | 0.214 | **✔** |
| LightGBM | 0.424 | 0.216 | 0.753 | 0.168 | −0.027 | 0.568 | 0.282 | |
| CatBoost | 0.426 | 0.212 | 0.787 | 0.193 | −0.042 | 0.438 | 0.297 | |

## Interpretation
1. **Moderate spells (Y7).** All candidates *rank* dry-spell windows better than climatology (test ROC-AUC 0.77–0.79 vs 0.74) and have positive Brier skill (+0.08 to +0.11).
   - Their test PR-AUC is below the climatological reference.
   - The test years had far fewer dry spells (base rate 0.18 vs 0.26–0.28 before). Models calibrated on 2013–2018 over-forecast risk in the wetter recent seasons. **This is a genuine distribution shift, not leakage**, and it depresses the precision-recall curve.
2. **Severe spells (Y10)** are rare (7% in test). No candidate beats climatology in test Brier skill. Probabilities for ≥ 10-day spells should be read as roughly climatological.
3. **Logistic regression is the strongest overall model** on both validation and test. The requirement to choose among the four tree algorithms is followed (XGBoost selected on validation), but this report recommends **also deploying the logistic model** or a simple ensemble.
4. **Recall vs precision.** At the validation-optimal F1 threshold, XGBoost catches 59% of test dry spells (Y7) with 36% precision. A lower threshold gives higher recall: climatology's threshold of 0.21 reaches 79% recall at 27% precision. The system shows the probability rather than a yes/no alert, so the farmer is not subject to one threshold.
5. **The Markov-chain baseline is weak.** Its transition probabilities are only month- and district-specific, and it ignores the regional and MJO state.

## Leakage checks (all passing; `tests/test_leakage.py`)
- The target window is t+1..t+14. Changing day t does not change the target.
- Overwriting all rainfall after t with 500 mm/day leaves every feature at t unchanged.
- The 1 June rolling windows equal the same year's 26 May – 1 June: there is **no Nov → Jun join**, because all rolling features are computed on continuous calendar series.
- POWER is lagged 2 days, OMI uses `available_from` ≤ t, and Niño-3.4 is joined by publication date.

## Why no LSTM/GRU
With 35 seasons × 11 highly correlated districts (inter-district JJAS correlation 0.66), the effective sample is small. Tree models already over-fit before regularisation, and logistic regression is the best model. A sequence model would add capacity where the evidence shows capacity is the problem, so it was not trained.
