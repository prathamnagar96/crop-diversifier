# Explainability: Model 3 (selected: XGBoost, Y7 dry-spell probability)

**Method:** SHAP TreeExplainer on a random sample of 4,000 district-days from 2013–2025 (validation and test years). The SHAP values are on the model's raw log-odds scale, before isotonic calibration. Code: `training/explain_models.py`.

**Outputs:**
- `models/model_03/shap_importance.csv`
- `feature_importance.csv` (all four candidates)
- Figures: `reports/figures/shap_model_03_bar.png`, `shap_model_03_beeswarm.png`

## Most important variables (mean |SHAP|, log-odds)
| Rank | Feature | Mean \|SHAP\| | Meaning |
|---|---|---|---|
| 1 | clim_prob | 0.864 | Climatological probability for this district and day of season (training years) |
| 2 | omi_omi_sin | 0.184 | MJO phase angle (sine component) |
| 3 | nino34_anom | 0.151 | Latest published Niño-3.4 anomaly |
| 4 | doy_sin | 0.077 | Seasonal cycle |
| 5 | tmin_7d | 0.075 | 7-day mean minimum temperature (cloudiness/moisture proxy) |
| 6 | omi_pc2 | 0.071 | MJO PC2 |
| 7 | omi_pc1 | 0.070 | MJO PC1 |
| 8 | rain_t | 0.070 | Rain on the issue day |
| 9 | omi_omi_cos | 0.063 | MJO phase angle (cosine component) |
| 10 | tmin_l2 | 0.053 | Minimum temperature 2 days earlier |

## Reading these explanations
- **The seasonal cycle dominates.** Dry spells are far more likely in early June and late September than in July–August, and the model's largest input is the climatology itself. This is why skill over climatology is modest.
- **The MJO is the leading dynamic predictor.** Four of the top ten features are OMI terms. This is consistent with monsoon research: the MJO and boreal-summer intraseasonal oscillation modulate active and break phases over central India. Adding the MJO index was justified by the data, not just by appearance.
- **ENSO matters at the 14-day horizon too.** A higher Niño-3.4 raises the dry-spell probability.
- **Recent rain and minimum temperature carry persistence information.** Warm nights indicate cloud cover and moist air.
- **Caution:** SHAP describes associations learned from 1991–2012, and the selected model's advantage over logistic regression was not confirmed on the 2019–2025 test years. These explanations describe the model, not validated causal effects.

## What the farmer sees
"Next 14 days: X% chance of a dry spell of 7+ days (usual Y%)", plus a Low/Moderate/High class. The 14-day probability also re-weights the climate scenarios used by the crop-allocation optimiser.
