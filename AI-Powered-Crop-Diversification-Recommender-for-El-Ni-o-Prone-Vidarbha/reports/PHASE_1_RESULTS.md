# PHASE 1 RESULTS
## AI-Powered Crop Diversification Recommender System for El Niño-Prone Regions of Vidarbha

**Date:** 2026-09-28 · **Status:** data pipeline, 4 models × 4 candidate algorithms, integration/optimisation layer, end-to-end test and minimal UI implemented.

All numbers below come from files under `models/`, `data/metadata/` and `reports/`. None were typed in by hand without a source file. Where the ML did not beat a simple baseline, that is stated.

---

## 1. Datasets downloaded
**16 authoritative datasets** were downloaded (13 used in models; 3 evaluated and rejected). Details are in `data/metadata/data_manifest.csv`, and every file has a URL, UTC time and SHA-256 in `data/external/MANIFEST.csv`.

| # | Dataset | Type | Size (MB) | Used by |
|---|---|---|---|---|
| 1 | IMD 0.25° gridded daily rainfall, **1951–2025** (1978–2023 local; the rest downloaded; the 2023 re-download is byte-identical to the local file) | observed (gauge-interpolated) | 1,934 | M1, M2, M3, M4, integration |
| 2 | IMD 1° gridded daily Tmax/Tmin, 1951–2025 | observed | 211 | QC of NASA POWER temperature |
| 3 | NASA POWER daily, 26 MERRA-2 points in 11 district polygons, 1981 → 2026-09-20 | reanalysis | 35 | M1, M3, M4 (ET0), 2026 rain proxy, simulator check |
| 4 | NOAA CPC ONI (1950 → JJA 2026) | derived (SST) | < 0.1 | M2, M1 ablation |
| 5 | NOAA CPC ERSSTv5 monthly Niño indices (1950 → Jun 2026) | derived | < 0.1 | M2, M3 |
| 6 | NOAA PSL DMI, HadISST1.1 (1870 → May 2026) | derived | < 0.1 | M2 |
| 7 | NOAA PSL OMI MJO index (1991 → Jun 2026) | derived (satellite OLR) | 0.5 | M3 |
| 8 | ICRISAT DLD APY, *unapportioned* (11 districts, 1990–2019) | official statistics | 13.3 | M1, integration |
| 9 | ICRISAT DLD APY, *apportioned* (8 parent districts, 1966–2017) | official statistics | 12.0 | audit (year convention, crop shares) |
| 10 | geoBoundaries IND ADM2 (ODbL) | boundaries | 8.0 | all spatial aggregation |
| 11 | FAO/IIASA HWSD v2.0 (raster + database) | soil database | 129.7 | M4 soils, M1 soil features |
| 12 | FAO-56 Tables 11, 12, 22 (web edition) | published parameters | 0.4 | FAO-56 simulator |
| 13 | CACP MSP + projected A2+FL cost, KMS 2026-27 (PIB release 2260618) | official prices | 0.3 | optimiser objective |
| 14–16 | ICRISAT DLD crop-wise irrigated area; source-wise irrigated area; farm harvest prices | official statistics | 12.3 | **rejected** (irrigation ends 2008 with no soybean; prices lack soybean/cotton) |

**Rejected or replaced project files (7):**
- `master_crop_climate_vidarbha.csv`
- `macro_climate_train.csv`
- `noaa_oni_1978_2023.csv`
- `subseasonal_downscaler_train.csv` (leakage)
- `synthetic_soil_water_balance.csv` (invalid ET0)
- `vidarbha_soil_properties.csv`
- the 3-district POWER file (replaced)

`baseline_crop_features.csv` (Kaggle) is **retained only as the Model 1 baseline**.

**Unavailable (4):**
- SoilGrids 2.0 (ISRIC timeouts) → replaced by HWSD v2
- ESA CCI SM (not downloaded; size) → MERRA-2 used instead
- BoM RMM (HTTP 403) → replaced by OMI
- data.gov.in API (timeout; needs key)

**No synthetic data were substituted for observations.**

## 2. Sources
IMD Pune, ICRISAT, NASA LaRC (POWER), NOAA CPC, NOAA PSL, FAO/IIASA (HWSD), FAO (Irrigation & Drainage Paper 56), Government of India (PIB/CACP), geoBoundaries. See `reports/data_sources.md`.

## 3. Dataset sizes (processed, `data/processed/`)
| Table | Rows | Content |
|---|---|---|
| rain_daily | 301,334 | 11 districts × 1951–2025 daily, polygon-weighted IMD rainfall |
| tempimd_daily | 301,334 | 11 districts × 1951–2025 IMD Tmax/Tmin |
| weather_daily | 183,689 | 11 districts × 1981-01-01 → 2026-09-20, POWER + FAO-56 PM ET0 |
| crop_panel | 1,466 | district × year × crop, causal yield anomaly (1995–2019) |
| season_features | 3,960 | district × year × crop FAO-56 stress + stage weather (1981–2025) |
| m3_dataset | 46,970 | district × issue day (JJAS 1991–2025) |
| Model 4 corpus | 613,800 | simulated issue-weeks (built in memory by `train_model_04.py`) |
| indices, OMI, soils, prices | 1,878 / 12,959 / 11 + 4 / 8 | climate drivers, HWSD soils, MSP |

## 4. Geographic coverage
**All 11 Vidarbha districts:** Akola, Amravati, Buldhana, Washim, Yavatmal, Nagpur, Wardha, Bhandara, Gondia, Chandrapur, Gadchiroli.
- District values are area-weighted polygon means of 12–36 IMD cells, never a single grid cell.
- POWER values are means over 1–5 interior MERRA-2 points.
- Model 1 uses the DLD *unapportioned* panel, which names all 11 present-day districts.
- The 1966-boundary DLD data (8 parents) were used only in the audit, with an explicit crosswalk (Washim→Akola, Gondia→Bhandara, Gadchiroli→Chandrapur) in `preprocessing/config.py`.

## 5. Temporal coverage
| Source | Coverage |
|---|---|
| Rainfall | 1951–2025 (75 seasons) |
| Daily weather | 1981 → 20 Sep 2026 |
| ENSO/IOD indices | to mid-2026 |
| MJO | 1991 → Jun 2026 |
| Crop yields | 1990–2019 (modelled rows 1995–2019) |
| Live 2026 rainfall | quantile-mapped NASA POWER (IMD 2026 grid not yet published) |

## 6. Model 1: crop yield response (target: log yield anomaly vs causal trend)
Expanding-window test 2008–2019, trained on all prior years:

| Algorithm | Anomaly RMSE | Anomaly R² | Yield MAE (kg/ha) | Yield RMSE | Yield R² | MAPE % |
|---|---|---|---|---|---|---|
| Random Forest | 0.476 | 0.061 | 291.5 | 401.4 | 0.525 | 40.9 |
| **XGBoost ✔** | **0.460** | **0.126** | 286.5 | 395.0 | 0.540 | 39.8 |
| LightGBM | 0.468 | 0.095 | 289.8 | 403.3 | 0.521 | 40.6 |
| CatBoost | 0.464 | 0.111 | 281.1 | 389.9 | 0.552 | 39.8 |
| *baseline: trend only* | 0.492 | 0.000 | 302.9 | 421.2 | 0.477 | 42.0 |
| *baseline: ridge* | 0.457 | 0.137 | 290.6 | 407.0 | 0.512 | 40.1 |

Block bootstrap over years: XGBoost vs trend-only P = 0.88, which is **not significant with 12 test years**. XGBoost and ridge are indistinguishable. Adding concurrent ENSO indices *worsened* RMSE (0.487).

Assigned baseline (Kaggle RF classifier): accuracy 0.993 on a random split. **This is not comparable**: the data have no time or space keys and no soybean.

## 7. Model 2: seasonal monsoon risk (target: district JJAS % departure; P(deficient ≤ −20%))
Rolling origin, 45 test seasons 1981–2025:

| Algorithm | 1 June RMSE (skill vs clim.) | 1 July RMSE (skill) | 1 July BSS | 1 July AUC |
|---|---|---|---|---|
| Random Forest | 22.47 (−2.4%) **✔ 1 Jun** | 21.92 (+0.1%) | −0.049 | 0.61 |
| XGBoost | 23.12 (−5.4%) | 20.95 (+4.5%) | −0.047 | 0.61 |
| LightGBM | 23.56 (−7.4%) | 21.17 (+3.5%) | −0.014 | 0.64 |
| CatBoost | 23.03 (−5.0%) | **20.81 (+5.2%) ✔ 1 Jul** | −0.051 | 0.60 |
| *climatology* | 21.94 | 21.94 | 0 | — |
| *ridge* | 21.81 (+0.6%) | **20.20 (+7.9%)** | **+0.053** | 0.72 |
| *"El Niño ⇒ drought" rule* | 22.81 | 22.38 | **−0.85** | 0.64 |
| *perfect-ENSO diagnostic (not a forecast)* | 20.65 (+5.9%) | 20.65 | +0.073 | 0.68 |

- **(A) ENSO state:** publication-lag-aware Niño-3.4, ONI and DMI.
- **(B) ENSO forecast uncertainty:** the Tier-A JAS ONI forecast reaches r = 0.64 at 1 June and 0.73 at 1 July.
- **(C) Regional response:** the four candidates above.

**Indicative 2026 check** (single season; the observation is quantile-mapped POWER, not IMD):
- The 1 July 2026 forecast predicted deficits of −16% to −25% (mean −21%). The proxy observation to 20 Sep was −8% to −25% (mean −16%). The direction and size were correct.
- The deficiency probabilities were overconfident: Brier 0.26 vs climatology 0.14.
- File: `reports/validation/kharif2026_model2_indicative_check.csv`.

## 8. Model 3: 14-day dry spell (target: longest run of < 2.5 mm days in t+1..t+14 ≥ 7)
Train 1991–2012 | validate 2013–2018 | test 2019–2025:

| Algorithm | Val PR-AUC | Test ROC-AUC | Test PR-AUC | Test Brier | Test BSS | Test recall | Test precision | Test F1 |
|---|---|---|---|---|---|---|---|---|
| Random Forest | 0.561 | 0.777 | 0.404 | 0.133 | 0.107 | 0.611 | 0.348 | 0.444 |
| **XGBoost ✔** | **0.577** | 0.769 | 0.388 | 0.136 | 0.084 | 0.593 | 0.364 | 0.451 |
| LightGBM | 0.570 | 0.772 | 0.398 | 0.137 | 0.079 | 0.612 | 0.365 | 0.457 |
| CatBoost | 0.558 | 0.788 | 0.417 | 0.134 | 0.097 | 0.590 | 0.407 | 0.481 |
| *DOY climatology* | 0.501 | 0.739 | 0.452 | 0.136 | 0.084 | 0.792 | 0.274 | 0.407 |
| *Markov chain* | 0.417 | 0.676 | 0.300 | 0.144 | 0.034 | 0.839 | 0.238 | 0.371 |
| *logistic regression* | 0.583 | 0.796 | 0.434 | 0.132 | 0.110 | 0.768 | 0.352 | 0.482 |

**Severe spells (≥ 10 days):** XGBoost selected (validation PR-AUC 0.448), but test BSS was −0.010. No candidate beat climatology on the test years.

The test years were much wetter (base rate 0.18 vs 0.26 in training). That distribution shift lowers test PR-AUC.

## 9. Model 4: 14-day root-zone water forecast (target SIMULATED by FAO-56 on observed weather)
Train 1981–2008 | validate 2009–2016 | test 2017–2025:

| Approach | Val RMSE | Test MAE | Test RMSE | Test R² | Test nRMSE |
|---|---|---|---|---|---|
| Random Forest | 0.171 | 0.109 | 0.156 | 0.773 | 0.156 |
| XGBoost | 0.170 | 0.110 | 0.158 | 0.768 | 0.158 |
| **LightGBM ✔** | **0.169** | 0.108 | **0.155** | **0.777** | 0.155 |
| MLP | 0.204 | 0.126 | 0.186 | 0.678 | 0.186 |
| *FAO-56 physics + climatological forcing* | 0.203 | **0.101** | 0.172 | 0.725 | 0.172 |
| *persistence* | 0.225 | 0.134 | 0.203 | 0.617 | 0.203 |

The FAO-56 simulator's daily anomalies correlate with MERRA-2 root-zone wetness at r = 0.58 (range 0.44–0.69 across districts).

## 10. Selected algorithms
| Model | Selected | Selection basis |
|---|---|---|
| M1 yield response | **XGBoost** | lowest expanding-window test RMSE among candidates |
| M2 seasonal risk | **Random Forest** (1 June), **CatBoost** (1 July) | lowest rolling-origin RMSE among candidates |
| M3 dry spell | **XGBoost** (≥ 7 d and ≥ 10 d) | highest validation PR-AUC |
| M4 soil water | **LightGBM** | lowest validation RMSE |

In M1, M2 and M3 a simple regularised baseline (ridge or logistic) matches or beats the selected tree model. This is documented in `model_selection.md` together with deployment recommendations.

## 11. Exact validation methodology
- **M1:** tuning 1995–2003 → 2004–2007. Frozen configurations were then tested with an expanding window over 2008–2019 (12 folds), plus a block bootstrap over years.
- **M2:** rolling origin (train on all seasons < Y) for Y = 1981–2025. Tuning by rolling origin over 1971–1980. Normals and Tier A are refitted in every fold.
- **M3:** blocked years 1991–2012 / 2013–2018 / 2019–2025. Isotonic calibration, threshold (max F1) and selection are all done on validation, and the test set was used once. There was a documented second tuning round driven by validation evidence (`round1_archive/`).
- **M4:** blocked years 1981–2008 / 2009–2016 / 2017–2025. There was a documented second MLP learning-rate round.
- **No random train/test split was used for any temporal model.** Folds are grouped by year, because inter-district correlation is 0.66.

## 12. Important features (SHAP; `reports/explainability_model_0X.md`)
| Model | Leading features |
|---|---|
| M1 | trend level (reversion), monsoon departure, vegetative-stage rain (waterlogging), mid/vegetative dry-run length, radiation |
| M2, 1 June | Niño-3.4 tendency, DMI, Tier-A JAS ONI forecast, pre-monsoon rain |
| M2, 1 July | June rain departure, Tier-A JAS ONI, Niño-3.4 tendency, DMI |
| M3 | day-of-season climatology, **MJO** (4 of the top 10 features), Niño-3.4, minimum temperature, recent rain |
| M4 | current water state, expected 14-day rain, crop stage (DAS, Kc now and at t+14), TAW, irrigation |

## 13. Integration: implemented and tested
`integration/recommender.py` works as follows:
1. 44 analog seasons are weighted by the Model 2 predictive distribution and re-weighted to match the Model 3 dry-spell probability. Observed weather up to the issue date is shared by all scenarios.
2. Each analog is expanded ×10 with **jointly resampled out-of-sample Model 1 residuals**, giving 440 scenarios. This represents unexplained yield risk and keeps its correlation across crops.
3. The FAO-56 simulator plus Model 1 give per-crop yields for the farmer's soil, irrigation and sowing period. Returns are net of cost at MSP 2026-27 prices.
4. Model 4 gives the soil-water status.
5. An exact LP maximises (1 − λ)·E + λ·ES₂₀%, subject to:
   - ≥ 2 crops, each 10–60% of the land;
   - ≤ 3 crops;
   - the previous-season crop capped at 40%;
   - crops must be grown locally (≥ 1% of district Kharif area in DLD);
   - no rainfed paddy on shallow soils.

**End-to-end example** (1 July 2026 plan, Akola, 5 acres, rainfed, deep black soil, previous crop soybean):

```
Climate risk (monsoon): High  (P deficient 42% vs 20% normal)
Dry-spell risk (next 14 d): Moderate  (P >=7 dry days 25%, >=10: 6%)
Soil-water availability: Good  (now 99%, in 14 d 95% of capacity)
Overall climate stress: Moderate (32%)
Recommended diversification:
  Green gram / black gram 50% (2.50 acres) | Soybean 40% (2.00 acres) | Cotton 10% (0.50 acres)
  Expected net return Rs 19.6k/ha; worst-20% seasons Rs -5.2k/ha
Alternative plan: Green gram / black gram 45%, Soybean 40%, Kharif sorghum 15%
vs best single crop (soybean): worst-20% return +Rs 6.8k/ha, expected return -Rs 4.1k/ha
```
Full output: `reports/examples/recommendation_Akola_none_2026.json`.

**Response to inputs** (`reports/examples/sensitivity_2026.csv`, all shares from the LP):

| Input change | Result |
|---|---|
| Cautious | pulses 55%, sorghum 25%, soybean 20% (worst-20% return improves −5.2 → −2.0k) |
| Return-seeking | cotton 60%, soybean 40% |
| Protective irrigation | cotton 60%, soybean 40% (expected return 29.9k) |
| Shallow soil | cotton dropped |
| Late sowing | sorghum and pulses rise |
| Gondia | rice 35% enters the plan |

Because diversification is a hard constraint, in 2 of 10 cases the mandatory mix has a slightly lower worst-20% return than the best single crop. This is reported, not hidden.

## 14. Data-leakage controls (automated: `tests/test_leakage.py`, `tests/test_fao56.py`, `tests/test_end_to_end.py`; 15/15 pass)
- The Model 3 target window is strictly t+1..t+14. Features are unchanged when all future rain is overwritten, and there is no Nov → Jun join.
- Climate indices are joined by publication date. May Niño-3.4 is absent at 1 June (tested).
- The yield trend never uses the target year (tested). All normals, climatologies, Tier-A and Markov parameters are fitted inside training folds.
- POWER is lagged 2 days in Model 3. Future rain is excluded from Model 4 features.
- Analog scenarios exclude the planned season, and observed data are used only up to the issue date.
- The FAO-56 mass balance closes to 1e-6 mm/day, and the season state resets every year.

## 15. Known limitations
1. **Yield data are district averages** (1990–2019). N/P/K/pH are advisory only, not learned. Weather explains ~13% of yield-anomaly variance, and the gain over trend-only is not significant.
2. **Seasonal predictability is low at 1 June.** The 1 July models have modest skill, but their probabilities are not better than climatology. The rolling-origin tests and the 2026 check both show overconfident deficiency probabilities.
3. **Dry-spell models** gain little over climatology and logistic regression on the 2019–2025 test, and severe (≥ 10-day) spells have no test skill.
4. **Model 4 targets are simulated.** HWSD + Saxton–Rawls available water is lower than HWSD's own class values. Rice is modelled without ponding, and pigeonpea parameters are a proxy.
5. **Live 2026 rainfall** is quantile-mapped POWER (daily r = 0.54 vs IMD; under-counts dry days).
6. **Economics:** MSP and projected costs only. The paddy→rice and kapas→lint conversions are assumptions. DLD groundnut and maize yields include non-Kharif seasons (warnings added). Market price risk, pests and intercropping are not modelled.
7. **Unimplemented:** the learned climate-stress meta-model and the 2000–2019 hindcast backtest of the whole system.
8. This is a **research prototype, not a validated or guaranteed agronomic recommendation**.

## 16. What remains (Phase 2)
1. **System hindcast backtest** 2000–2019 against the B1–B5 baselines, with all models retrained per year. This is the main missing validation.
2. **Probability recalibration:** switch M2 to ridge or quantile regression with calibrated classes; use logistic or an ensemble for M3 with recent-years recalibration.
3. A learned climate-stress meta-model (architecture E.4) on out-of-fold outputs.
4. Extend yields beyond 2019 (DES/UPAg), obtain measured pigeonpea parameters, and retry SoilGrids and ESA CCI.
5. Replace the POWER proxy with IMD real-time gridded rainfall for the current season.
6. Agronomist review (Dr. PDKV Akola / KVKs) of the feasibility and rotation rules. Encode the ICAR-CRIDA contingency plans.
7. UI polish, Marathi text, offline use.
