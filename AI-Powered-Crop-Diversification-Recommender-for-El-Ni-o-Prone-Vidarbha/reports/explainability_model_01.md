# Explainability: Model 1 (selected: XGBoost yield-anomaly model)

**Method:** SHAP TreeExplainer (exact for tree ensembles), applied to the final model refitted on 1995–2019 over all 1,466 rows. Code: `training/explain_models.py`.

**Outputs:**
- `models/model_01/shap_importance.csv` (mean |SHAP|)
- `models/model_01/shap_by_crop.csv` (mean SHAP of the top features by crop)
- `models/model_01/feature_importance.csv` (native gain/split importances of all four candidates)
- Figures: `reports/figures/shap_model_01_bar.png`, `shap_model_01_beeswarm.png`

## Most important variables (mean |SHAP|, in log-yield units)
| Rank | Feature | Mean \|SHAP\| | Direction in the beeswarm plot |
|---|---|---|---|
| 1 | trend_prior (log trend-yield level) | 0.110 | High trend level → negative anomaly (partial reversion of steep recent trends) |
| 2 | rain_jjas_dep (monsoon departure from the 1981–94 normal) | 0.106 | Wetter than normal → higher yield |
| 3 | rain_veg (rain in the vegetative stage) | 0.076 | Very high vegetative rain → lower yield (consistent with waterlogging on Vertisols) |
| 4 | maxdry_mid (longest dry run in the mid/flowering stage) | 0.034 | **Counter-intuitive:** longer runs go with slightly higher predictions (see caution below) |
| 5 | y_anom_lag1 (previous year's anomaly) | 0.034 | Mild persistence |
| 6 | maxdry_veg (longest dry run, vegetative stage) | 0.032 | Longer dry runs → lower yield |
| 7 | rs_mid (radiation in the mid stage) | 0.029 | More sunshine → slightly higher yield |
| 8 | rain_late | 0.026 | Heavy late rain → lower yield (harvest-time damage) |
| 9 | tmax_mid | 0.026 | Mixed |
| 10 | crop indicator (minor pulses) | 0.025 | Crop-specific offset |

## Crop-wise contributions (mean SHAP by crop, `shap_by_crop.csv`)
- **Soybean:** vegetative-stage rain contributes positively on average (+0.077) and mid-season dry runs negatively (−0.025). Soybean is the crop most sensitive to intra-seasonal rainfall distribution.
- **Cotton and pigeonpea:** vegetative rain contributes negatively (−0.050 and −0.046). This is consistent with waterlogging sensitivity of long-duration crops early in the season.
- **Minor pulses:** late-season rain contributes negatively (−0.029), consistent with harvest-time rain damage to short-duration pulses.

## Cautions
1. **SHAP explains the model, not causation.** The positive association of mid-season dry runs is most plausibly confounded: the wettest seasons (with no long dry run) include waterlogging and pest years that depress yields. It must not be read as "dry spells help crops".
2. **Stress indices rank low.** The FAO-56 stress indices (stress_mid, stress_late, eta_etc) rank below the raw rainfall features. They are computed with *district-average* soil and a *rule-based* sowing date, both of which blur farm-level stress. This is a known limitation of learning from district statistics.
3. **Modest skill.** The explanations describe a model with modest out-of-sample skill (anomaly R² ≈ 0.13) and should be presented with that context.

## What the farmer sees
The integration layer turns Model 1's predictions under each weighted climate scenario into:
- expected yield as a % of the recent district trend, and
- the net return in the worst 20% of scenarios,

for each recommended crop (see `integration/recommender.py`, function `explain`).
