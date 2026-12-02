# AI-Powered Crop Diversification Recommender for El Niño-Prone Vidarbha

A research prototype that takes realistic farmer inputs and returns a climate-aware, diversified Kharif crop allocation, with calibrated risk estimates and a plain-language explanation.

**Farmer inputs:** district, land area, soil type, Soil Health Card N/P/K/pH, irrigation, previous crop, sowing period.

**Status: Phase 1 implemented.**
- Data pipeline: 11 districts, IMD 1951–2025.
- Four specialised models, each chosen from four candidate algorithms (16 trained candidates).
- Integrated scenario-based CVaR optimiser, end-to-end tests, and a minimal Streamlit app.

**Start here:**
- [reports/PHASE_1_RESULTS.md](reports/PHASE_1_RESULTS.md)
- [reports/final_methodology.md](reports/final_methodology.md)
- [reports/PROJECT_ARCHITECTURE.md](reports/PROJECT_ARCHITECTURE.md)

## Quick start
```bash
pip install -r requirements.txt
python inference/demo.py Akola 5 none deep_black soybean normal
python -m pytest tests -q
streamlit run app/streamlit_app.py
```
The full rebuild sequence (downloads → processing → training → explainability) is in `reports/final_methodology.md` §1.

## System
```
Farmer inputs ──► defaults / validation (district soil, units, ranges)
  M2 Seasonal monsoon risk (ENSO state + Tier-A ENSO forecast + regional response) ─┐ scenario weights
  M3 14-day dry-spell probability (rain history, POWER weather, MJO, ENSO)           ─┘ re-weighting
        ▼  45 historical analog seasons (observed weather up to the issue date)
  FAO-56 root-zone water balance (physics) ──► M1 crop yield-response (DLD 11-district panel)
  M4 root-zone water forecast (+14 days)
        ▼
  LP optimiser: max (1-λ) E[net return] + λ·ES20%   s.t. feasibility, 10–60% shares, ≤3 crops, rotation
        ▼
  Allocation % · alternative plan · monsoon / dry-spell / soil-water / overall-stress risk · explanation · warnings
```

## Layout
```
Dataset/                      original files (immutable raw snapshot)
data/raw|external|processed|metadata/   (metadata/data_manifest.csv = provenance)
preprocessing/                fetchers, spatial aggregation, ET0, FAO-56 simulator, builders
training/                     train_model_01..04, baseline, bootstrap, SHAP, report tables
models/model_01..04/          best_model.joblib, candidates, comparisons, configs, SHAP
inference/                    data access (incl. POWER->IMD quantile mapping), model runners, demo
integration/recommender.py    decision / optimisation layer
app/streamlit_app.py          minimal UI
tests/                        physics, leakage and end-to-end tests
reports/                      audit, sources, comparisons, explainability, methodology, results
```

## Disclaimer
This is a research prototype built on district-level statistics. It is not a validated or guaranteed agronomic recommendation.
