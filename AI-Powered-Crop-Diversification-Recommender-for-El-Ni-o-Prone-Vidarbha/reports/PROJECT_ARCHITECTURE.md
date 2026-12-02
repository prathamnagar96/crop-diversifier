# PROJECT ARCHITECTURE
## AI-Powered Crop Diversification Recommender System for El Niño-Prone Regions of Vidarbha

**Version:** 1.0 (post-audit design, before model training) · **Date:** 2026-09-28
**Companion documents:** `dataset_audit.md` (evidence for every data decision), `data_sources.md` (provenance register)

> **Status of numbers in this document.** Every number here is either a data-audit statistic that can be reproduced with `preprocessing/audit_existing_data.py`, or an explicitly labelled design parameter or target. **No model has been trained, and no model performance is reported or implied.** Example outputs in §N use placeholders (`‹…›`), not results.

---

## Contents
A. Problem definition · B. Research questions · C. System architecture · D. Four-model architecture · E. Integration architecture · F. Dataset inventory · G. External dataset recommendations · H. Feature engineering · I. Target definitions · J. Validation strategy · K. Leakage prevention · L. Explainability · M. Farmer input design · N. Recommendation design · O. Known limitations · P. Implementation roadmap · Appendix: deviations from the original proposal

---

## A. Problem definition

Vidarbha (11 districts of eastern Maharashtra) is overwhelmingly rainfed. Its Kharif area has concentrated into two crops, soybean (35% of Kharif area in the 2010s, up from 0% before 1987) and cotton (28%) (`dataset_audit.md` §5.3). Monsoon rainfall varies by 18% (CV) from year to year. Long intra-seasonal dry spells are common: at district scale, a ≥ 7-day consecutive dry run starts within any given 14-day window 18–37% of the time, and the west (Akola, Buldhana, Amravati) is markedly more exposed than the east (Gondia, Bhandara, Gadchiroli).

El Niño raises the risk of a poor monsoon. In the audit period, 8 of 9 concurrent El Niño seasons had Vidarbha JJAS deficits worse than −10%, against 16% of other seasons. But El Niño is not a deterministic drought signal. Its state is also poorly known at sowing time: pre-monsoon ONI shows r ≈ 0 with Vidarbha JJAS rainfall. A strong El Niño is under way in 2026 (ONI JJA 2026 = +1.80), which makes the problem current.

**The decision problem.** Before or at sowing, a farmer must split a fixed land area among a few Kharif crops. The split should do well on average and avoid catastrophic loss in a bad season. This must be done under (i) uncertain seasonal climate, (ii) uncertain near-term dry spells around sowing and establishment, and (iii) farm-specific soil water capacity, irrigation and fertility.

**What the system does.** It takes inputs a farmer can actually provide (district, soil type, Soil Health Card N/P/K/pH, area, irrigation, previous crop, sowing period). It derives the technical climate and soil-water state internally. It then returns a **diversified crop allocation** that trades off expected return against downside risk, together with calibrated climate-risk probabilities and a plain-language explanation.

**What the system is not.** It is not a validated agronomic advisory service. It is a research prototype whose crop-response knowledge is learned from **district-level** statistics (§O).

---

## B. Research questions

**Main RQ.** Can an integrated system of seasonal-climate, sub-seasonal, soil-water and crop-response models, coupled through a shared scenario set and a risk-aware optimizer, produce Kharif allocations for Vidarbha that **reduce downside risk** (CVaR of relative return) compared with climate-blind and status-quo allocations, **without an unacceptable loss of expected return**, especially in El Niño seasons?

| Sub-RQ | Question | Evidence that will answer it |
|---|---|---|
| RQ1 (Model 2) | With information available on 1 June / 1 July, how much skill beyond climatology exists for district JJAS rainfall category and dry-spell frequency, once ENSO-state uncertainty is propagated? | Rolling-origin BSS / RPSS / reliability, 1951–2025 (if IMD extended) |
| RQ2 (Model 3) | Can recent weather + MJO + season state predict ≥ 7 / ≥ 10-day dry runs in the next 14 days better than DOY climatology and a Markov-chain baseline? | Year-blocked test BSS, PR-AUC, reliability |
| RQ3 (Model 4) | Does an ML surrogate reproduce FAO-56 stage-wise water stress closely enough (pre-set criterion, §D.4) to replace the simulator in scenario-scale optimisation? Do the simulated dynamics agree with independent satellite / reanalysis soil moisture? | Held-out-year/district fidelity; anomaly correlation vs ESA CCI and MERRA-2 |
| RQ4 (Model 1) | Do stage-specific water-stress and heat features explain district crop-yield anomalies better than seasonal totals, and do they rank crops correctly within a district-year? | LOYO / forward-chaining RMSE skill vs trend, within-year Spearman rank |
| RQ5 (Integration) | Does the climate-aware portfolio beat baselines in a 2000–2019 district hindcast? | Paired bootstrap over years on mean return, CVaR₁₀, worst-year loss |

**Falsifiable null (RQ5).** Under pre-sowing information only, the climate-aware optimizer gives no improvement in CVaR₁₀ over the climate-blind optimizer (B4 in §E.6). If this null is not rejected, that will be reported.

---

## C. System architecture

### C.1 Layers

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ 0  DATA LAYER  (immutable raw → reproducible processing → versioned tables)   │
│    Dataset/ (raw snapshot) · data/external/ (MANIFEST.csv) · data/processed/  │
├───────────────────────────────────────────────────────────────────────────────┤
│ 1  FEATURE LAYER  district_daily_weather · district_season_climate ·          │
│    climate_indices(with publication lags) · soil_params · crop_panel ·        │
│    crop_parameters.yaml (FAO-56 / ICAR, cited)                                │
├───────────────────────────────────────────────────────────────────────────────┤
│ 2  MODEL LAYER                                                                │
│    M2 Seasonal Climate Risk ──► Scenario Generator ◄── M3 Sub-seasonal Dry    │
│                                     │  (S weighted daily weather sequences)   │
│                                     ▼                                         │
│                     M4 Root-zone Soil-Water (FAO-56 core + ML surrogate)      │
│                                     │  (stage-wise stress per crop × scenario)│
│                                     ▼                                         │
│                     M1 Crop Yield-Response & Suitability                      │
│                                     │  (relative-yield distribution per crop) │
├─────────────────────────────────────┼─────────────────────────────────────────┤
│ 3  INTEGRATION LAYER                ▼                                         │
│    (a) Climate-Stress meta-model (stacked, calibrated)                        │
│    (b) Farm feasibility & agronomic constraints (pH, soil depth, irrigation,  │
│        rotation, sowing window)                                               │
│    (c) Risk-aware stochastic portfolio optimizer  max E[R] − λ·CVaRα          │
├───────────────────────────────────────────────────────────────────────────────┤
│ 4  EXPLANATION LAYER  SHAP · stress attribution · scenario contrasts ·        │
│    "why not X" · plain-language templates                                     │
├───────────────────────────────────────────────────────────────────────────────┤
│ 5  APPLICATION  Streamlit farmer UI  ·  technical/diagnostic view  ·  CLI     │
└───────────────────────────────────────────────────────────────────────────────┘
```

### C.2 Two operating modes (the decision timing is explicit)

| Mode | Issue time | Question answered | Models active |
|---|---|---|---|
| **Plan** | 1 June (pre-sowing) and 1 July (at-sowing update) | "How should I split my land this Kharif?" | M2 (full), M3 (first 14 days, only when issue date is within 14 days of planned sowing), M4, M1, integration |
| **Monitor** | Any day in season | "What is the dry-spell risk and soil-water status now?" | M3, M4 (current state from observed weather), M2 (rest-of-season update) |

The land allocation is fixed at sowing, so in-season information cannot change it. Monitor mode produces stress alerts and contingency advice (e.g. protective irrigation, delaying sowing), not re-allocation. This distinction is deliberate and stated in the UI.

### C.3 Causal chain (why the models are ordered this way)
Climate drivers (ENSO, IOD, MJO) → rainfall and weather (M2, M3) → root-zone water (M4) → crop yield (M1) → farm return → allocation. The original proposal ran M1 in parallel with the climate models. Here **M1 consumes M4's stress output**, because the audit showed seasonal rainfall totals explain yield anomalies only weakly (|r| ≤ 0.27, `dataset_audit.md` §5.3) and timing-specific water stress is the agronomically relevant driver.

---

## D. Four-model architecture

Each model card lists purpose, unit, inputs, target, methods (with baselines), validation, outputs and limitations. Metrics are defined in §J.

### D.1 Model 1 — Crop Yield-Response & Suitability Model (M1)

| Item | Specification |
|---|---|
| Purpose | Estimate, for each candidate crop, the distribution of **relative yield** under a given season (scenario), soil and irrigation setting. This gives crop-wise suitability scores and yield-risk, not a single label |
| Unit | District × Kharif year × crop. Primary panel: **11 districts × 1990–2019** (ICRISAT DLD unapportioned), about 2,170 valid rows across 8 crops |
| Candidate crops | Soybean, cotton, pigeonpea (tur), rice (paddy), kharif sorghum (jowar), minor pulses (moong/urad, DLD aggregate), maize, groundnut. Chosen from actual Vidarbha area shares |
| Target | `RY = yield / trend_yield`, where the trend is estimated per district-crop **from training years only** (robust linear / LOESS). Secondary: `shortfall = 1[RY < 0.7]` |
| Inputs | (i) M4 stage-wise water-stress indices (vegetative / flowering / grain-fill) for the crop's calendar; (ii) stage-wise rain totals, rainy days, max dry run, heavy-rain days (≥ 64.5 mm, IMD "heavy"); (iii) mean Tmax and days > 35 °C during flowering, VPD; (iv) onset date; (v) crop irrigated share (DLD); (vi) district soil (SoilGrids clay, AWC, pH); (vii) crop identity. **ENSO indices are deliberately excluded**, since ENSO acts on yield through weather and including it would double-count |
| Methods | B0 trend-only (RY = 1) · B1 elastic-net with crop interactions · B2 Random Forest · **M1 LightGBM/XGBoost pooled across crops** with monotone constraints (RY non-increasing in stress indices) and quantile objectives (P10/P50/P90) · optional multi-task MLP. Pooling across crops and districts is necessary given about 250–310 rows per crop |
| Farm-level layer (knowledge-based, **not learned**) | pH feasibility from FAO ECOCROP crop ranges; soil-depth / soil-type suitability from NBSS&LUP / CRIDA descriptions; N/P/K → fertility class (Soil Health Card rating scheme) → (a) fertilizer advisory, (b) fertilizer cost to reach target yield, **if** AICRP-STCR (soil-test crop-response) equations for Vidarbha crops can be sourced with citation. Otherwise N/P/K is used for advisory only. No invented yield-penalty coefficients |
| Validation | Leave-one-year-out grouped by year (all districts and crops of a year held out together); forward-chaining test on 2012–2019 kept untouched; nested inner CV for tuning |
| Output to integration | For each crop c and scenario s: RY quantiles → sampled RY_{c,s}; expected yield = RY × latest trend yield |
| Limitations | District averages, not farm plots (ecological fallacy). N/P/K effects cannot be learned from this data. Technology and variety changes are absorbed by the trend. "Minor pulses" is an aggregate |

**About the existing RandomForest / Kaggle baseline.** It is kept in `models/baselines/` as the *assigned baseline*. It is reported as a single-label classifier that cannot express yield risk or diversification. It is **not** evaluated as if it were Vidarbha-valid, because its training data has no Vidarbha provenance.

### D.2 Model 2 — Seasonal Climate Risk Model (two-tier, probabilistic)

The audit showed that concurrent ENSO matters (r ≈ −0.46) but is not observed at sowing time, and that persistence from May has weakened (r = 0.39 in 1981–2025). So the model separates **forecasting the ENSO state** from **mapping the ENSO state to local rainfall risk**, and carries the uncertainty through.

| Item | Tier A: ENSO/IOD state forecast | Tier B: district seasonal rainfall risk |
|---|---|---|
| Purpose | Predictive distribution of JAS ONI (and JAS DMI) at the issue date | Predictive distribution of district JJAS rainfall departure and derived risks, given Tier A's distribution |
| Unit | Year (1951–2025; 75 seasons) | District × year (11 × up to 75; about 11 × 46 with current local IMD data) |
| Inputs (≤ issue date, lag-aware) | Last 3 monthly Niño-3.4 anomalies, 3-month tendency, latest DMI, month of issue | Tier A samples of ENSO_JAS (Monte Carlo), latest DMI, May Tmax anomaly, district climatology; **at 1 July also** June rainfall departure and local onset date |
| Targets | ONI_JAS (continuous) | (1) JJAS % departure; (2) IMD category (deficient ≤ −20%, normal, excess ≥ +20%); (3) number of ≥ 10-day dry runs in JJAS; (4) Jul–Aug departure |
| Methods | Persistence, damped persistence, ridge → Gaussian predictive distribution with CV-estimated σ | Ordinal / binary logistic and quantile regression with partial pooling across districts (district intercepts, shared slopes) · GBM comparator (expected to overfit at this n, included to show that) · naive rule "El Niño ⇒ drought" as a straw-man |
| Operational option | If official IRI/CPC ENSO probabilities are available, they replace Tier A at inference. Hindcast validation always uses the reproducible statistical Tier A | — |
| Validation | Rolling-origin (train < Y, predict Y); LOYO with ±1-year buffer as secondary | same |
| Output | ENSO predictive samples | Per district: departure quantiles, P(deficient), P(≥ 1 long dry run), **risk class**, and **analog-year weights** for the scenario generator (§E.2) |

**Risk classes** (fixed before evaluation): with p₀ = climatological P(deficient) for the district, *Low* if P < p₀, *Moderate* if p₀ ≤ P < 2p₀, *High* if P ≥ 2p₀.

### D.3 Model 3 — Sub-seasonal Dry-Spell Model

| Item | Specification |
|---|---|
| Purpose | Probability of damaging dry spells in the next 14 days, at sowing (establishment risk, sowing-date advice) and in season (stress alerts) |
| Unit | District × issue day, 1 June – 30 September (1981–2025) |
| Targets | `Y7 = 1[max consecutive dry days (< 2.5 mm) in t+1..t+14 ≥ 7]` (district base rate 0.18–0.37); `Y10 = 1[... ≥ 10]` (0.07–0.17); `R14 = Σ rain t+1..t+14` (quantiles) |
| Inputs (all ≤ t) | Rain lags 1–7; rolling sums 3/7/14/30/60 d computed on the **continuous** daily series; current dry-run length; days since last ≥ 2.5 mm and ≥ 20 mm day; season-to-date departure and SPI-30 (climatology from training years only); NASA POWER Tmax, Tmin, RH, radiation, wind, VPD and their 3/7-day means and tendencies; MJO OMI PC1/PC2, amplitude, phase; latest available Niño-3.4; DOY (sin/cos); neighbouring districts' 7-day rain (spatial); district lat/lon |
| Methods | B0 DOY-district climatology · B1 first-order Markov-chain occurrence model (simulated spell probability, a strong statistical baseline) · B2 logistic regression · **M3 LightGBM/XGBoost** (Optuna tuning inside validation years) · optional GRU/TCN on 60-day sequences, kept only if it beats the GBM on validation. Monotone consistency P(Y10) ≤ P(Y7) is enforced; isotonic calibration on validation years |
| Validation | Year-blocked: train 1981–2008 · validate / calibrate 2009–2015 · **test 2016–2025, untouched**. Plus rolling-origin by year. Case studies: 2009, 2014, 2015, 2023 |
| Output | P(Y7), P(Y10), R14 quantiles; used to re-weight the first 14 days of scenarios (§E.2) and for Monitor-mode alerts |
| Limitations | Statistical nowcast only (no dynamical forecast input). Real-time IMD rainfall differs from the final grid. Using POWER precipitation operationally requires quantile mapping to IMD |

### D.4 Model 4 — Root-zone Soil-Water Model (physics core + ML surrogate)

This component keeps three things strictly separate:

| Component | Nature | Role |
|---|---|---|
| **4-P: FAO-56 water-balance simulator** | **Physics-based simulation** (deterministic, documented equations) | Authoritative daily root-zone depletion `Dr`, stress coefficient `Ks`, actual ET |
| **4-S: Season-stress surrogate** | **ML surrogate** (MLP; LightGBM comparator) trained on 4-P simulations | Fast mapping (soil, crop, sowing date, irrigation, season weather summary, initial water) → stage-wise stress indices, for scenario-scale optimisation and what-if analysis |
| **4-V: Reference data** | **Satellite retrieval** (ESA CCI SM, surface 2–5 cm) and **reanalysis** (MERRA-2 GWETROOT) | Validation of simulated *dynamics* (anomaly correlation). **These are not field observations.** No open in-situ root-zone data were found for Vidarbha |

**4-P specification.**
- ET0: FAO-56 Penman–Monteith from NASA POWER (Tmax, Tmin, dew point / RH, Rs, u₂, pressure). Hargreaves–Samani is used only where Rs is missing (1981–83) and is flagged.
- ETc = Kc·ET0 with FAO-56 Kc_ini/mid/end and stage lengths (Tables 11–12), and root growth Zr(t) from Zr_min to Zr_max. Where FAO-56 lacks a crop (e.g. pigeonpea), parameters come from cited ICAR / regional literature, recorded in `crop_parameters.yaml` with a `source` field. Missing values are flagged, never invented.
- TAW = 1000(θ_FC − θ_WP)·Zr; RAW = p·TAW; Ks = (TAW − Dr)/((1 − p)·TAW) when Dr > RAW.
- Runoff via SCS curve number (hydrologic group by soil class); deep percolation above FC.
- Soil: θ_FC, θ_WP from SoilGrids texture/SOC via Saxton & Rawls (2006). Depth class comes from the farmer's soil type.
- Irrigation: none / protective (refill to FC when Dr > RAW during flowering, capped at 2 events) / assured (refill whenever Dr > RAW).
- State **resets every season** (initial Dr from pre-monsoon water balance).
- Unit tests: mass balance closes to < 0.01 mm per day; ET0 falls in physically plausible ranges by month; θ stays within [θ_WP-evaporation floor, θ_sat].

**4-S surrogate.**
- Training set: 4-P runs over 11 districts × 1984–2025 × 8 crops × 6 sowing dates × 4–5 soil classes × 3 irrigation levels, about 10⁵–10⁶ seasons.
- Split by **year and district blocks**, never by random daily transitions (autocorrelated states would inflate scores).
- An optional physics-consistency penalty (water-balance residual) may be added to the loss. It is then described as a *physics-constrained MLP*. **It is not a PINN.**
- **Adoption rule (pre-registered):** 4-S replaces 4-P inside the optimizer only if held-out R² ≥ 0.95 for each stage-stress index and ≥ 10× speed-up. Otherwise the vectorised 4-P is used directly, and 4-S is reported as a negative result.

**Outputs:** current soil-water status (relative available water `1 − Dr/TAW`: *Good* > 0.6, *Moderate* 0.3–0.6, *Low* < 0.3, where *Low* indicates crop stress is likely) and stage-wise stress indices per crop × scenario for M1.

---

## E. Integration architecture

### E.1 Why not "concatenate four outputs and classify"
A classifier trained on concatenated model outputs has no valid target (there is no dataset of "correct" allocations). It also discards the **joint** behaviour of crops within the same season. Diversification only helps because crops respond differently to the same weather: for example, deep-rooted long-duration pigeonpea versus soybean, which is sensitive to dry spells at pod-filling. The integration therefore preserves that joint distribution explicitly, through shared scenarios.

### E.2 Scenario generator (couples M2 and M3 to M4 and M1)
1. Candidate scenarios are historical district seasons (daily IMD rain + POWER weather; 1981–2025 for full weather, possibly 1951+ for rain-only).
2. **M2 weighting:** each analog year *k* receives weight w_k ∝ p̂(ENSO_k, DMI_k | forecast), i.e. the Tier-A/B predictive density evaluated at that year's observed drivers. This is a conditional k-nearest-neighbour resampling approach (cf. Rajagopalan & Lall, 1999, *WRR* 35(10):3089). The effective sample size is reported and a floor enforced (e.g. ≥ 15) to avoid over-confident weighting.
3. **M3 conditioning** (Plan mode, when within 14 days of sowing): importance-reweight scenarios by the M3 likelihood of each scenario's first-14-day dry-run outcome.
4. S = 500 draws, fixed seed, reproducible.

### E.3 Crop outcome simulation
For each scenario s and feasible crop c:
- M4 computes stage stress for the farmer's soil / irrigation / sowing date.
- M1 turns that into an RY sample, which includes M1's predictive uncertainty through the quantile model.
- Yield = RY × district trend yield.
- Return R_{c,s} = yield × price − variable cost. Price: latest CACP MSP where one exists, otherwise the DLD farm-harvest-price trend. Cost: DES cost-of-cultivation data if sourced; otherwise the objective becomes **revenue** and the UI says so.

### E.4 Climate-Stress meta-model (learned stacking layer)
- Purpose: a calibrated **Overall Climate Stress** probability for the farmer summary, learned rather than hand-weighted.
- Target: a district-year Kharif production shock, i.e. area-weighted RY across major Kharif crops < 0.8 (DLD, 1990–2019).
- Inputs: **out-of-fold** hindcast outputs available at the given issue time: M2 P(deficient), M2 expected dry runs, M4 initial and expected stress, and (at sowing) M3 establishment risk.
- Model: L2-regularised logistic regression with monotone-sign checks. There are about 330 district-years, so a small model is appropriate.
- Validation: nested rolling-origin.

### E.5 Risk-aware portfolio optimizer
Decision: land fractions w ∈ ℝ^C.

```
maximise   Σ_s π_s Σ_c w_c R_{c,s}  −  λ · CVaR_α( −Σ_c w_c R_{c,s} )          (Rockafellar & Uryasev, 2000)
subject to Σ_c w_c = 1,  w_c ≥ 0
           w_c = 0 for infeasible crops (pH, soil depth, irrigation, sowing window)
           w_c ≤ u_c           (max share; default 0.6, user-adjustable)
           w_c ∈ {0} ∪ [ℓ, u_c] (min practical share ℓ, default 0.10)
           |{c : w_c > 0}| ≤ K  (K = 3 default; ≤ 4)
           rotation penalty from previous crop (soft, cited agronomic rules)
```
- CVaR is linear-programmable. The cardinality and semi-continuous constraints are handled by enumerating crop subsets (≤ 162 LPs for 8 crops, K ≤ 4), each solved with HiGHS (`scipy.optimize.linprog`).
- λ comes from the farmer's risk preference (Cautious / Balanced / Return-seeking); the default is set from irrigation status. α = 0.10.
- Outputs:
  - rounded allocation (5% steps or 0.25-acre units)
  - efficient frontier (λ sweep)
  - diversification benefit (CVaR gain vs best single crop)
  - allocation under a counterfactual "neutral ENSO" forecast, for the explanation

The percentages come only from this optimisation. **Nothing is hard-coded.**

### E.6 Integration validation: historical hindcast (2000–2019, 11 districts)
For each year Y, all models are retrained on data < Y. The system is run with information available on 1 June Y, and the recommended allocation is scored with **actual DLD yields of Y**.

Baselines:

| ID | Baseline |
|---|---|
| B1 | Status quo: the district's previous-year actual crop mix |
| B2 | Best single crop by expected return (monoculture) |
| B3 | Equal weights over feasible crops |
| B4 | **Climate-blind optimizer** (M2 = climatology, M3 off). This isolates the value of the climate models |
| B5 | Assigned Kaggle-RF baseline (single crop, 100%) |

Metrics: mean realised relative return, CVaR₁₀, worst-year loss, P(portfolio RY < 0.7), each reported separately for El Niño years. Significance is tested with a paired block-bootstrap over years. The caveats in §O apply (district averages, no price feedback).

**Genuine out-of-sample check:** once Kharif 2026 rainfall and yields become available, the frozen system's 1 June 2026 forecast, issued in a strong El Niño, is scored against them.

---

## F. Dataset inventory (decisions)

| Dataset | Decision | Used by |
|---|---|---|
| `rain/*.grd` IMD 0.25° (1978–2023) | **Retain**; extend to 1951 (1901)–2025 | M2, M3, M4, M1 features |
| `iod_dmi_monthly.csv` | **Retain** (verified = NOAA PSL); refresh monthly | M2 |
| `noaa_oni_1978_2023.csv` | **Replace** with CPC ONI + ERSSTv5 Niño-3.4 (fetched) | M2, M3 |
| `nasa_power_weather_vidarbha_1981_2023.csv` | **Replace** with an 11-district fetch incl. WS2M, T2MDEW, PS, GWETROOT | M4, M3, M1 |
| `master_crop_climate_vidarbha.csv` | **Regenerate** from raw (polygon means, 11 districts) | — |
| `macro_climate_train.csv` | **Discard targets**; rebuild from IMD | — |
| `subseasonal_downscaler_train.csv` | **Discard** (leakage) | — |
| `synthetic_soil_water_balance.csv` | **Discard** (invalid ET0, θ < PWP) | — |
| `vidarbha_soil_properties.csv` | **Replace** with SoilGrids + PTF | — |
| `baseline_crop_features.csv` | **Quarantine** as the assigned baseline only | B5 |
| ICRISAT DLD APY unapportioned (1990–2019, 11 districts) | **New: primary crop panel** | M1, E.4, E.6 |
| ICRISAT DLD APY apportioned (1966–2017, 8 parents) | New: long-run context / robustness | M1 (sensitivity) |
| DLD crop-wise irrigated area, farm harvest prices | New | M1, E.3 |
| MJO OMI (NOAA PSL) | New | M3 |
| geoBoundaries ADM2 (ODbL) | New | all spatial aggregation |
| SoilGrids 2.0 | New (currently unreachable; retry) | M4, M1 |
| ESA CCI SM, MERRA-2 GWETROOT | New (validation only) | M4-V |

**Geographic scope (decided from the data):** the **11 districts of Vidarbha** for all climate, soil-water and yield components. The only exception is long-run yield context (1966–1989), which is available solely for 8 parent districts.
**Temporal scope:** climate 1951–2025 (1978–2023 until the IMD extension is downloaded); daily weather 1981–present; yields 1990–2019.

---

## G. External dataset recommendations (priority order)

1. **IMD 0.25° rainfall 1951–1977 and 2024–2025** (ideally 1901–). This is the biggest single gain for M2 (46 → 75+ seasons) and adds recent test years for M3. The site was unreachable from this network, so download manually from another network if needed.
2. **NASA POWER, 11 districts, 1981–present, full variable set.** Required for a correct ET0 (wind).
3. **SoilGrids 2.0** (clay, sand, SOC, BD, pH; 0–100 cm; district polygon statistics). Needed to replace the hand-set soil table.
4. **geoBoundaries IND ADM2 geometry.** Replaces the single-cell sampling responsible for the Amravati 2009 artifact.
5. **ICAR-CRIDA District Agriculture Contingency Plans** (11 districts). Sowing windows, contingency crops and soil classes, extracted to a cited YAML.
6. **CACP MSP series; DES cost of cultivation (Maharashtra).** Turn the objective from yield into income.
7. **ESA CCI SM COMBINED (0.25°).** Independent dynamics check for M4.
8. **DES / UPAg APY 2020–2024.** Extends M1 and the hindcast beyond 2019.
9. **AICRP-STCR fertilizer prescription equations** (PDKV Akola, if published). A scientifically grounded route for farmer N/P/K to affect the optimisation.
10. **IRI ENSO forecast probabilities (archive 2002–).** Optional operational Tier-A replacement and comparison.

Full metadata (organisation, URL, coverage, licence, limitations) is in `data_sources.md`.

---

## H. Feature engineering plan

| Group | Features | Built from | Notes |
|---|---|---|---|
| Spatial aggregation | District area-weighted means of IMD cells (polygon fraction weights); QC flag where > 3 cells are below 40% of their climatology | IMD + geoBoundaries | Replaces nearest-cell sampling |
| Daily weather | Tmax, Tmin, RH, VPD, Rs, u₂, ET0 (PM), rain | POWER + IMD | Unit conversion and range QC |
| Rolling / lag (M3) | Lags 1–7; sums 3/7/14/30/60 d; dry-run length; days since ≥ 2.5 / ≥ 20 mm; 3/7-day means and tendencies | daily | Computed on the **continuous** calendar series; left-closed windows ending at t |
| Anomalies | Departure vs DOY climatology; SPI-30; season-to-date departure | daily | **Climatology fitted inside each training fold only** |
| Seasonal (M1, M2) | Onset date; stage-wise totals; rainy days; max dry run per stage; heavy-rain days; days > 35 °C in flowering; JJAS / Jul–Aug totals | daily + crop calendar | Stage windows from sowing date + FAO-56 stage lengths |
| Climate drivers | Niño-3.4 (last 3 months), tendency, ONI, DMI, OMI PC1/PC2 / amplitude / phase | CPC, PSL | **Joined by publication date, not by nominal month** (`availability.py`) |
| Soil | clay, sand, SOC, BD → θ_FC, θ_WP, TAW; depth class | SoilGrids + PTF + farmer input | |
| Physics-derived | Stage-wise mean (1 − Ks), days with Ks < 0.5, ETa/ETc | M4 | Model coupling M4 → M1 |
| Crop / management | Crop id, irrigated share, trend yield, sowing-date class | DLD, farmer | |
| Spatial neighbours | Mean 7-day rain of adjacent districts | IMD | Adjacency from geoBoundaries |

---

## I. Target-variable definitions

| Model | Target | Definition | Source |
|---|---|---|---|
| M1 | RY | Yield_{d,c,Y} / Trend_{d,c}(Y), trend fitted on training years only | DLD unapportioned |
| M1 | Shortfall | 1[RY < 0.7] | derived |
| M2-A | ONI_JAS | CPC ONI, JAS season | CPC |
| M2-B | Departure | 100 × (JJAS_{d,Y} / mean_{train}(JJAS_d) − 1) | IMD (district polygon) |
| M2-B | Category | IMD: deficient ≤ −20%, normal −19..+19%, excess ≥ +20% | IMD convention |
| M2-B | Long dry runs | Count of ≥ 10-day runs of < 2.5 mm days within JJAS | IMD |
| M3 | Y7 / Y10 | 1[max consecutive days with rain < 2.5 mm within **t+1..t+14** ≥ 7 / ≥ 10] | IMD |
| M3 | R14 | Σ rain over t+1..t+14 | IMD |
| M4-P | Dr, Ks | FAO-56 daily root-zone depletion and stress coefficient | physics simulation |
| M4-S | Stress indices | Stage means of (1 − Ks); ETa/ETc; days Ks < 0.5 | 4-P output |
| E.4 | Production shock | 1[area-weighted Kharif RY_{d,Y} < 0.8] | DLD |
| Onset (feature) | Local onset | Agronomic onset rule (cumulative rain threshold with false-onset check). The exact rule and its literature source are fixed in Phase 1 and recorded in `methodology.md` | IMD |

The < 2.5 mm dry-day threshold is IMD's rainy-day definition.

---

## J. Validation strategy

| Model | Split | Tuning | Metrics | Baselines to beat |
|---|---|---|---|---|
| M1 | LOYO grouped by year; **test 2012–2019 held out** | Inner grouped CV on training years | RMSE(RY), skill vs trend, within-district-year Spearman ρ of crop ranking, P10–P90 coverage, Brier(shortfall) | Trend-only, elastic net, RF |
| M2 | Rolling-origin (predict Y from < Y) | Nested inside each origin | BSS, RPSS (terciles), ROC-AUC, reliability diagram, CRPS; bootstrap CIs | Climatology, "El Niño ⇒ drought" rule |
| M3 | Year blocks: 1981–2008 / 2009–2015 / **2016–2025 test** | Optuna on validation block | BSS vs DOY climatology, ROC-AUC, PR-AUC, reliability, pinball loss (R14); by month and district | Climatology, Markov chain, logistic |
| M4-P | — (physics) | — | Mass-balance closure; ET0 plausibility; anomaly correlation with ESA CCI / MERRA-2 | — |
| M4-S | Year × district blocks | Validation block | R², MAE per stress index; speed-up | Adoption rule (§D.4) |
| E.4 | Nested rolling-origin | — | Brier, AUC, reliability | Climatological shock rate |
| System | Rolling hindcast 2000–2019 (§E.6) | — | Mean return, CVaR₁₀, worst-year, El Niño subset | B1–B5 |

General rules:
- Random shuffling is never used for any temporal target.
- All districts of a year go into the same fold, because they are spatially correlated and share the same monsoon.
- Test blocks are touched once, at the end.
- Every metric is reported with its baseline next to it.

---

## K. Leakage-prevention strategy

| # | Risk | Where it was found / could occur | Control |
|---|---|---|---|
| 1 | Target window overlaps features | Existing M3 file (t..t+13 with day-t features) | Target = t+1..t+14. Unit test asserts max(feature date) < min(target date) |
| 2 | Rolling windows across the season gap | Existing M3 file (Nov → Jun) | Rolling features only on the continuous calendar series |
| 3 | State carried across seasons | Existing M4 file | Simulator resets per season. Test: Kc = Kc_ini and Zr = Zr_min at sowing |
| 4 | Using indices before publication | ONI "AMJ" uses June; DMI lag ~1–2 months | `availability.py` joins each index by publication date with conservative lags (`data_sources.md`) |
| 5 | Full-period climatology / normalisation | Anomalies, SPI, scalers | Fitted inside each training fold only (sklearn pipelines) |
| 6 | Yield detrending with future years | M1 target | Trend fitted on training years only; expanding window in hindcast |
| 7 | Spatial leakage within a year | All models | Year-grouped folds |
| 8 | Random split of autocorrelated transitions | M4-S | Year × district block splits |
| 9 | Stacking on in-sample predictions | E.4 meta-model | Out-of-fold predictions only |
| 10 | Tuning on test data | All | Nested CV; frozen test blocks; a single final evaluation logged with git hash |
| 11 | Analog scenarios containing the target year | E.2 hindcast | Analog pool = years < Y (and ≠ Y) |
| 12 | Data revisions (final vs real-time vintage) | ONI/ERSST, IMD final grid | Cannot be fully removed. Documented as a limitation. Real-time IMD used for the 2026 out-of-sample test |
| 13 | Imputation using future values | POWER radiation 1981–83 | Same-day Hargreaves from temperature only; rows flagged |
| 14 | Concurrent ENSO used as a pre-season predictor | M2 | Only Tier-A *predicted* ENSO is used at inference and in hindcasts |

These controls will be implemented as automated tests in `tests/test_leakage.py`, not only as documentation.

---

## L. Explainability strategy

| Level | Technique | Audience |
|---|---|---|
| M1 | SHAP TreeExplainer (global beeswarm; per-prediction waterfall); partial dependence of RY on stage stress; crop-wise contribution tables | Report |
| M2 | Standardised coefficients; conditional distribution plots (rain departure by ENSO state); reliability diagrams; ENSO-uncertainty decomposition (how much risk comes from the ENSO forecast spread) | Report + UI chart |
| M3 | SHAP; case-study timelines (2009, 2014, 2015, 2023) showing predicted probability vs observed spells; MJO-phase composites | Report |
| M4 | Transparent physics: daily water-balance components plot (rain, ETc, runoff, drainage, Dr vs RAW); surrogate SHAP / sensitivity | Report + UI |
| Integration | Return/risk decomposition per crop; binding constraints ("why not cotton: sowing window closed"); allocation under neutral-ENSO counterfactual; efficient frontier; stress attribution (climate vs soil vs irrigation) | Report + UI |
| Farmer | 3–5 plain-language sentences generated deterministically from the top drivers and binding constraints (templates, no LLM), with uncertainty stated as "x in 10 seasons like this" | UI |

SHAP is limited to tree models and the surrogate, where it is computationally cheap. Kernel SHAP on the full pipeline is not planned.

---

## M. Farmer input design

| Input | Widget | Units / options | Validation | If unknown | Used by |
|---|---|---|---|---|---|
| District | Dropdown | 11 Vidarbha districts | required | — | All models (climate, soil priors, trend yields) |
| Soil type | Picture-guided choice | Deep black (> 90 cm) · Medium black (45–90 cm) · Shallow / gravelly (< 45 cm) · Red / lateritic (east Vidarbha) · Not sure | required | District dominant class | M4 depth / TAW, M1 feasibility |
| N, P, K | Numeric | kg ha⁻¹ as on the Soil Health Card. P as P or P₂O₅ and K as K or K₂O, with conversions P₂O₅ = 2.29 P and K₂O = 1.205 K | Plausible-range check; warn on outliers | District median (flagged in output) | Fertility class → advisory / STCR cost |
| pH | Numeric | 4.0–10.0 | range | District SoilGrids pH (flagged) | Crop feasibility (ECOCROP) |
| EC (optional) | Numeric | dS m⁻¹ | range | — | Salinity warning (Purna valley) |
| Land area | Numeric + unit | acre / ha | > 0 | — | Output in farmer units |
| Irrigation | Choice | None (rainfed) · Protective (1–2 irrigations: well / farm pond) · Assured | required | Rainfed | M4 irrigation scenario, λ default |
| Previous Kharif crop | Dropdown | 8 crops + other / fallow | — | skip | Rotation penalty |
| Planned sowing | Choice | Early (15–30 Jun) · Normal (1–15 Jul) · Late (16–31 Jul) · "When the monsoon arrives" | — | Normal | M4 calendar, feasibility, M3 window |
| Risk preference (optional) | Choice | Cautious · Balanced · Return-seeking | — | From irrigation | λ |

The system derives **internally**, and never asks for: ONI, DMI, MJO, ET0, radiation, humidity, rainfall anomalies, soil hydraulic constants and trend yields. Inputs that fall back to district defaults are listed in the output ("based on district average pH because none was entered").

Soil Health Card fertility thresholds (low / medium / high) will be taken from the published SHC rating scheme and cited. The commonly used Indian ratings (e.g. available N < 280 kg ha⁻¹ = low) will be checked against that source before use.

---

## N. Final recommendation design

### N.1 Output object (API / JSON, abbreviated)
```json
{
  "issue": {"mode": "plan", "issue_date": "‹YYYY-06-01›", "district": "‹›", "model_versions": {"m1": "‹hash›", "...": "..."}},
  "allocation": [{"crop": "‹›", "share": ‹0–1›, "area": ‹acre›, "expected_relative_yield": ‹›, "p10_yield": ‹›}],
  "risk": {
    "seasonal_climate": {"p_deficient": ‹›, "climatology": ‹›, "class": "Low|Moderate|High"},
    "dry_spell_14d": {"p_ge7": ‹›, "p_ge10": ‹›, "valid_for": "‹dates›"},
    "soil_water": {"relative_available_water": ‹›, "class": "Good|Moderate|Low"},
    "overall_climate_stress": {"probability": ‹›, "class": "‹›"}
  },
  "crop_suitability": [{"crop": "‹›", "score": ‹›, "feasible": true, "limiting_factor": "‹›"}],
  "portfolio": {"expected_return": ‹›, "cvar10": ‹›, "diversification_benefit_vs_best_single": ‹›, "lambda": ‹›},
  "explanation": {"farmer_text": ["‹›"], "drivers": ["‹›"], "binding_constraints": ["‹›"], "neutral_enso_allocation": ["‹›"]},
  "warnings": ["‹›"],
  "defaults_used": ["‹›"]
}
```

### N.2 Farmer view (layout; values are placeholders)
```
Recommended Kharif plan — ‹District›, ‹area› acres, ‹soil›, ‹irrigation›

  ‹Crop A›   ‹xx›%  (‹a› acres)      Expected yield ‹normal/below normal›; bad-year yield ‹…›
  ‹Crop B›   ‹xx›%  (‹b› acres)
  ‹Crop C›   ‹xx›%  (‹c› acres)

  Seasonal rainfall risk:   ‹Moderate›   (‹x› in 10 seasons like this are deficient; usual ‹y› in 10)
  Dry spell, next 14 days:  ‹xx›%        (≥ 7 dry days in a row)
  Soil water now:           ‹Moderate›
  Overall climate stress:   ‹Moderate›

  Why: ‹template sentences from top drivers›
  Why not ‹Crop D›: ‹binding constraint or dominated risk›
  Fertilizer note: ‹from soil-test class›
  ⚠ Limitations: district-level model; not a substitute for KVK / agriculture-department advice; ‹defaults used›
```

### N.3 Guarantees
- Shares sum to 100%, and each comes from the optimizer run logged with its inputs, seed and model versions.
- Every risk figure is a calibrated probability with its climatological reference.
- If the models disagree strongly, or the effective scenario count is too low, the system says so rather than giving a confident plan.

---

## O. Known limitations

1. **Scale mismatch:** crop response is learned from district-average yields, not farm trials. Farm-specific factors (N/P/K, variety, management) are handled by rules and advisory, not by learned effects.
2. **Small samples:** seasonal climate has 46 seasons locally, and 75–125 once extended. The yield panel has about 250–310 district-years per crop. Expected skill is modest, and confidence intervals will be wide.
3. **Predictability limits:** pre-monsoon ENSO observations carry about zero linear skill for Vidarbha rainfall (spring barrier), and ENSO persistence has weakened recently (r = 0.39). Seasonal risk shifts are probabilistic nudges, not forecasts of outcomes. ENSO–monsoon relationships are non-stationary (Kumar, Rajagopalan & Cane, 1999, *Science* 284:2156).
4. **Observation products:** IMD gridded rainfall has station-density artifacts (2009, 2011, …). NASA POWER is coarse reanalysis. ESA CCI (surface layer) and MERRA-2 (model) are **not** field soil-moisture observations. No open in-situ root-zone data for Vidarbha were identified.
5. **Data vintage:** final (revised) index and rainfall values are used for training, but real-time values are what would be available operationally.
6. **Coverage gaps:** DLD yields end in 2019; Maharashtra irrigated-area totals are missing after 2002; cotton farm-harvest prices are missing after 1973; "minor pulses" is aggregated.
7. **Not modelled:** pests and diseases (e.g. pink bollworm, yellow mosaic), excess-rain damage beyond simple features, market price risk and price feedback, labour and input constraints, intercropping systems (e.g. soybean + tur), and rabi follow-on crops.
8. **Agronomic rules** (rotation, sowing windows, feasibility) come from cited expert documents and are not learned. They should be reviewed by agronomists (e.g. Dr. PDKV Akola, KVKs).
9. **Access risk:** IMD and ISRIC servers were unreachable from the development network during the audit.
10. **No production claim:** this is a research prototype. It must not be presented as a validated advisory for real planting decisions.

---

## P. Implementation roadmap

Phase ordering follows data dependencies (M4 before M1, because M1 consumes M4). **Acceptance criteria** define "done". The **demo checkpoint** marks the 60–80% scope for the mentor review.

| Phase | Deliverables | Acceptance criteria |
|---|---|---|
| **0 Audit & architecture** ✅ | `dataset_audit.md`, `data_sources.md`, this document, `fetch_external.py`, `audit_existing_data.py`, `config.py`, raw manifest | Reproducible; all findings backed by script output |
| **1 Data pipeline** | `preprocessing/`: IMD reader + polygon aggregation; POWER fetch (11 districts); SoilGrids + PTF; DLD tidy panel; `availability.py`; processed Parquet tables; `tests/test_data.py` | Row counts and date ranges asserted; unit / range QC passes; no manual edits |
| **2 M4 physics + surrogate** | `models/model_04_soil/`: FAO-56 simulator, `crop_parameters.yaml` (cited), simulation corpus, MLP / LightGBM surrogate, ESA CCI / MERRA-2 comparison | Mass balance < 0.01 mm/day; plausible ET0; surrogate adoption rule evaluated |
| **3 M3 dry-spell** | Feature builder, baselines (climatology, Markov, logistic), GBM, calibration, test report | Leakage tests pass; test-block metrics vs baselines reported (whatever they are) |
| **4 M2 seasonal** | Tier A, Tier B, analog weighting, rolling-origin evaluation | BSS / RPSS / reliability with CIs vs climatology and the naive rule |
| **5 M1 yield response** | Panel with M4 stress features, baselines, GBM + quantiles, SHAP | LOYO + held-out 2012–2019 vs trend; crop-ranking ρ |
| **— Demo checkpoint (≈ 60–80%)** | Phases 1–5 complete, plus a minimal integration (scenario generator + CVaR optimizer) and a Streamlit app running end-to-end for any district | A farmer input produces a non-hard-coded allocation with all four risk panels and an explanation |
| **6 Integration (full)** | Meta-model (E.4), constraints from CRIDA plans, efficient frontier, hindcast backtest 2000–2019 | Baselines B1–B5 compared with paired bootstrap |
| **7 Explainability & app polish** | SHAP reports, farmer text templates, technical view, `model_evaluation.md`, `methodology.md` | Every UI number is traceable to a logged run |
| **8 Out-of-sample 2026** | Score the frozen system's 1 June 2026 forecast once Kharif 2026 data arrive | Reported regardless of outcome |

**Environment.**
- Python 3.14 (installed). numpy / pandas / scikit-learn / scipy are present.
- The pip index lists xgboost 3.4.1, lightgbm 4.7.0, shap 0.52.0 and torch 2.14.0 for this Python.
- Geospatial stack: shapely + a GeoJSON reader. Install is to be verified in Phase 1, with fallback to pure-numpy point-in-polygon masking.
- See `requirements.txt`.

---

## Appendix: deviations from the original proposal, and why

| Original | Revised | Reason (evidence) |
|---|---|---|
| M1 = Random Forest crop classifier on Kaggle N/P/K data | M1 = yield-response model on the real Vidarbha district panel (DLD), with a knowledge-based farm layer | Kaggle data lack provenance and Vidarbha relevance (audit §1.1). DLD provides real outcomes for 11 districts |
| M2 predicts drought from pre-monsoon ONI/DMI | Two-tier: forecast the ENSO state, then the conditional district risk, with uncertainty propagated | Pre-monsoon ONI r ≈ −0.01. Concurrent r ≈ −0.46. Persistence has weakened (audit §5.1) |
| M2 target `drought_label` / `dry_spell_risk_target` | IMD-category departure and dry-run counts from IMD grids | The existing labels are inconsistent and derived from each other (audit §2.3) |
| M3 "downscaler", target t..t+13, count ≥ 10, Jun–Nov | Dry-spell nowcast, t+1..t+14, consecutive ≥ 7 and ≥ 10, JJAS, MJO added | Leakage and seasonality artefacts (audit §3.2) |
| M4 "Physics-Informed MLP" on synthetic data | FAO-56 physics simulator + ML surrogate with a pre-registered adoption rule + satellite/reanalysis validation | Existing ET0 invalid; θ < PWP 79% of the time; "PINN" was a mislabel (audit §4.1) |
| 3 districts, presented as Vidarbha | 11 districts | IMD, POWER, SoilGrids and the DLD unapportioned panel all support 11 |
| Models in parallel, combined at the end | Causal chain M2/M3 → scenarios → M4 → M1 → optimizer | Diversification value depends on crops' joint response to the same weather |
| (implicit) fixed crop percentages | CVaR portfolio optimisation with feasibility constraints | The requirement is non-hard-coded, risk-aware allocation |

---

## Addendum: changes made during Phase 1 implementation (2026-09-28)

| Design item (v1.0) | As implemented | Why |
|---|---|---|
| SoilGrids 2.0 + Saxton–Rawls | **FAO/IIASA HWSD v2.0** + Saxton–Rawls | ISRIC servers unreachable. HWSD is an authoritative FAO/IIASA/ISRIC compilation |
| ESA CCI soil moisture for M4 validation | **MERRA-2 GWETROOT** (reanalysis, via NASA POWER) | ESA CCI needs thousands of global daily files. Deferred |
| M1 primary panel: DLD 1990–2019 | Same; causal trend requires ≥ 5 prior years, so **modelled rows are 1995–2019** (1,466) | Target never uses the target year |
| M2 candidates: logistic/quantile + GBM | Brief required **RF, XGBoost, LightGBM, CatBoost**; ridge, climatology, "El Niño ⇒ drought" rule and a perfect-ENSO diagnostic kept as references | Brief requirement; comparison documented |
| M3 optional GRU/TCN | Not trained | Evidence showed over-fitting of tree models and logistic regression as best; more capacity not justified |
| M4-S "season-stress surrogate" | **M4 = 14-day-ahead root-zone water forecast** (target simulated by FAO-56 on observed weather). Physics with climatological forcing and persistence are baselines | Emulating a simulator the system can already run cheaply is not an ML problem worth solving; forecasting future water without knowing future rain is |
| E.4 learned climate-stress meta-model | **Scenario-based overall climate stress** (weighted probability that the plan's season stress exceeds the analog upper quartile) | A learned meta-model on ~330 district-years with out-of-fold inputs from all models was not feasible within Phase 1. Planned for Phase 2 |
| E.6 hindcast backtest 2000–2019 vs B1–B5 | **Not yet implemented** | Needs rolling re-training of all models per year. Planned for Phase 2 |
| Operational rainfall | IMD to 2025; **2026 via NASA POWER quantile-mapped to IMD** (held-out monthly r = 0.90, daily r = 0.54; under-counts dry days) | IMD 2026 grid not yet published |
| Economics | CACP **MSP 2026-27 and projected A2+FL cost** (PIB) | DLD harvest prices lack soybean and Maharashtra cotton |
