"""Shared paths and constants for the Vidarbha crop-diversification project.

The original files in ``Dataset/`` are treated as an immutable raw snapshot:
nothing in this project edits them in place. Every transformation reads from
``Dataset/`` or ``data/external/`` and writes to ``data/processed/``.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_SNAPSHOT = ROOT / "Dataset"          # original project files (read-only)
DATA = ROOT / "data"
RAW = DATA / "raw"
EXTERNAL = DATA / "external"
PROCESSED = DATA / "processed"
REPORTS = ROOT / "reports"
AUDIT_OUT = REPORTS / "audit_outputs"

# --- IMD 0.25 deg gridded daily rainfall (Pai et al. 2014, MAUSAM 65(1)) ---
# Binary .grd: float32 little-endian, [day, lat, lon], missing = -999.
IMD_NX, IMD_NY = 135, 129
IMD_LON0, IMD_LAT0, IMD_RES = 66.5, 6.5, 0.25
IMD_MISSING = -999.0
IMD_RAIN_DIR = RAW_SNAPSHOT / "Model3" / "rain"

# --- Study area: the 11 present-day districts of Vidarbha ---
VIDARBHA_DISTRICTS = [
    "Nagpur", "Wardha", "Bhandara", "Gondia", "Chandrapur", "Gadchiroli",   # Nagpur division
    "Amravati", "Akola", "Washim", "Buldhana", "Yavatmal",                  # Amravati division
]

# ICRISAT DLD reports "apportioned" data on 1966 district boundaries.
# Districts carved out after 1966 are folded back into their parent.
DLD_PARENT = {
    "Nagpur": "Nagpur", "Wardha": "Wardha", "Bhandara": "Bhandara",
    "Gondia": "Bhandara",          # separated from Bhandara in 1999
    "Chandrapur": "Chandrapur",
    "Gadchiroli": "Chandrapur",    # separated from Chandrapur in 1982
    "Amravati": "Amarawati",       # DLD spelling
    "Akola": "Akola",
    "Washim": "Akola",             # separated from Akola in 1998
    "Buldhana": "Buldhana",
    "Yavatmal": "Yeotmal",         # DLD spelling
}
DLD_VIDARBHA = sorted(set(DLD_PARENT.values()))

# geoBoundaries IND ADM2 (2021 boundaries) spellings
GEOB_NAME = {d: d for d in VIDARBHA_DISTRICTS} | {"Buldhana": "Buldana", "Gondia": "Gondiya"}
GEOB_FILE = EXTERNAL / "geoboundaries" / "geoBoundaries-IND-ADM2_simplified.geojson"

# ICRISAT DLD "unapportioned" data (present-day districts, 1990 onwards) names
# all 11 Vidarbha districts separately; only two spellings differ.
DLD_UNAPPORTIONED_NAME = {d: d for d in VIDARBHA_DISTRICTS} | {"Amravati": "Amarawati", "Yavatmal": "Yeotmal"}

# Candidate Kharif crops (DLD column prefixes). Chosen from actual Vidarbha
# area shares (see reports/dataset_audit.md), not from the Kaggle label set.
KHARIF_CROPS = {
    "soybean": "SOYABEAN",
    "cotton": "COTTON",
    "pigeonpea": "PIGEONPEA",
    "rice": "RICE",
    "kharif_sorghum": "KHARIF SORGHUM",
    "minor_pulses": "MINOR PULSES",   # DLD aggregate (mainly green gram / black gram)
    "maize": "MAIZE",
    "groundnut": "GROUNDNUT",
}

# IMD conventions
DRY_DAY_MM = 2.5          # IMD rainy-day threshold: a day with < 2.5 mm is dry
JJAS_START_DOY = 152      # 1 June in a non-leap year (1-based)
JJAS_DAYS = 122
