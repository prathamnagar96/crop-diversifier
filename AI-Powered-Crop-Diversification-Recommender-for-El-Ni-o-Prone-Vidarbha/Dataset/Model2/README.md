# Model 02: Macro Climate Anomaly Predictor (Pre-Sowing Engine)

### 1. Overview (What is this?)
A long-range climate model executed 1 to 3 months before the monsoon begins (March to May). It predicts whether the upcoming Kharif season will suffer from late onset, cumulative rainfall deficits, or extended dry spells.

### 2. Purpose in the Project (Why is it here?)
This model powers **Phase 1 (Pre-Sowing Strategic Planning)**. It produces the initial drought-risk probability that feeds into the crop diversification optimizer to determine the most resilient intercropping combination before seeds are bought and sowed.

### 3. Model Specifications
* **Model Type:** Binary Classification & Probabilistic Regression (XGBoost / LightGBM)
* **Features ($X$):** Trailing 6-month Oceanic Niño Index (ONI) anomalies, Indian Ocean Dipole (DMI) values, and rolling pre-monsoon temperature anomalies across Vidarbha coordinates.
* **Target ($\hat{y}$):** 
  1. $P(\text{Drought})$: Probability that Kharif rainfall is below normal.
  2. $P(\text{Break Spell})$: Probability of a >16-day dry spell occurring during July–August.

### 4. Inside the `dataset/` Subfolder
* **`extract_enso_iod.py`:** Merges monthly ONI anomalies with downloaded Dipole Mode Index (DMI) time-series and generates rolling 3-month/6-month gradient features.
* **`noaa_oni_1978_2023.csv`:** Raw historical 3-month running mean SST anomalies in the Niño 3.4 region.
* **`iod_dmi_monthly.csv`:** Historical monthly Indian Ocean Dipole values.
