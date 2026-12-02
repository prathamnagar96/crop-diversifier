# Explainability: Model 2 (selected: Random Forest at 1 June; CatBoost at 1 July)

**Method:** SHAP TreeExplainer on each final model, refitted on all 75 seasons. Code: `training/explain_models.py`.

**Outputs:**
- `models/model_02/{jun1,jul1}/shap_importance.csv`
- `feature_importance.csv` (all four candidates)
- Figures: `reports/figures/shap_model_02_jun1_*.png`, `shap_model_02_jul1_*.png`

## 1 June (pre-sowing): mean |SHAP|, % departure units
| Rank | Feature | Mean \|SHAP\| | Meaning |
|---|---|---|---|
| 1 | nino34_tend3 | 6.39 | Change in Niño-3.4 over the last 3 available months (ENSO developing vs decaying) |
| 2 | dmi_latest | 4.01 | Latest published Indian Ocean Dipole value |
| 3 | tierA_oni_jas | 2.47 | Tier-A *forecast* of monsoon-season ENSO (component B) |
| 4 | rain_mam_dep | 1.22 | Pre-monsoon (Mar–May) rain departure |
| 5 | prev_jjas_dep | 0.89 | Previous season's departure |
| 6 | oni_fma | 0.46 | Latest ONI season |
| 7 | nino34_latest | 0.34 | Latest monthly Niño-3.4 |

## 1 July (at sowing)
| Rank | Feature | Mean \|SHAP\| |
|---|---|---|
| 1 | rain_jun_dep (June rain departure, observed) | 4.82 |
| 2 | tierA_oni_jas | 3.43 |
| 3 | nino34_tend3 | 2.90 |
| 4 | dmi_latest | 2.01 |
| 5 | rain_mam_dep | 1.37 |
| 6 | oni_fma | 0.93 |
| 7 | prev_jjas_dep | 0.69 |

## Reading these explanations
- The model relies on **ENSO development** (tendency and the Tier-A forecast) and the **IOD** jointly, not on the ENSO level alone. This is consistent with ENSO being one driver among several, with the IOD able to offset it (Ashok et al. 2001).
- Once June rainfall is observed, it becomes the single strongest predictor. That is why the 1 July model has skill and the 1 June model does not.
- **Caveat on the 1 June model.** Its test skill is below climatology, so its SHAP values describe patterns it learned in training that did **not** generalise. They are reported for transparency, not as validated physical relationships.
- Latitude, longitude and the district normal carry almost no importance. The season-to-season signal is regional (shared by all districts), which matches the high inter-district correlation (0.66).

## What the farmer sees
One line with the chance of a deficient monsoon versus the usual chance, the latest Niño-3.4 anomaly, and a note that the seasonal outlook has limited skill.
