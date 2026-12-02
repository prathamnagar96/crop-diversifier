"""Season-level utilities shared by Model 1, Model 4 and the integration layer.

A "season" for district d and year Y is the daily series from 1 June of Y for
SEASON_DAYS days (to late January of Y+1), with IMD polygon rainfall and NASA
POWER weather / FAO-56 ET0. Missing rainfall after the last IMD year is set to
0 mm (only affects January of the final year, the dry season) and flagged.
"""
from functools import lru_cache

import numpy as np
import pandas as pd

from config import DRY_DAY_MM, PROCESSED, VIDARBHA_DISTRICTS
from crop_params import SOW_CUM_RAIN_MM, SOW_EARLIEST, SOW_LATEST

SEASON_DAYS = 245
HEAVY_RAIN_MM = 64.5   # IMD "heavy rainfall" threshold


@lru_cache(maxsize=1)
def daily_table() -> pd.DataFrame:
    r = pd.read_parquet(PROCESSED / "rain_daily.parquet")
    w = pd.read_parquet(PROCESSED / "weather_daily.parquet")
    d = w.merge(r, on=["date", "district"], how="left")
    return d.sort_values(["district", "date"]).reset_index(drop=True)


def season_arrays(years, districts=VIDARBHA_DISTRICTS, cols=("rain_mm", "et0_mm", "tmax", "vpd_kpa", "rs")):
    """Return dict col -> array [SEASON_DAYS, n_years * n_districts] and the (year, district) index."""
    d = daily_table().set_index(["district", "date"])
    keys, arrs = [], {c: [] for c in cols}
    for y in years:
        dates = pd.date_range(f"{y}-06-01", periods=SEASON_DAYS)
        for dist in districts:
            sub = d.loc[dist].reindex(dates)
            for c in cols:
                arrs[c].append(sub[c].to_numpy(float))
            keys.append((y, dist))
    out = {c: np.stack(v, axis=1) for c, v in arrs.items()}
    out["rain_missing_days"] = np.isnan(out["rain_mm"]).sum(0)
    out["rain_mm"] = np.nan_to_num(out["rain_mm"])
    return out, pd.DataFrame(keys, columns=["year", "district"])


def sowing_index(rain, year_list):
    """First day >= 15 June when cumulative rain since 1 June >= 75 mm, capped at 31 July."""
    idx = []
    for k, y in enumerate(year_list):
        start = (pd.Timestamp(y, *SOW_EARLIEST) - pd.Timestamp(y, 6, 1)).days
        last = (pd.Timestamp(y, *SOW_LATEST) - pd.Timestamp(y, 6, 1)).days
        cum = np.cumsum(rain[:, k])
        ok = np.where((cum >= SOW_CUM_RAIN_MM) & (np.arange(len(cum)) >= start))[0]
        idx.append(min(ok[0], last) if len(ok) else last)
    return np.array(idx)


def max_dry_run(rain_segment):
    best = run = 0
    for v in rain_segment < DRY_DAY_MM:
        run = run + 1 if v else 0
        best = max(best, run)
    return best


def stage_weather_features(arr, sim, k):
    """Weather aggregates over the crop stages of run k."""
    st = sim["stage"][:, k]
    rain, tmax, vpd, rs = arr["rain_mm"][:, k], arr["tmax"][:, k], arr["vpd_kpa"][:, k], arr["rs"][:, k]
    f = {}
    for s, name in ((2, "veg"), (3, "mid"), (4, "late")):
        m = st == s
        f[f"rain_{name}"] = rain[m].sum()
        f[f"maxdry_{name}"] = max_dry_run(rain[m]) if m.any() else 0
    season = (st >= 1) & (st <= 4)
    mid = st == 3
    f["rain_season"] = rain[season].sum()
    f["rainy_days_season"] = int((rain[season] >= DRY_DAY_MM).sum())
    f["heavy_days_season"] = int((rain[season] >= HEAVY_RAIN_MM).sum())
    def mean_or_nan(x):                     # radiation is missing in 1981-83 -> NaN, not a warning
        x = x[~np.isnan(x)]
        return float(x.mean()) if x.size else np.nan
    f["tmax_mid"] = mean_or_nan(tmax[mid])
    f["hot_days_mid"] = int((tmax[mid] > 35).sum())
    f["vpd_mid"] = mean_or_nan(vpd[mid])
    f["rs_mid"] = mean_or_nan(rs[mid])
    f["rain_jjas"] = rain[:122].sum()
    return f
