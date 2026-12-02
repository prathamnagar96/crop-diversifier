"""Simulate every district x year x crop season (rainfed, district-average soil)
and write season-level weather + FAO-56 stress features.

Output: data/processed/season_features.parquet  (district, year, crop, sow_doy, ...)
These are PHYSICS-SIMULATED features driven by observed weather (IMD + NASA POWER).
Usage: python preprocessing/build_season_features.py
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import PROCESSED  # noqa: E402
from crop_params import CROP_LIST  # noqa: E402
from fao56_sim import simulate, stress_summary  # noqa: E402
import seasons  # noqa: E402


def main():
    rain_years = pd.read_parquet(PROCESSED / "rain_daily.parquet").date.dt.year.unique()
    years = [y for y in range(1981, 2026) if y in set(rain_years)]
    arr, idx = seasons.season_arrays(years)
    sow = seasons.sowing_index(arr["rain_mm"], idx.year.tolist())
    soil = pd.read_parquet(PROCESSED / "soil_district.parquet").set_index("district")
    cls = pd.read_parquet(PROCESSED / "soil_classes.parquet").set_index("soil_class")
    fc, wp = soil.loc[idx.district, "theta_fc"].values, soil.loc[idx.district, "theta_wp"].values
    cn = cls.loc[soil.loc[idx.district, "dominant_soil_class"], "curve_number"].values
    rows = []
    for crop in CROP_LIST:
        R = len(idx)
        sim = simulate(arr["rain_mm"], arr["et0_mm"], sow, [crop] * R, fc, wp, np.full(R, np.nan), cn, "none")
        st = stress_summary(sim, [crop] * R)
        for k in range(R):
            rows.append({"district": idx.district[k], "year": idx.year[k], "crop": crop,
                         "sow_doy": int(pd.Timestamp(idx.year[k], 6, 1).dayofyear + sow[k]),
                         "rain_missing_days": int(arr["rain_missing_days"][k]),
                         **{n: float(v[k]) for n, v in st.items()},
                         **seasons.stage_weather_features(arr, sim, k)})
    df = pd.DataFrame(rows)
    df.to_parquet(PROCESSED / "season_features.parquet", index=False)
    print(f"season features: {len(df):,} rows, years {min(years)}-{max(years)}; "
          f"mean sowing DOY {df.sow_doy.mean():.1f}")
    print(df.groupby("crop")[["stress_veg", "stress_mid", "stress_late", "eta_etc"]].mean().round(3).to_string())


if __name__ == "__main__":
    main()
