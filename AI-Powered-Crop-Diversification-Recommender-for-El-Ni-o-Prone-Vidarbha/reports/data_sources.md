# Data Sources Register

**Compiled:** 2026-09-28 · **Fetch script:** `preprocessing/fetch_external.py` · **Provenance log:** `data/external/MANIFEST.csv` (URL, UTC retrieval time, bytes, SHA-256)

**Status legend**
- **FETCHED**: downloaded into `data/external/` during this audit
- **LOCAL**: already in `Dataset/`, with verified format
- **REACHABLE**: endpoint responded from this machine, not yet downloaded
- **UNREACHABLE***: timed out from this network on 2026-09-28. Retry, or download manually from another network
- **PLANNED**: identified, not yet probed

**License caution:** licence and terms statements below are recorded as understood at audit time. **Each must be re-checked on the provider's page at download time**, and the exact wording stored next to the data in `data/external/<source>/LICENSE.txt`. Where this register says "check", the terms were not verified during this audit.

**Kaggle policy:** no Kaggle dataset is used. The existing Kaggle-derived `baseline_crop_features.csv` is kept only as a documented baseline (see `dataset_audit.md` §1.1).

---

## Tier 1: core datasets (the system depends on these)

### 1. IMD 0.25° gridded daily rainfall
| Field | Value |
|---|---|
| Organisation | India Meteorological Department (IMD), Pune |
| URL | https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html |
| Reference | Pai, D.S. et al. (2014). *MAUSAM* 65(1), 1–18 |
| Coverage | India land area; 135 × 129 grid (6.5–38.5 °N, 66.5–100 °E) |
| Temporal | Product from 1901 onward, updated yearly. **Local copy: 1978–2023** (46 files) |
| Variables | Daily rainfall (mm); −999 = no data / outside India |
| Resolution | 0.25° × 0.25°, daily |
| Access / licence | Free download from IMD Pune. **Check** the IMD data-use terms and record them |
| Status | **LOCAL** (1978–2023); IMD site **UNREACHABLE*** at audit |
| Relevance | Ground truth for Models 2 and 3 targets, rainfall forcing for Model 4, seasonal features for Model 1 |
| Preprocessing | Parse binary; mask −999; area-weighted district-polygon means (geoBoundaries ADM2); 3 × 3 QC; station-density artifact flags (2009, 2011, 1998, 1999, 2007) |
| Limitations | Interpolated from gauges, so skill depends on station density (see the 2009 artifact). Real-time daily versions differ from the final product. Point rainfall is smoothed |
| Action | Download 1951–1977 and 2024–2025 (ideally 1901–1950 as well) to extend Model 2's sample from 46 to 75–125 seasons |

### 2. NASA POWER daily meteorology (Agroclimatology community)
| Field | Value |
|---|---|
| Organisation | NASA Langley Research Center, POWER project |
| URL | https://power.larc.nasa.gov/ (API `api/temporal/daily/point`) |
| Coverage | Global |
| Temporal | 1981 to near-real-time (verified: data to Aug 2026). Solar radiation from 1984 |
| Variables | T2M_MAX, T2M_MIN, T2MDEW, RH2M, **WS2M**, PS, ALLSKY_SFC_SW_DWN, PRECTOTCORR, **GWETROOT**, GWETTOP |
| Resolution | Meteorology ~0.5° × 0.625° (MERRA-2); solar ~1° (CERES/GEWEX); daily |
| Access / licence | Free, no key. NASA asks for acknowledgement (**check** the exact wording on the site) |
| Status | **REACHABLE** (live query verified). The existing 3-district file is **LOCAL** |
| Relevance | FAO-56 ET0 inputs (Model 4), temperature/humidity features (Models 1 and 3), near-real-time weather for the app. GWETROOT is a *reanalysis* root-zone wetness reference for Model 4 |
| Preprocessing | Fetch the 11 district centroids (or polygon-sampled points); convert kPa, W vs MJ; QC range checks; Hargreaves fallback for 1981–83 radiation |
| Limitations | Coarse grid (one cell may span two districts). Reanalysis, not station data. PRECTOTCORR differs from IMD, so if used operationally it must be quantile-mapped to IMD |

### 3. NOAA CPC Oceanic Niño Index (ONI) and monthly Niño-3.4 (ERSSTv5)
| Field | Value |
|---|---|
| Organisation | NOAA Climate Prediction Center |
| URL | https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt ; https://www.cpc.ncep.noaa.gov/data/indices/ersst5.nino.mth.91-20.ascii |
| Coverage / temporal | Niño-3.4 region; 1950 → JJA 2026 (ONI), Jun 2026 (monthly) |
| Variables | 3-month running SST anomaly (ONI); monthly Niño 1+2, 3, 4, 3.4 SST and anomalies (1991–2020 base) |
| Access / licence | U.S. Government work, public domain |
| Status | **FETCHED** → `data/external/noaa_cpc/` |
| Relevance | Primary ENSO driver for Model 2. Current state: ONI JJA 2026 = +1.80, a strong El Niño developing |
| Limitations | Values are revised as ERSST updates, so historical values are *final*, not the *real-time vintage*. Publication lag: monthly values appear in the first week of the following month |

### 4. NOAA PSL Dipole Mode Index (HadISST1.1)
| Field | Value |
|---|---|
| Organisation | NOAA Physical Sciences Laboratory (index); Met Office Hadley Centre (HadISST) |
| URL | https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data |
| References | Saji et al. (1999) *Nature* 401:360–363; Rayner et al. (2003) *JGR* 108(D14):4407 |
| Temporal | 1870-01 → 2026-05 |
| Access / licence | Freely available; cite PSL and HadISST (**check** the HadISST licence) |
| Status | **FETCHED**. The existing `iod_dmi_monthly.csv` matches it exactly |
| Relevance | IOD driver for Model 2 (can offset or amplify ENSO; Ashok et al., 2001, *GRL* 28:4499) |
| Limitations | Long-term drift in the mean (−0.38 in 1870–1900 vs 0.00 in 1991–2020), so detrend or use a rolling baseline. About a 1-month publication lag |

### 5. ICRISAT District Level Database (DLD)
| Field | Value |
|---|---|
| Organisation | ICRISAT (compiled from Government of India / state sources) |
| URL | http://data.icrisat.org/dld/ (JSON API `http://data.icrisat.org/dldAPI/...`) |
| Coverage | 20 states. **Apportioned**: 1966 district boundaries (8 Vidarbha parents). **Unapportioned**: present-day districts (**all 11 Vidarbha districts**) |
| Temporal | APY apportioned 1966–2017; APY unapportioned **1990–2019**; crop-wise irrigated area 1966–2020; farm harvest prices 1966–2016 |
| Variables | Area (000 ha), production (000 t; cotton = lint), yield (kg ha⁻¹) for about 25 crops; crop-wise and source-wise irrigated area; farm harvest prices (Rs/quintal) |
| Access / licence | Open web portal and API. Cite "ICRISAT District Level Database" (**check** the terms page) |
| Status | **FETCHED** → `data/external/icrisat_dld/` (APY both versions, irrigation ×2, prices, district metadata) |
| Relevance | **The only real crop-outcome data in the project.** Model 1 targets, irrigation share, economic weights |
| Preprocessing | `-1` → missing; name harmonisation (Amarawati, Yeotmal); detrend yields per district and crop using past data only; drop "abnormal yields" of minor crops (per DLD standards) |
| Limitations | District averages, not farm outcomes. Ends 2019. Maharashtra net/gross irrigated area missing after 2002. Cotton harvest prices missing for Maharashtra after 1973. "Minor pulses" is an aggregate (mainly green gram and black gram) |

### 6. Administrative boundaries: geoBoundaries IND ADM2
| Field | Value |
|---|---|
| Organisation | geoBoundaries (William & Mary geoLab); source listed as Pathways Data Pvt. Ltd. / lgdirectory.gov.in |
| URL | https://www.geoboundaries.org/api/current/gbOpen/IND/ADM2/ |
| Coverage / year | India districts, boundary year 2021, 736 units |
| Licence | **ODbL 1.0** (from API metadata) |
| Status | Metadata **FETCHED**. The geometry (~8 MB simplified GeoJSON) is **REACHABLE** |
| Relevance | District-polygon averaging of IMD rainfall and SoilGrids |
| Limitations | Not an official Survey of India product. Boundaries are 2021-era, and the pre-1999 districts differ (handled with the DLD parent map) |

### 7. SoilGrids 2.0
| Field | Value |
|---|---|
| Organisation | ISRIC – World Soil Information |
| URL | https://soilgrids.org ; REST https://rest.isric.org ; files https://files.isric.org/soilgrids/latest/data/ |
| Reference | Poggio, L. et al. (2021). *SOIL* 7:217–240 |
| Coverage / resolution | Global, 250 m, 6 depth intervals to 200 cm |
| Variables | Clay, sand, silt, bulk density, SOC, pH(H₂O), CEC, coarse fragments (mean and quantiles) |
| Licence | CC BY 4.0 |
| Status | **UNREACHABLE*** (REST, WCS and file server all timed out) |
| Relevance | District soil texture → FC/WP via Saxton & Rawls (2006, *SSSAJ* 70:1569) PTF for Model 4, and a pH prior |
| Limitations | Model-predicted, not measured. Known weaker performance for swell-shrink Vertisols. It does not give soil **depth**, which matters most in Vidarbha; that comes from the farmer's soil-type answer plus NBSS&LUP descriptions |

---

## Tier 2: supporting datasets (improve rigour or validation)

| # | Dataset | Organisation / URL | Coverage | Role | Status |
|---|---|---|---|---|---|
| 8 | MJO OMI index | NOAA PSL, https://psl.noaa.gov/mjo/mjoindex/omi.1x.txt (Kiladis et al., 2014, *MWR* 142:1697) | Daily, 1979–present | Sub-seasonal driver of active/break monsoon spells (Model 3) | **FETCHED** |
| 9 | MJO RMM index | Bureau of Meteorology, http://www.bom.gov.au/climate/mjo/ (Wheeler & Hendon, 2004, *MWR* 132:1917) | Daily, 1974–present | Alternative to OMI | Scripted access **blocked** (403 / empty) |
| 10 | ESA CCI Soil Moisture (COMBINED) | ESA Climate Change Initiative, via CEDA: https://dap.ceda.ac.uk/neodc/esacci/soil_moisture/ (Dorigo et al., 2017, *RSE* 203:185) | 0.25°, daily, 1978–2023+ | Independent **satellite** check of Model 4 soil-water *dynamics* (surface 2–5 cm only) | **REACHABLE** |
| 11 | MERRA-2 root-zone wetness (GWETROOT) | via NASA POWER | ~0.5°, daily, 1981–present | **Reanalysis** reference for Model 4 root-zone dynamics | **REACHABLE** |
| 12 | SPEIbase v2 | CSIC, https://spei.csic.es/database.html (Vicente-Serrano et al., 2010, *J. Climate* 23:1696) | 0.5°, monthly, 1901–2022 | Cross-check of drought targets derived from IMD + ET0 | **REACHABLE** (spei03.nc ≈ 383 MB); licence **check** |
| 13 | FAO-56 crop coefficients and stages | FAO Irrigation & Drainage Paper 56 (Allen et al., 1998) | Tables 11, 12, 22 | Kc, stage lengths, root depth and depletion fraction p for Model 4 | Publication (no download) |
| 14 | ICAR-CRIDA District Agriculture Contingency Plans (Maharashtra) | ICAR-CRIDA / DA&FW (agricoop.nic.in, crida.in) | Per district | Sowing windows, contingency crops for delayed monsoon, local soil classes, used as *expert constraints* in integration | **PLANNED** (PDFs; manual extraction with page citations) |
| 15 | FAO ECOCROP | FAO | Crop-level | Crop pH and temperature tolerance ranges for the farm-level feasibility filter | **PLANNED** |
| 16 | CACP Minimum Support Prices | Commission for Agricultural Costs & Prices / PIB releases | Annual, national | Price weights for the optimizer (soybean, cotton, tur, paddy, jowar, maize, moong, urad, groundnut) | **PLANNED** |
| 17 | DES / UPAg crop APY | DA&FW Directorate of Economics & Statistics; https://upag.gov.in (legacy aps.dac.gov.in); data.gov.in mirrors | District × season × crop, 1997–present | Extend Model 1 beyond 2019 and cross-check DLD | upag.gov.in **REACHABLE**; data.gov.in API needs a free key |
| 18 | Soil Health Card portal | DA&FW, https://soilhealth.dac.gov.in | Farm samples | Realistic farmer N/P/K/pH ranges and the national fertility rating scheme (low/medium/high) | **REACHABLE** (dashboard, no bulk export confirmed) |
| 19 | FAO GAEZ v4 | FAO / IIASA, https://gaez.fao.org | 5′ grid | Independent agro-climatic suitability prior to sanity-check Model 1 rankings | **REACHABLE**; licence **check** |
| 20 | IMD 1° gridded Tmax/Tmin | IMD Pune | 1951–present | Alternative temperature series (longer than POWER) | **UNREACHABLE*** |
| 21 | IRI / CPC ENSO forecast probabilities | IRI Columbia (iri.columbia.edu ENSO forecast), NOAA CPC ENSO diagnostic discussion | Monthly | Official ENSO forecast probabilities as Model 2 Tier-A input at inference | **PLANNED** |

---

## Explicitly rejected or deferred

| Source | Reason |
|---|---|
| Kaggle "Crop Recommendation Dataset" (= `baseline_crop_features.csv`) | Not traceable to an original survey, no spatial/temporal keys, not Vidarbha-specific |
| Kaggle mirrors of data.gov.in crop production | Use the primary DES/UPAg or data.gov.in source instead |
| ERA5-Land (Copernicus CDS) | Scientifically suitable, but needs a CDS account and large downloads. ESA CCI + MERRA-2 give adequate soil-moisture references for a prototype. Revisit if time permits |
| SMAP / GLDAS (NASA Earthdata) | Needs an Earthdata login, and the record is short (SMAP from 2015). Deferred |
| Sub-seasonal dynamical forecasts (ECMWF S2S, IMD ERF) | No open bulk archive for training. Model 3 is a statistical nowcast; dynamical forecasts are listed as future work |

## Temporal availability at decision time (used for leakage control)

| Input | Typical publication lag | Latest usable value on 1 June | Latest on 1 July |
|---|---|---|---|
| Niño-3.4 monthly (ERSSTv5) | ~5 days after month end | April (May if after ~5 June) | May |
| ONI (3-month) | ~5 days after season end | FMA | AMJ |
| DMI (HadISST, PSL) | ~1–2 months | March–April | April–May |
| MJO OMI | ~1–2 days | 30 May | 29 June |
| NASA POWER meteorology | ~2–7 days | late May | late June |
| IMD real-time rainfall | ~1 day; final grid ~1 year | 31 May (real-time version) | 30 June |
| DLD / DES yields | 1–3 years | previous seasons only | previous seasons only |

Lags are approximate and will be encoded conservatively in `preprocessing/availability.py` during Phase 1. The model always uses the more conservative lag.

---

# Phase 1 update (2026-09-28): what was actually downloaded

The machine-readable register with sizes, licences, model usage and data type (observed / reanalysis / derived / simulated) is **`data/metadata/data_manifest.csv`**, generated by `preprocessing/write_manifest.py`. Every downloaded file is logged with URL, UTC time and SHA-256 in `data/external/MANIFEST.csv`.

| Dataset | Status now | Used by |
|---|---|---|
| IMD 0.25° rainfall | **Downloaded 1951–1977, 2023–2025** via the official POST endpoint (`rainfall.php`). With the verified local 1978–2023 files this gives **1951–2025**. The 2023 download is byte-identical to the local copy | M1, M2, M3, M4, integration |
| IMD 1° Tmax/Tmin | **Downloaded 1951–2025** (`maxtemp.php`, `mintemp.php`); still in progress at the time of writing, see the manifest | QC of POWER temperatures |
| NASA POWER | **Downloaded**, 26 MERRA-2 points inside the 11 district polygons, 1981-01-01 → 2026-09-20, 13 variables incl. WS2M, T2MDEW, PS, GWETROOT | M1, M3, M4 (ET0), simulator validation, 2026 rain proxy |
| NOAA CPC ONI, ERSSTv5 Niño-3.4 | Downloaded (to JJA / Jun 2026) | M2, M3 |
| NOAA PSL DMI (HadISST) | Downloaded (to May 2026) | M2 |
| NOAA PSL OMI (MJO) | **Downloaded** (1991-01-01 → 2026-06-24) | M3 |
| ICRISAT DLD (unapportioned APY) | Downloaded, 11 districts, 1990–2019 | M1, integration |
| ICRISAT DLD (apportioned APY, irrigation, prices) | Downloaded; irrigation and prices **evaluated and rejected** (irrigation ends 2008 and has no soybean; prices lack soybean and Maharashtra cotton) | audit only |
| geoBoundaries IND ADM2 | Downloaded (simplified GeoJSON, ODbL) | all spatial aggregation |
| **FAO/IIASA HWSD v2.0** | **Downloaded** (raster + database; the raster is cropped to Vidarbha, and the 1.9 GB global .bil was deleted after cropping) | M4 soils, M1 soil features |
| FAO-56 Tables 11 / 12 / 22 | Downloaded (FAO web edition) and parsed into `preprocessing/crop_params.py` | M4 simulator |
| **PIB / CACP MSP 2026-27** | **Downloaded** (release PRID 2260618, 13 May 2026: MSP + projected A2+FL cost) | integration objective |
| SoilGrids 2.0 | **Unavailable** (REST, WCS and file server all timed out on repeated attempts) | replaced by HWSD v2 |
| ESA CCI Soil Moisture | Reachable, **not downloaded** (thousands of global daily files) | MERRA-2 GWETROOT used for simulator validation instead |
| BoM RMM | **Unavailable** to scripted access (HTTP 403 / empty) | replaced by NOAA OMI |
| data.gov.in API | **Unavailable** (timed out; needs key) | DLD used instead; extension beyond 2019 is future work |
| Pigeonpea crop coefficients | **Not found** in FAO-56 or via search | flagged proxy |

**Data-type labels used throughout:**
- *observed*: IMD gauge-interpolated grids; DLD official statistics (reported data)
- *reanalysis*: NASA POWER / MERRA-2
- *derived*: climate indices, quantile-mapped POWER rain
- *simulated*: FAO-56 water balance and all Model 4 targets

No synthetic data were substituted for observations.
