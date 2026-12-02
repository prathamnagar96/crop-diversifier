# Explainability: Model 4 (selected: LightGBM 14-day root-zone water forecast)

**Method:** SHAP TreeExplainer on 3,000 issue days sampled from the 2019–2021 test seasons (all crops, soils and irrigation modes). Code: `training/explain_models.py`.

**Outputs:**
- `models/model_04/shap_importance.csv`
- `feature_importance.csv` (native importances of RF, XGBoost and LightGBM)
- Figures: `reports/figures/shap_model_04_bar.png`, `shap_model_04_beeswarm.png`

## Most important variables (mean |SHAP|, fraction of available water)
| Rank | Feature | Mean \|SHAP\| | Meaning |
|---|---|---|---|
| 1 | raw_frac_t | 0.099 | Current relative available water (from the physics simulator) |
| 2 | clim_rain_next14 | 0.068 | Climatological rain expected over the next 14 days (training-years normal) |
| 3 | das | 0.051 | Days after sowing (crop development → water demand) |
| 4 | kc_t | 0.027 | Current crop coefficient |
| 5 | doy_cos | 0.024 | Season timing (monsoon vs post-monsoon) |
| 6 | kc_t14 | 0.023 | Crop coefficient 14 days ahead (known from the crop calendar) |
| 7 | taw | 0.018 | Total available water of the root zone (soil × rooting depth) |
| 8 | rain_sum_3 | 0.017 | Rain in the last 3 days |
| 9 | irrig | 0.016 | Irrigation mode |
| 10 | clim_et0_next14 | 0.014 | Expected evaporative demand over the next 14 days |

## Reading these explanations
- The model reproduces the physics of a bucket water balance: **current storage + expected inflow (rain) − expected demand (Kc × ET0), bounded by capacity (TAW)**. Every term in that balance appears among the top ten features. The model therefore behaves as a physically interpretable, learned correction to the climatology-driven physics forecast.
- **Crop stage terms** (das, Kc now and in 14 days) carry more weight than recent rain. Over two weeks, a crop's rising water demand at canopy closure is as predictable and as important as the weather.
- **Irrigation** has a clear positive effect on future available water, and the model learned it without being told the irrigation rule.

## What the farmer sees
"Soil water now: X% of capacity; in 14 days: Y% (Low / Moderate / Good)" for the leading crop of the recommended plan, on the farmer's soil type and irrigation mode.
