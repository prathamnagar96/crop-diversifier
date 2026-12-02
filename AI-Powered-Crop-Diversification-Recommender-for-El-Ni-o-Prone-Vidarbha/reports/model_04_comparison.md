# Model 4: Root-Zone Soil-Water Forecast (comparison of four approaches)

**Question:** how much of the root zone's available water will remain in **14 days**?
**Target:** relative available water `raw_frac(t+14) = 1 − Dr/TAW` for a given crop, soil class and irrigation mode.

**Data type (stated explicitly):** the target is **SIMULATED**. It comes from the FAO-56 water-balance simulator (`preprocessing/fao56_sim.py`, physics) driven by **observed** weather: IMD rainfall and NASA POWER Penman–Monteith ET0. Open field soil-moisture observations for Vidarbha were not found. The simulator is compared with MERRA-2 reanalysis root-zone wetness, which is *not* a field observation either.

**Corpus:** 11 districts × 1981–2025 × 8 crops × 4 farmer soil classes × 2 irrigation modes (none, protective). Issue days are every 7 days from sowing to the end of the season, giving **613,800 rows**.

**Inputs at t (no future rain):** current simulated state (raw_frac, Dr, TAW), soil (θ_FC, θ_WP, depth cap, curve number), crop stage (days after sowing, stage, Kc now and Kc at t+14 from the crop calendar), past 3/7/14/30-day rain, 7-day mean ET0, **climatological** expected rain and ET0 for the next 14 days (training years only), irrigation mode, DOY, crop and district.

**Code / artifacts:** `training/train_model_04.py`, `models/model_04/`.

## Validation protocol
- **Blocked by year:** train 1981–2008 (random subsample of 250,000 rows) | validate 2009–2016 (tuning on a 60,000-row sample; selection) | **test 2017–2025**.
- Splitting by whole years avoids the inflated scores that random splits of autocorrelated daily states would give.
- **Selection metric:** lowest validation RMSE.
- **MLP tuning history.** Round 1 used a fixed learning rate of 1e-3 and reached only persistence-level validation RMSE (0.225–0.231). A subset diagnostic showed the learning rate was the cause. Round 2 *added* a 3e-4 learning rate and stronger L2; selection was still made on validation (best 0.209). All tuning rows are in `tuning_results.csv`.

## Results
`nRMSE` = RMSE / target range. The target is bounded in [0, 1], so nRMSE equals RMSE here.

| Approach | Role | Val MAE | Val RMSE | Val R² | Test MAE | Test RMSE | Test R² | Test nRMSE | Train time (s) | Selected |
|---|---|---|---|---|---|---|---|---|---|---|
| Persistence (raw_frac(t+14) = raw_frac(t)) | baseline | 0.149 | 0.225 | 0.597 | 0.134 | 0.203 | 0.617 | 0.203 | 0 | |
| FAO-56 simulator + climatological rain/ET0 | **physics baseline (not ML)** | 0.120 | 0.203 | 0.674 | **0.101** | 0.172 | 0.725 | 0.172 | 2 | |
| Random Forest | candidate | 0.119 | 0.171 | 0.769 | 0.109 | 0.156 | 0.773 | 0.156 | 47 | |
| XGBoost | candidate | 0.119 | 0.170 | 0.771 | 0.110 | 0.158 | 0.768 | 0.158 | 28 | |
| **LightGBM** | candidate | **0.118** | **0.169** | **0.773** | 0.108 | **0.155** | **0.777** | 0.155 | 16 | **✔** |
| MLP (neural network) | candidate | 0.140 | 0.204 | 0.671 | 0.126 | 0.186 | 0.678 | 0.186 | 1,906 | |

**Test RMSE by group** (`validation_results.csv`):

| Group | FAO-56 + climatology | LightGBM | Persistence |
|---|---|---|---|
| Soil: deep black | 0.137 | **0.126** | 0.175 |
| Soil: medium black | 0.159 | **0.143** | 0.187 |
| Soil: red / lateritic | 0.151 | **0.139** | 0.181 |
| Soil: shallow | 0.226 | **0.200** | 0.257 |
| Irrigation: none | 0.171 | **0.161** | 0.206 |
| Irrigation: protective | 0.172 | **0.148** | 0.199 |
| Crop: soybean | 0.159 | **0.137** | 0.174 |
| Crop: cotton | 0.153 | **0.142** | 0.208 |
| Crop: pigeonpea | 0.160 | **0.143** | 0.199 |
| Crop: rice | 0.194 | **0.171** | 0.226 |
| District: best (Gondia) / worst (Washim) | 0.133 / 0.216 | **0.130 / 0.189** | 0.173 / 0.239 |

- LightGBM has the lowest RMSE in every soil class, irrigation mode and crop.
- By district, it is best in 10 of 11; Gadchiroli is the exception (0.133 vs physics 0.127).
- Errors are largest on **shallow soils** (small, fast-changing store) and in the **drier western districts** (Akola, Buldhana, Washim), where 14-day rain is most variable.

## Interpretation
1. **Tree ensembles beat the physics forecast.** Their test RMSE is 0.155–0.158 against 0.172, and R² is 0.77–0.78 against 0.73. They learn how the *recent* rain pattern, crop stage and season shift the expected 14-day outcome away from pure climatology.
2. **Physics still wins on MAE** (0.101 vs 0.108). In typical conditions the simulator with average weather is already very good, and the ML advantage comes from reducing large errors. This supports a **hybrid** use: the simulator estimates the current state, and the ML model forecasts ahead.
3. **The MLP underperformed** even after the learning-rate round (test R² 0.68, about the same as the physics baseline). The target is a clipped, piecewise-linear bucket process, which tree splits represent naturally. The MLP is reported as a genuine negative result and was **not** called a PINN: its loss contains no physics residual.
4. **Persistence is the weakest approach** (R² 0.62), so knowing the direction of soil-water change matters.

## Simulator check against MERRA-2 root-zone wetness (`simulator_vs_merra2.csv`)
- Daily Jun–Oct simulated relative water (soybean, district soil) vs MERRA-2 GWETROOT for 1981–2025: mean correlation **0.72** raw and **0.58** after removing the day-of-season climatology. Per district, the anomaly correlation ranges from 0.44 (Gadchiroli) to 0.69 (Buldhana).
- The two are independent model estimates with different depths and physics, so moderate agreement on *anomalies* supports the simulated dynamics. It **does not validate absolute soil-water values**.

## Limitations
- The targets are simulated. Their realism depends on the FAO-56 simplifications (uniform-depletion profile, CN-II runoff, fixed 80% initial depletion on 1 June, no ponding for rice, proxy pigeonpea parameters) and on the HWSD/Saxton–Rawls hydraulics. Those hydraulics give lower available water than HWSD's own class values, which likely over-states stress on deep Vertisols.
- Assured irrigation was excluded from the ML corpus. In that mode the forecast is trivially near field capacity.
- For live 2026 use, recent rain comes from quantile-mapped NASA POWER.
