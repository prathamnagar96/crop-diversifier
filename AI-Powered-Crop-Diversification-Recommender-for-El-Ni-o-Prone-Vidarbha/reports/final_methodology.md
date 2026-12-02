# Final Methodology (Phase 1 implementation)

This document records exactly how data were processed, how each model was trained and validated, and how the models are combined. Results are in `model_0X_comparison.md`, `model_selection.md` and `PHASE_1_RESULTS.md`. Design rationale is in `PROJECT_ARCHITECTURE.md`.

## 1. Reproduction

```
python preprocessing/fetch_external.py        # NOAA, ICRISAT DLD, geoBoundaries, (HWSD via --only soil)
python preprocessing/fetch_imd.py             # IMD rain 1951-1977, 2023-2025; IMD Tmax/Tmin 1951-2025
python preprocessing/fetch_power.py           # NASA POWER, 26 grid points
python preprocessing/build_climate.py         # district rain (polygon-weighted), POWER + FAO-56 ET0
python preprocessing/build_indices.py         # ONI / Nino-3.4 / DMI / OMI with publication dates
python preprocessing/build_soil.py            # HWSD v2 -> district soils, farmer soil classes (Saxton-Rawls)
python preprocessing/build_crop_panel.py      # DLD panel, causal yield anomaly, MSP prices
python preprocessing/build_season_features.py # FAO-56 simulation of every district x year x crop
python training/train_model_01.py ; python training/train_model_01_baseline.py ; python training/bootstrap_model_01.py
python training/train_model_02.py --issue jun1 ; python training/train_model_02.py --issue jul1
python training/train_model_03.py Y7 ; python training/train_model_03.py Y10
python training/train_model_04.py
python training/explain_models.py ; python training/plot_comparisons.py ; python training/report_tables.py
python preprocessing/write_manifest.py        # data/metadata/data_manifest.csv
python -m pytest tests -q
python inference/demo.py                      # end-to-end farmer example
python inference/sensitivity.py               # allocations respond to inputs
streamlit run app/streamlit_app.py            # minimal UI
```

- All seeds are fixed at 42 (`training/common.py`).
- Every training script writes `training_config.json`, `feature_list.json`, `model_comparison.csv`, `validation_results.csv`, `feature_importance.csv`, `tuning_results.csv`, the four `candidate_*.joblib` files and `best_model.joblib` (a bundle that also holds the preprocessing objects: normals, climatologies, calibrators and the Tier-A model).

## 2. Spatial processing

- **Districts:** the 11 present-day Vidarbha districts, from geoBoundaries IND ADM2 (2021 boundaries, ODbL). Name crosswalk: Buldhana = "Buldana", Gondia = "Gondiya".
- **Gridded → district:** area-weighted mean over every grid cell intersecting the district polygon (weight = intersected fraction of the cell), renormalised per day over valid cells (`preprocessing/spatial.py`). This applies to IMD 0.25° rainfall (12–36 cells per district) and IMD 1° temperature.
- **NASA POWER:** mean of all MERRA-2 grid centres (0.5° × 0.625°) inside the polygon, 1–5 per district and 26 in total.
- **HWSD soils:** pixel counts of each soil mapping unit inside the polygon × component share.
- **Historical boundaries:** the DLD *unapportioned* panel uses present-day districts, so no crosswalk is needed for Model 1. The *apportioned* panel (1966 boundaries) was used only in the audit. Its crosswalk (Washim→Akola, Gondia→Bhandara, Gadchiroli→Chandrapur) is in `config.DLD_PARENT`, and the two are never presented as identical.

## 3. Physics components (not machine learning)

**FAO-56 reference ET** (`preprocessing/et0.py`):
- Penman–Monteith, eq. 6, with eqs. 8, 11–14, 21–25 and 37–40, using POWER Tmax, Tmin, dew point, Rs, u₂ and pressure. G = 0 for daily steps.
- Hargreaves (eq. 52) is used only where Rs is missing (1981–83).

**FAO-56 root-zone water balance** (`preprocessing/fao56_sim.py`), vectorised over runs:
- **Crop coefficient:** single-Kc curve built from FAO-56 Table 12 values and Table 11 stage lengths.
- **Root growth:** from 0.15 m to Zr_max over the initial and development stages. Zr_max is the midpoint of the Table 22 range, capped by soil depth.
- **Available water:** TAW = 1000 (θ_FC − θ_WP) Zmax. The depletion fraction is p = p_Table22 + 0.04 (5 − ETc), clipped to [0.1, 0.8]. The stress coefficient follows eq. 84 and the depletion balance follows eq. 85.
- **Runoff:** SCS curve number (TR-55, CN-II). Deep percolation occurs whenever depletion would drop below 0.
- **Irrigation modes:** none; protective (refill to FC when Dr > RAW in the mid stage, at most 2 events); assured (refill whenever Dr > RAW).
- **Season reset:** every season starts on 1 June at 80% depletion. Before sowing, Kc = 0.30 (fallow).
- **Sowing rule:** first day on or after 15 June with ≥ 75 mm cumulative rain since 1 June, capped at 31 July. This is a model assumption.
- **Rice** uses the same upland bucket (no ponding), which is a known limitation.
- **Pigeonpea** uses a flagged proxy, since FAO-56 does not list it.
- **Tests** (`tests/test_fao56.py`): mass balance closes to < 1e-6 mm/day in all irrigation modes; 0 ≤ Dr ≤ TAW; 0 ≤ Ks ≤ 1; ETa ≤ ETc; Kc = Kc_ini at sowing; assured irrigation never increases stress.

**Soil hydraulics:** Saxton & Rawls (2006) pedotransfer functions from HWSD sand, clay and organic matter (OC × 1.724), giving θ_FC (−33 kPa) and θ_WP (−1500 kPa). Each farmer soil class maps to a HWSD component:

| Farmer class | HWSD component | Depth cap |
|---|---|---|
| deep_black | Vertisol | none |
| medium_black | vertic Cambisol | 0.75 m |
| shallow | Leptosol | 0.40 m |
| red_lateritic | Luvisol/Lixisol | 0.90 m |

The depth caps follow the farmer categories' own definitions and are assumptions.

## 4. Models — targets, features, validation

| | Model 1 | Model 2 | Model 3 | Model 4 |
|---|---|---|---|---|
| Question | How does each crop's district yield respond to this season's weather and water stress? | How much monsoon (JJAS) rain will the district get? | Will a long dry spell occur in the next 14 days? | How much root-zone water will remain in 14 days? |
| Unit | district × year × crop | district × year × issue date | district × day (1 Jun – 30 Sep) | district × year × crop × soil × irrigation × issue week |
| Rows | 1,466 (1995–2019) | 825 (75 seasons, 1951–2025) | 46,970 (1991–2025) | 613,800 (1981–2025) |
| Target | log(yield) − causal trend (prior ≤ 10 years) | JJAS % departure from training-years normal | Y7: longest dry run (< 2.5 mm) in t+1..t+14 ≥ 7 days; Y10: ≥ 10 | relative available water 1 − Dr/TAW at t+14 (**simulated**) |
| Target type | observed official statistics | observed (IMD) | observed (IMD) | physics simulation driven by observed weather |
| Split | tuning 1995–2003 / 2004–2007; expanding-window test 2008–2019 | rolling origin: tuning 1971–1980, test 1981–2025 (train on all prior years) | blocked: train 1991–2012 / validate 2013–2018 / test 2019–2025 | blocked: train 1981–2008 / validate 2009–2016 / test 2017–2025 |
| Candidates | RF, XGBoost, LightGBM, CatBoost | RF, XGBoost, LightGBM, CatBoost | RF, XGBoost, LightGBM, CatBoost | RF, XGBoost, LightGBM, MLP |
| Baselines | trend-only, ridge | climatology, "El Niño ⇒ drought" rule, ridge, perfect-ENSO diagnostic (not a forecast) | DOY climatology, 1st-order Markov chain (exact DP), logistic regression | persistence, FAO-56 run forward with climatological forcing |
| Selection | lowest pooled test RMSE of anomaly (expanding window) | lowest rolling-origin RMSE | highest **validation** PR-AUC (after isotonic calibration on validation) | lowest **validation** RMSE |
| Probabilities | residual SD by crop | Gaussian N(pred, σ), σ = RMSE of the model's own earlier forecasts | isotonic-calibrated | — |

**Why these targets:**
- **Model 1** uses a relative yield anomaly because the absolute yield is dominated by technology trends. The trend is fitted strictly on earlier years, so a row's target never uses its own or later years.
- **Model 2** uses the IMD departure convention, with deficient = ≤ −20%.
- **Model 3** uses the IMD rainy-day threshold. The ≥ 7-day threshold is the primary target because ≥ 10 is rare (7–17%).
- **Model 4** forecasts 14 days ahead because the simulator already *is* the current-state estimator. The useful ML task is predicting future water availability without knowing future rain, which is exactly the decision problem around sowing and irrigation.

**Model 4 caveat:** no field soil-moisture observations exist in open data for Vidarbha. The simulator is compared with MERRA-2 root-zone wetness (reanalysis) via daily anomaly correlation. This checks dynamics, not absolute values.

## 5. Leakage controls (implemented and tested)

1. **Model 3 target window.** The window is t+1..t+14. This is tested with synthetic sequences in which changing day t leaves the target unchanged.
2. **Future-perturbation test.** Overwriting all rain after t with 500 mm/day leaves every Model 3 feature at t unchanged (tested).
3. **No season-gap joins.** Rolling windows run on continuous calendar series. The 1 June windows are tested to equal the same year's 26 May – 1 June.
4. **Publication lags.** Climate indices carry an `available_from` date (Niño-3.4 and ONI: 10th of the next month; DMI: two months later; OMI: +2 days). Features use only values available by the issue date. This is tested (May Niño-3.4 is absent on 1 June).
5. **NASA POWER lag.** POWER weather is lagged 2 days in Model 3.
6. **Normals fitted per fold.** Climatologies, normals, Tier-A ENSO models and Markov parameters are fitted on training years only, inside each fold.
7. **Year-grouped splits.** All folds are grouped by year, so there is no within-year spatial leakage (inter-district JJAS correlation 0.66).
8. **Tuning stays in pre-test data.** Hyperparameters are tuned only on pre-test years or validation blocks. Model 3 tuning was extended once (round 2) because of a **validation** finding; round-1 results are archived in `models/model_03/round1_archive/`.
9. **Causal yield trend.** The Model 1 trend never sees the target year (tested).
10. **Model 4 inputs.** Future rainfall is excluded (the column is named `future_rain_14_NOT_A_FEATURE` and is not in the feature list). Only climatological expectations are used.
11. **Integration.** Analog scenarios exclude the season being planned. Observed weather is used only up to the day before the issue date.

## 6. Integration and decision layer (`integration/recommender.py`)

1. **Scenarios.** Every season 1981–2024 other than the target year is an analog. Days before the issue date carry the *observed* weather (IMD, or quantile-mapped POWER for 2026), so all scenarios share today's state.
2. **Model 2 weights.** w_k ∝ φ((dep_k − μ)/σ), where μ and σ come from Model 2's predictive distribution for the district.
3. **Model 3 importance re-weighting.** Analogs whose next-14-day window contains a ≥ 7-day dry run are scaled by P7/p₀, and the others by (1 − P7)/(1 − p₀).
4. **Crop outcomes.** For each crop and analog, the FAO-56 simulator runs with the farmer's soil class, irrigation and sowing period, and Model 1 predicts the climate-driven yield anomaly.
   - **Unexplained yield risk.** Each analog is expanded into 10 replicates carrying Model 1's *out-of-sample* residual vectors (2008–2019 expanding-window test), resampled **jointly across crops** for a district-year. This keeps the correlation of shocks such as pest years between crops, giving 440 scenarios in total.
   - **Yield** = exp(trend level + anomaly + residual). The trend level is the last-10-year DLD log-linear trend evaluated one year after the last observation, clamped to 0.8–1.25× the median of the last 5 yields.
   - **Net return** = yield × MSP − cost(A2+FL) × trend yield (PIB 2026-27).
   - **Farmer-facing yield** is the scenario-weighted *median* ("typical season") and the 10th percentile, because the mean of a log-normal-like spread exceeds the typical value.
5. **Model 4.** Relative available water now (simulated) and in 14 days (ML) for the leading crop.
6. **Optimisation.** Maximise (1 − λ) E_π[R] + λ ES₀.₂[R] (expected shortfall, Rockafellar & Uryasev 2000) as an exact LP (HiGHS) for every admissible subset of ≤ K crops. Constraints:
   - shares sum to 1;
   - **at least 2 crops (diversification constraint)**, each between 10% and 60% of the land;
   - at most K = 3 crops (2 for farms under 0.8 ha);
   - the previous-season crop is capped at 40% (expert soft rule);
   - crops must be grown locally: ≥ 5 valid DLD years and ≥ 1% of the district's area of the 8 Kharif crops over the last 10 DLD years;
   - no rainfed paddy on shallow soils.

   The best *single* crop is computed separately (caps 1.0), only as the reference for the diversification-benefit statement.

   λ is 0.7, 0.4 or 0.1 for cautious, balanced or return-seeking farmers. Shares are rounded to 5%.
7. **Summaries.**
   - Climate-risk class compares P(deficient) with the district's climatological frequency p₀: Low < p₀, Moderate < 2p₀, otherwise High.
   - Dry-spell class: P7 < 0.2 Low, < 0.4 Moderate, otherwise High.
   - Soil-water class: relative available water in 14 days < 0.3 Low, < 0.6 Moderate, otherwise Good.
   - *Overall climate stress* is the scenario-weighted probability that the chosen plan's season water stress exceeds the upper quartile of all analog seasons (0.25 = climatology).
8. **Outputs.** Allocation, alternative plan, best single crop, diversification benefit (change in worst-20% return), crop-wise suitability, explanation sentences, confidence, warnings and defaults used.

## 7. Explainability

- SHAP TreeExplainer values for the selected tree models (`training/explain_models.py`), plus native importances for all four candidates of each model (`feature_importance.csv`).
- Model 1 also has crop-wise mean SHAP contributions (`shap_by_crop.csv`).
- Plots are in `reports/figures/`.
- The farmer explanation is generated deterministically from the optimiser outputs (no language model).
