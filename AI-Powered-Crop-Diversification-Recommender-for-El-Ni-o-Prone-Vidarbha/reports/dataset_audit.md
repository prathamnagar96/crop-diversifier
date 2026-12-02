# Dataset Audit — Existing Project Files

**Audit date:** 2026-09-28
**Reproduce:** `python preprocessing/fetch_external.py && python preprocessing/audit_existing_data.py`
**Machine-readable results:** `reports/audit_outputs/audit_summary.json`, `data/raw/MANIFEST_snapshot.csv` (SHA-256 of all 59 original files)

All numbers below come from those scripts. No file in `Dataset/` was modified; it is treated as an immutable raw snapshot.

---

## 0. Summary verdict

| # | File | Rows × cols | Verdict | Main reason |
|---|------|-------------|---------|-------------|
| 1 | `Model1/baseline_crop_features.csv` | 2200 × 8 | **Do not use for the system.** Keep only as a labelled "assigned baseline" | This is the widely circulated Kaggle "Crop Recommendation" dataset: 22 crops × exactly 100 rows, including coffee, apple and coconut. It has no district, year or provenance. |
| 2 | `Model1/master_crop_climate_vidarbha.csv` | 129 × 11 | **Replace** (regenerate from raw) | Contains **no crop data** despite its name. Covers 3 districts and uses one IMD grid cell per district (Amravati 2009 = 116 mm JJAS is a cell artifact). Its `date` column is the mean of YYYYMMDD integers, and 9 radiation values are −999. |
| 3 | `Model2/noaa_oni_1978_2023.csv` | 552 × 5 | **Replace** with current CPC file | 514 of 552 values differ from the current NOAA CPC ONI (max 0.29 °C), probably an older ERSST vintage. `ENSO_Phase` is a single-season ±0.5 threshold, not NOAA's 5-consecutive-season definition. The file ends in 2023. |
| 4 | `Model2/iod_dmi_monthly.csv` | 1877 × 3 | **Retain** (provenance verified) | Matches NOAA PSL HadISST1.1 DMI exactly, 1870-01 to 2026-05. |
| 5 | `Model2/macro_climate_train.csv` | 46 × 8 | **Discard targets**; rebuild | `drought_label` has undocumented origin and disagrees with regional rainfall. `dry_spell_risk_target` is a deterministic relabel of `drought_label` (0.25/0.82). Only pre-monsoon predictors are included, and these have ~zero skill (§5). |
| 6 | `Model3/nasa_power_weather_vidarbha_1981_2023.csv` | 47115 × 6 | **Replace** (re-fetch for 11 districts + wind) | Clean, with no gaps, but only 3 districts. It lacks wind speed, which FAO-56 Penman–Monteith needs. Radiation is −999 for 1981–83 (3,285 rows). |
| 7 | `Model3/subseasonal_downscaler_train.csv` | 23607 × 16 | **Discard**; rebuild | **Target leakage** (day *t* is in both features and target), rolling windows bridge 30 Nov → 1 Jun, Oct–Nov dominate the target, and pre-1984 radiation is imputed without documentation. |
| 8 | `Model3/rain/*.grd` (46 files, 1.1 GB) | 1978–2023 | **Retain — the most valuable existing asset** | IMD 0.25° gridded daily rainfall (format verified). Covers all 280 Vidarbha cells, so it supports all 11 districts. |
| 9 | `Model4/synthetic_soil_water_balance.csv` | 23604 × 12 | **Discard**; regenerate with a correct FAO-56 simulator | ET0 is physically implausible (mean 13.9 mm/day, max 29.6). 78.6% of states are below the wilting point. The soil state, Kc and root depth carry across the 6-month off-season gap. |
| 10 | `Model4/vidarbha_soil_properties.csv` | 3 × 8 | **Replace** | 3 hand-rounded rows; the claimed SoilGrids/NBSS&LUP query is not reproducible. |

**Also noted:** the READMEs refer to scripts (`extract_baseline_data.py`, `extract_enso_iod.py`, `extract_soil_water_balance.py`) that are not in the project. `Model3/README.md` is a copy of `Model4/README.md`, so the Model 3 folder has no documentation of its own. The Model 4 README calls an ordinary MLP "Physics-Informed". It is not a PINN, because no physics residual appears in its loss.

---

## 1. Model 1 files

### 1.1 `baseline_crop_features.csv`
- 2200 rows, 8 columns (N, P, K, temperature, humidity, ph, rainfall, label). No missing values and no duplicates.
- 22 classes with **exactly 100 rows each**. The labels include coffee, apple, coconut, grapes, jute, papaya, pomegranate, orange, mango, banana, watermelon, muskmelon, lentil, kidneybeans and mothbeans. Most of these are not Kharif crops of Vidarbha. Soybean, the dominant Vidarbha crop (35% of Kharif area in the 2010s), is **absent**.
- There is no district, year, season or source column. The `rainfall` range is 20–299 with unclear units and aggregation period. The perfectly balanced classes and smooth per-class distributions suggest the rows were generated or augmented, not observed.
- **Consequence:** a classifier trained on it learns "which of 22 crops has N/P/K/rain values like these" in an unknown population. It cannot be validated against any Vidarbha outcome.
- **Decision:** move it to `models/baselines/` as the *assigned baseline*, documented as such. It is excluded from the integrated system.

### 1.2 `master_crop_climate_vidarbha.csv`
- 129 rows = 3 districts (Akola, Amravati, Nagpur) × 43 years (1981–2023).
- **It contains no crop variables**, despite the file name.
- `date` holds values such as `19810668.32`, the arithmetic mean of YYYYMMDD integers, which has no meaning.
- `allsky_sfc_sw_dwn` is −999 for 9 rows (1981–83). These were averaged into the annual mean without masking.
- Rainfall is taken from **one IMD cell per district**. Amravati 2009 has JJAS = 116 mm, but its 3 × 3 neighbourhood ranges from 104 to 537 mm. In 2009, 12 Vidarbha cells were below 40% of their own climatology, which points to low station density in the gridding. District-polygon averaging reduces this sensitivity.

## 2. Model 2 files

### 2.1 `noaa_oni_1978_2023.csv`
- Complete, with 12 seasons × 46 years.
- Compared with the current NOAA CPC `oni.ascii.txt`, **514 of 552 values differ (max |Δ| = 0.29)**. CPC recomputes ONI with ERSSTv5 and centred 30-year base periods, so this file is an older or independently computed version.
- `ENSO_Phase` equals a single-season ±0.5 threshold. NOAA's operational definition requires 5 consecutive overlapping seasons.
- **Decision:** use `data/external/noaa_cpc/oni.ascii.txt` (1950–JJA 2026) and the monthly ERSSTv5 Niño-3.4 (`ersst5.nino.mth.91-20.ascii`).

### 2.2 `iod_dmi_monthly.csv`
- Correlation 1.0 and max |Δ| = 0.000 against NOAA PSL `dmi.had.long.data` (HadISST1.1), so the **provenance is verified**.
- The DMI mean drifts from −0.38 (1870–1900) to 0.00 (1991–2020) because of differential Indian Ocean warming. Models must use period-appropriate anomalies or include a trend term.

### 2.3 `macro_climate_train.csv`
- 46 seasons (1978–2023). The ONI columns match the file in §2.1.
- `drought_label` (30% positive) **does not agree with the regional rainfall it should describe**. 2012, 2015 and 2018 are labelled drought although the 3-district mean JJAS was above normal. 1989 and 1996 are labelled non-drought despite deficits below −20%. It also differs from IMD's official all-India drought years. Its origin is undocumented.
- `dry_spell_risk_target` takes exactly two values (0.25, 0.82) and is a deterministic function of `drought_label`. **It is not an independent target.**
- **Decision:** discard both targets and rebuild them from IMD gridded rainfall using IMD rainfall-departure categories.

## 3. Model 3 files

### 3.1 `nasa_power_weather_vidarbha_1981_2023.csv`
- 3 districts × 15,705 days, with no date gaps or duplicates.
- Variables: T2M_MAX, T2M_MIN, RH2M, ALLSKY_SFC_SW_DWN. Radiation is −999 before 1984-01-01.
- **Missing for FAO-56 Penman–Monteith:** WS2M (2 m wind speed). Dew point and surface pressure are also useful. NASA POWER serves all of these (verified by live query, which returned data to Aug 2026).
- **Decision:** re-fetch for all 11 districts, 1981–present, with the full variable set.

### 3.2 `subseasonal_downscaler_train.csv` — leakage found
| Check | Result |
|---|---|
| Rainfall source | Correlation 1.000 with the nearest single IMD cell (Akola, 1990 and 2010) |
| Forward window of `rain_14d_forward_sum` / `dry_days_next_14d` | Reproduced exactly by **t..t+13**, not by t+1..t+14 |
| **Leakage** | `rainfall_mm` (day *t*) and `rain_7d_sum` (includes *t*) are features, and day *t* is also inside the target window |
| Target | `dry_days_next_14d ≥ 10`, using a **count** of days < 2.5 mm, not a consecutive spell |
| Season boundary | Rows cover Jun–Nov only, yet rolling features run across 30 Nov → 1 Jun. For example, on 1 Jun 1982 `dry_days_past_7d = 6` comes from November 1981 |
| Class balance | 57% positive overall, driven by Oct–Nov (94–95%). Jul is 22%. A model would score well simply by learning the calendar |
| Radiation 1981–83 | Replaced by 12 distinct values, imputation undocumented |
| Name | "Downscaler" is a misnomer: no coarse forecast is downscaled |

**Decision:** discard it. Rebuild with issue-time *t* features using data ≤ *t* only, target window t+1..t+14, season-aware rolling windows over continuous daily data, JJAS issue days, and district-polygon rainfall.

### 3.3 `rain/*.grd` — IMD gridded rainfall
- 46 annual files. 35 files are 25,425,900 bytes and 11 are 25,495,560 bytes, i.e. 135 × 129 × 4 bytes × 365 or 366 days. This is exactly the IMD 0.25° binary format (Pai et al., 2014, *MAUSAM* 65(1):1–18). Leap years are correctly 366 days.
- The all-India mean annual rainfall is about 1000 mm, which is plausible. All 280 cells in the Vidarbha box (18.5–21.8 °N, 76–80.8 °E) are valid.
- The Vidarbha-box JJAS mean is 955 mm, with an interannual CV of 18%.
- Years with more than 3 Vidarbha cells below 40% of their own climatology are candidate gridding artifacts: **2009 (12 cells), 2011 (7), 1998 (6), 1999 (4), 2007 (4)**. These will get QC flags, not deletion.
- Origin and IMD download terms are not recorded in the project and need to be documented (see `data_sources.md`).

## 4. Model 4 files

### 4.1 `synthetic_soil_water_balance.csv` — physically invalid
| Check | Result | Expected (FAO-56, central India) |
|---|---|---|
| ET0 mean / max | **13.9 / 29.6 mm day⁻¹** | Roughly 4–9 mm day⁻¹ in the Kharif season (highest in May–June) |
| ET0 June mean | 18.1 mm day⁻¹ | Roughly 6–9 mm day⁻¹ |
| States with θ < θ_PWP | **78.6%** | Rare under a root-zone model with a stress coefficient Ks |
| θ floor | 0.133 (≈ 0.7 × PWP) | — |
| Continuity across 30 Nov → 1 Jun | State carried over | Must reset each season |
| Kc / root depth on 1 Jun 1982 | 0.45 / 348 mm (not reset) | Kc_ini and Zr_min at sowing |
| Match to the simple bucket rule | 36% | Undocumented additional processes |

The ET0 inflation (about 2–3×) likely comes from a unit error, e.g. radiation in MJ vs W, or a missing λ. Because Penman–Monteith needs wind speed and the source file has none, **these targets cannot be trusted**. The dataset is also "synthetic" in the sense of simulated, not observed. That is acceptable only if the simulator is correct and documented.

### 4.2 `vidarbha_soil_properties.csv`
3 rows with round values that move in lockstep across districts (clay 54 / 51.5 / 48). The claimed source query is not reproducible.
**Decision:** replace with SoilGrids 2.0 (0–100 cm, per district), converted to FC/WP with the Saxton & Rawls (2006) pedotransfer functions. Use published NBSS&LUP descriptions as a sanity check.

---

## 5. Exploratory checks that shape the architecture (not model results)

These are simple correlations and frequencies on 1978–2023 data. They are **not** trained-model skill scores.

### 5.1 ENSO/IOD vs Vidarbha JJAS rainfall departure (n = 46 seasons)
| Predictor | Available before sowing? | r | p |
|---|---|---|---|
| ONI DJF | yes | +0.23 | 0.13 |
| ONI MAM | yes (early June) | **−0.01** | 0.95 |
| Niño-3.4 May | yes (early June) | −0.11 | 0.47 |
| DMI May | yes | −0.21 | 0.16 |
| ONI JJA (concurrent) | **no** | −0.45 | 0.002 |
| ONI JAS (concurrent) | **no** | −0.46 | 0.001 |
| DMI Aug (concurrent) | no | −0.05 | 0.73 |

- In the **9 concurrent El Niño seasons** (JAS ONI ≥ 0.5: 1982, 1987, 1991, 1997, 2002, 2004, 2009, 2015, 2023), **8 had deficits worse than −10%**. The rate in other years was 16%. El Niño strongly raises the risk but does not guarantee drought, and deficits also happen without El Niño.
- **Pre-monsoon ENSO observations have essentially no linear skill.** This is the boreal-spring predictability barrier. A model given only MAM ONI, as `macro_climate_train.csv` does, cannot be skilful.
- ENSO persistence from May/June to JAS: r = 0.73 / 0.80 for 1950–1980 but only **0.39 / 0.48 for 1981–2025**.
- **Implication:** Model 2 must treat the in-season ENSO state as an uncertain forecast quantity (two-tier design, §D.2 of the architecture). It should accept official ENSO forecast probabilities when available and report probabilities rather than categorical outcomes.

### 5.2 Dry-spell base rates (district scale, JJAS issue days, window t+1..t+14, dry day < 2.5 mm)
3 × 3-cell proxy around each district HQ:

| District | ≥ 7 consecutive dry days | ≥ 10 consecutive dry days | ≥ 10 dry days (count) |
|---|---|---|---|
| Akola | 0.37 | 0.17 | 0.35 |
| Buldhana | 0.35 | 0.17 | 0.36 |
| Amravati | 0.35 | 0.16 | 0.33 |
| Washim | 0.32 | 0.15 | 0.31 |
| Yavatmal | 0.32 | 0.14 | 0.31 |
| Wardha | 0.26 | 0.11 | 0.27 |
| Nagpur | 0.25 | 0.11 | 0.25 |
| Chandrapur | 0.22 | 0.09 | 0.23 |
| Bhandara | 0.20 | 0.09 | 0.20 |
| Gadchiroli | 0.20 | 0.09 | 0.20 |
| Gondia | 0.18 | 0.07 | 0.18 |

There is a clear west (drier, more break-prone) to east (wetter, paddy belt) gradient. The ≥10-consecutive target is rare (7–17%), so Model 3 will predict **both** thresholds, ≥7 (moderate) and ≥10 (severe), and be evaluated with metrics suited to imbalanced classes.

### 5.3 ICRISAT DLD crop panel (8 parent districts, 1966–2017)
Kharif area shares in Vidarbha (%) by decade, from `audit_outputs/dld_kharif_area_share_by_decade.csv`:

| Decade | Soybean | Cotton | Pigeonpea | Rice | Kh. sorghum | Minor pulses | Maize | Groundnut |
|---|---|---|---|---|---|---|---|---|
| 1960s | 0.0 | 33.6 | 4.9 | 12.0 | 28.2 | 18.6 | 0.1 | 2.5 |
| 1980s | 0.6 | 37.4 | 7.7 | 14.1 | 27.7 | 9.6 | 0.2 | 2.8 |
| 2000s | 27.4 | 27.0 | 10.4 | 14.0 | 9.6 | 10.1 | 1.0 | 0.5 |
| 2010s | 34.9 | 28.3 | 11.7 | 14.3 | 3.1 | 6.0 | 1.1 | 0.6 |

- The number of valid (area > 0, yield > 0) district-years for 1984–2017 per crop is 235–272. Soybean data start in 1987. That gives roughly 2,000 crop-district-years in total, which is **small**. Model 1 must pool across crops and districts and use strong regularisation.
- Cotton yield is reported as **lint** (DLD standards page), hence the median of ~117 kg ha⁻¹.
- `-1` means missing or not applicable. Maharashtra cotton farm-harvest prices are unavailable after 1973.
- **Year convention (confirmed):** yield anomalies correlate with JJAS rainfall of the *same* DLD year (soybean r = 0.27, cotton 0.25) more than with the previous year (−0.08, 0.14). In the unapportioned panel, the Vidarbha median soybean yield in Year = 2009, 2014 and 2015 (Kharif droughts / El Niño) was **0.53, 0.41 and 0.43** of its 7-year running median. **DLD Year Y = the agricultural year whose Kharif season falls in calendar year Y.** Note that 2002, an all-India drought year with a July break, shows a ratio of 1.00 for soybean. That is a reminder that drought impact depends on timing, not only on season totals.

### 5.4 ICRISAT DLD *unapportioned* panel (present-day districts, 1990–2019)
- **All 11 Vidarbha districts** are present separately, including Washim, Gondia and Gadchiroli.
- Valid district-years per crop: soybean 295, cotton 245, pigeonpea 313, rice 246, kharif sorghum 245, minor pulses 293, maize 267, groundnut 269, i.e. **about 2,170 crop-district-years**.
- **Decision:** this becomes the primary Model 1 training panel. It matches the 11-district climate data one-to-one and falls inside the NASA POWER and IMD overlap. The apportioned 1966–2017 panel is kept for long-term context and robustness checks only.
- Correlations between seasonal rainfall totals and yield anomalies are **weak** (|r| ≤ 0.27). Seasonal totals hide intra-seasonal stress, so within-season water-stress features (Model 4) are required. It also means yield predictability will be modest. This will be reported honestly.

---

## 6. Gaps identified

| Gap | Impact | Resolution |
|---|---|---|
| No real crop outcome data | Model 1 cannot be validated | ICRISAT DLD unapportioned APY, 11 districts, 1990–2019 (fetched). DES/UPAg APY to extend beyond 2019 |
| Only 3 of 11 districts | Not representative of Vidarbha | IMD grid, NASA POWER, SoilGrids and the DLD unapportioned panel all cover the 11 districts |
| 46 seasons for climate modelling | Tiny sample for seasonal risk | Extend IMD rainfall to 1901/1951–2025 (IMD Pune), Niño-3.4 ERSSTv5 back to 1854, DMI to 1870 |
| No wind speed | Correct ET0 impossible | NASA POWER WS2M |
| No soil hydraulic data | Model 4 parameters invented | SoilGrids 2.0 + Saxton–Rawls PTF |
| No soil-moisture reference | Model 4 cannot be checked against anything | ESA CCI SM (satellite, surface layer) and MERRA-2 GWETROOT (reanalysis, via NASA POWER). Neither is a field measurement |
| No irrigation data | Irrigation effect cannot be learned | DLD crop-wise irrigated area (Maharashtra totals missing after 2002) |
| No crop calendars / parameters | Kc, stages and root depth undocumented | FAO-56 tables + ICAR-CRIDA district contingency plans + PDKV/ICAR package of practices |
| No sub-seasonal driver | Dry-spell model has only local persistence | MJO OMI index (NOAA PSL, fetched) |
| No prices / costs | Optimizer can only use yield | DLD farm harvest prices (to 2016, cotton missing), CACP MSP |

---

# Phase 1 addendum (2026-09-28): audit of the downloaded datasets

All numbers come from `preprocessing/build_*.py` outputs in `data/processed/`. Full provenance is in `data/metadata/data_manifest.csv`.

## A1. IMD 0.25° rainfall, extended to 1951–2025
- Official IMD Pune POST endpoint (`rainfall.php`). The 2023 re-download is **byte-identical** to the local `Dataset/Model3/rain/2023.grd`, which confirms the provenance of the existing 46 files.
- 75 complete years; every file passed an exact byte-size check (365/366 days × 135 × 129 × 4 bytes).
- District values are **polygon-weighted means** over 12–36 intersecting cells (geoBoundaries ADM2, weight = fraction of the cell area inside the district), replacing the single-cell sampling.
- 301,334 district-days. No NaN, no negative values. Maximum 263 mm (Gondia, 14 Sep 2005).
- QC flag (> 25% of a district's area in cells below 40% of their own climatology): only **Amravati 2009** is flagged (33%). Polygon averaging raised that season's JJAS from 116 mm (single cell) to 526 mm.
- District JJAS normals range from 689 mm (Buldhana) to 1346 mm (Gadchiroli). The CV is 19.6–25.4%, and 17.7% of district-seasons are "deficient" (≤ −20%).
- The mean inter-district correlation of JJAS totals is **0.66**, so districts are not independent samples, and all validation folds are grouped by year.

## A2. NASA POWER (26 grid points, 11 districts)
- 183,689 district-days, 1981-01-01 → 2026-09-20. No duplicates.
- Only missing values: `rs` for 1981–83 (12,045 rows = 11 × 1,095). ET0 there uses the FAO-56 Hargreaves equation (eq. 52), with a flag.
- FAO-56 Penman–Monteith ET0 monthly means: May 9.7, Jun 6.9, Jul 4.1, Aug 3.5, Sep 3.7 mm/day. These are physically plausible, compared with the invalid 13.9 mm/day mean of the old synthetic file.
- The Akola grid point used by the old 3-district file is (20.5 N, 76.875 E). The new build averages 2 points for Akola, and 1–5 per district overall.

## A3. Quantile-mapped POWER rainfall (operational bridge for 2026)
Maps fitted 1981–2010 and evaluated on JJAS 2011–2025, i.e. held out:

| Metric | Value (mean of 11 districts) |
|---|---|
| Monthly-total correlation with IMD | 0.90 |
| Daily correlation with IMD | 0.54 |
| Dry-day (< 2.5 mm) fraction, IMD vs mapped POWER | 0.47 vs 0.40 |

The mapped series **under-counts dry days**, so 2026 dry-spell features lean wet. All outputs that use it are flagged.

## A4. FAO/IIASA HWSD v2.0 (substitute for unreachable SoilGrids)
- 15 soil mapping units intersect Vidarbha. Components: Vertisols (VR), vertic Cambisols (CMv), Luvisols/Lixisols (red soils), Leptosols (shallow), Kastanozems, Gleysols.
- District 0–100 cm texture has 39–48% clay. The HWSD dominant class is Vertisol in all 11 districts. Red-soil shares are highest in Gadchiroli (35%) and Yavatmal (17%).
- **Known uncertainty:** Saxton–Rawls available water (116–136 mm/m) is well below HWSD's own AWC class (154–198 mm/m). The PTF values are used because they give a consistent FC/WP pair. The simulator may therefore over-state late-season stress on deep Vertisols.
- HWSD is a 1:1M-scale compilation, not a field map. Farm-level soil comes from the farmer's soil-type answer.

## A5. ICRISAT DLD unapportioned crop panel (Model 1)
- 2,640 raw crop-district-years (11 districts × 1990–2019 × 8 crops).
- 1,846 remain after removing district-years with < 1,000 ha of the crop or physically implausible yields.
- **1,466** have a causal (prior-years-only) trend, from 1995 onward.
- Per crop: cotton 200, groundnut 141, kharif sorghum 188, maize 69, minor pulses 227, pigeonpea 257, rice 159, soybean 225.
- The target SD (log-yield anomaly) is 0.33–0.51. District crop yields are very noisy, which sets a low ceiling on explainable variance.

## A6. PIB MSP 2026-27 (optimizer prices)
The parsed table rows match the release, e.g. cotton (medium staple) MSP ₹8,267 / cost ₹5,511 per quintal; soybean ₹5,708 / ₹3,805.

Two conversions to DLD units are **assumptions**, stated in `crop_params.py`:
- paddy → rice, 0.67
- kapas → lint, 0.34

## A7. Sources attempted but not obtained
| Source | Outcome | Substitute |
|---|---|---|
| ISRIC SoilGrids 2.0 (REST, WCS, files) | Timed out repeatedly | FAO HWSD v2 |
| ESA CCI Soil Moisture | Reachable, but thousands of global daily files | MERRA-2 GWETROOT (via POWER), used only for simulator validation |
| BoM RMM MJO index | HTTP 403 / empty to scripted access | NOAA PSL OMI |
| data.gov.in API (DES crop statistics) | Timed out; needs key | DLD unapportioned (to 2019) |
| Pigeonpea Kc / stage lengths | Not in FAO-56; no authoritative source found in search | Flagged proxy (FAO-56 dry pulses) |
