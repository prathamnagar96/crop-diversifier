# Model 2: Seasonal Climate / ENSO Risk (comparison of four algorithms)

**Question:** how much monsoon (JJAS) rain will each district get this season, and what is the probability of a *deficient* monsoon?
**Target:** district JJAS rainfall departure (%) from the normal, where the normal is the mean over the **training years of each fold**. IMD 0.25° gridded rainfall, polygon-averaged.
**Derived probability:** P(deficient) = P(departure ≤ −20%), the IMD "deficient" category. It uses a Gaussian predictive distribution whose σ is the RMSE of the model's own *earlier* rolling-origin forecasts (causal).
**Data:** 11 districts × 75 seasons (1951–2025) = 825 district-seasons. Mean inter-district correlation 0.66, so the effective sample is closer to 75 than 825.
**Code / artifacts:** `training/train_model_02.py`, `models/model_02/{jun1,jul1}/`.

## The three information sources, kept separate
| Component | Implementation | Evidence |
|---|---|---|
| **(A) ENSO/IOD state at the issue date** | Niño-3.4 monthly anomalies, ONI FMA, DMI, each used only if published by the issue date (`available_from`). On 1 June: Niño-3.4 through April, DMI through April | Test `test_indices_respect_publication_lag` |
| **(B) ENSO forecast/persistence uncertainty** | Tier A: ridge model predicting **JAS ONI** from (A), refitted each fold on prior years | Tier-A skill 1981–2025: **1 June r = 0.64, RMSE 0.57 °C**; **1 July r = 0.73, RMSE 0.49 °C** |
| **(C) Regional rainfall response** | The four candidate algorithms learn the district departure from (A) + (B) + local predictors (Mar–May rain departure, previous-season departure, district normal, lat/lon; at 1 July also June rain departure) | Tables below |

A **perfect-ENSO diagnostic** isolates (C) from (B). It fits the departure on the *observed* JAS ONI, information nobody has at sowing time, so it is an upper bound, not a forecast.

## Validation protocol
- **Rolling origin:** for each test season Y = 1981 … 2025, train on all seasons < Y (at least 30), then predict Y. This gives 45 test seasons and 495 district-forecasts.
- **Hyperparameters:** chosen once by rolling origin over 1971–1980, before the test period.
- **Selection:** lowest test RMSE of the departure among the four candidates.
- **No random splits.** All eleven districts of a season are always in the same fold.

## Results: 1 June issue (pre-sowing)
| Algorithm | Role | RMSE (%-pts) | MAE | R² | Corr | RMSE skill vs climatology | Brier (deficient) | BSS | ROC-AUC | Selected |
|---|---|---|---|---|---|---|---|---|---|---|
| Climatology | baseline | 21.94 | 17.63 | 0.00 | — | 0.000 | 0.153 | 0.000 | — | |
| "El Niño ⇒ drought" rule | baseline | 22.81 | 17.93 | −0.08 | 0.09 | −0.039 | 0.285 | **−0.859** | 0.52 | |
| Ridge | baseline | 21.81 | 17.00 | 0.01 | 0.19 | +0.006 | 0.153 | −0.001 | 0.59 | |
| Perfect-ENSO diagnostic | not a forecast | 20.65 | 16.52 | 0.11 | 0.34 | +0.059 | 0.142 | +0.073 | 0.68 | |
| **Random Forest** | candidate | 22.47 | 17.58 | −0.05 | 0.16 | −0.024 | 0.163 | −0.061 | 0.59 | **✔** |
| XGBoost | candidate | 23.12 | 17.87 | −0.11 | 0.15 | −0.054 | 0.171 | −0.116 | 0.52 | |
| LightGBM | candidate | 23.56 | 18.17 | −0.15 | 0.08 | −0.074 | 0.177 | −0.154 | 0.50 | |
| CatBoost | candidate | 23.03 | 17.72 | −0.10 | 0.15 | −0.050 | 0.172 | −0.121 | 0.53 | |

## Results: 1 July issue (at sowing; adds June rainfall and May indices)
| Algorithm | Role | RMSE | MAE | R² | Corr | RMSE skill | Brier | BSS | ROC-AUC | Selected |
|---|---|---|---|---|---|---|---|---|---|---|
| Climatology | baseline | 21.94 | 17.63 | 0.00 | — | 0.000 | 0.153 | 0.000 | — | |
| "El Niño ⇒ drought" rule | baseline | 22.38 | 17.29 | −0.04 | 0.23 | −0.020 | 0.283 | −0.846 | 0.64 | |
| Ridge | baseline | **20.20** | 16.19 | 0.15 | 0.44 | **+0.079** | 0.145 | **+0.053** | 0.72 | |
| Perfect-ENSO diagnostic | not a forecast | 20.65 | 16.52 | 0.11 | 0.34 | +0.059 | 0.142 | +0.073 | 0.68 | |
| Random Forest | candidate | 21.92 | 17.33 | 0.00 | 0.27 | +0.001 | 0.161 | −0.049 | 0.61 | |
| XGBoost | candidate | 20.95 | 16.74 | 0.09 | 0.35 | +0.045 | 0.160 | −0.047 | 0.61 | |
| LightGBM | candidate | 21.17 | 16.69 | 0.07 | 0.33 | +0.035 | 0.155 | −0.014 | 0.64 | |
| **CatBoost** | candidate | 20.81 | 16.63 | 0.10 | 0.35 | +0.052 | 0.161 | −0.051 | 0.60 | **✔** |

## Interpretation
1. **At 1 June no candidate beats climatology.** This is the spring predictability barrier seen in the audit (pre-monsoon ONI r ≈ 0 with Vidarbha rainfall). The Random Forest is selected as the least-bad candidate, but its forecast should be read as "climatology with a small shift". The system says so in its output.
2. **ENSO is not destiny.** Even with the season's *actual* JAS ONI, only ~6% of RMSE (BSS +0.07) is explained. The naive "El Niño ⇒ drought" rule has a Brier skill of **−0.86**. It is far worse than climatology because it turns a probability shift into a certainty.
3. **At 1 July there is modest, genuine skill.** June rainfall plus a better ENSO estimate give the candidates +3.5% to +5.2% RMSE skill (CatBoost selected). The **linear ridge baseline is better still** (+7.9%, BSS +0.05). With 45 seasons, low-variance models win.
4. **Probabilities.** The candidates' deficiency probabilities have slightly *negative* Brier skill even when their point forecasts have skill. The Gaussian predictive spread is estimated from past errors and is not sharp enough to beat climatological frequencies. **Recommended next step:** replace the Gaussian spread with quantile regression or a calibrated classifier, and consider using ridge as the production Model 2.

## Limitations
- The 75-season record is small, and the ENSO–monsoon relationship is non-stationary (Kumar, Rajagopalan & Cane 1999).
- Index values are final, revised values, not the real-time vintages that were available at the time.
- No dynamical seasonal forecast (e.g. IMD or IRI probabilities) is used. The Tier-A persistence model is a reproducible stand-in.
