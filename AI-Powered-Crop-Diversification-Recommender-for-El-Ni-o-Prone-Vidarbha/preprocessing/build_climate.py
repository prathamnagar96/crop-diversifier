"""Build district-level daily climate tables for the 11 Vidarbha districts.

Outputs (data/processed/):
  rain_daily.parquet     date, district, rain_mm             IMD 0.25 deg, polygon-weighted
  rain_qc.parquet        year, district, n_cells, frac_low_cells, artifact_flag
  tempimd_daily.parquet  date, district, tmax_imd, tmin_imd  IMD 1 deg, polygon-weighted
  weather_daily.parquet  date, district, NASA POWER means over interior MERRA-2 points,
                         et0_mm (FAO-56 PM; Hargreaves where radiation missing), et0_method
Usage: python preprocessing/build_climate.py [--skip-temp]
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL, PROCESSED, VIDARBHA_DISTRICTS  # noqa: E402
from et0 import hargreaves, penman_monteith  # noqa: E402
import spatial  # noqa: E402

PROCESSED.mkdir(parents=True, exist_ok=True)


def build_rain():
    W = spatial.imd_rain_weights()
    files = spatial.imd_rain_files()
    frames, per_cell_annual = [], {}
    for y, p in files.items():
        A = spatial.read_imd_rain(p, y)
        D = spatial.weighted_mean(A, W)
        dates = pd.date_range(f"{y}-01-01", periods=A.shape[0])
        frames.append(pd.DataFrame(D, index=dates, columns=VIDARBHA_DISTRICTS))
        per_cell_annual[y] = np.nansum(A, axis=0)
    rain = pd.concat(frames).rename_axis("date").reset_index().melt("date", var_name="district", value_name="rain_mm")
    rain.to_parquet(PROCESSED / "rain_daily.parquet", index=False)

    # QC: fraction of a district's cells whose annual total is < 40% of that cell's climatology
    clim = np.mean(np.stack(list(per_cell_annual.values())), axis=0)
    qc = []
    for y, tot in per_cell_annual.items():
        ratio = np.where(clim > 0, tot / clim, np.nan)
        for k, d in enumerate(VIDARBHA_DISTRICTS):
            m = W[k] > 0
            low = float(np.nansum(W[k, m] * (ratio[m] < 0.4)) / W[k, m].sum())
            qc.append({"year": y, "district": d, "n_cells": int(m.sum()), "frac_low_cells": round(low, 3),
                       "artifact_flag": low > 0.25})
    pd.DataFrame(qc).to_parquet(PROCESSED / "rain_qc.parquet", index=False)
    print(f"rain: {len(files)} years {min(files)}-{max(files)}, {len(rain):,} rows; "
          f"cells per district {dict(zip(VIDARBHA_DISTRICTS, (W > 0).sum(1)))}")


def build_temp():
    W = spatial.imd_temp_weights()
    out = {}
    for kind in ("tmax", "tmin"):
        frames = []
        for y, p in spatial.imd_temp_files(kind).items():
            A = spatial.read_imd_temp(p, y)
            dates = pd.date_range(f"{y}-01-01", periods=A.shape[0])
            frames.append(pd.DataFrame(spatial.weighted_mean(A, W), index=dates, columns=VIDARBHA_DISTRICTS))
        if frames:
            out[kind] = pd.concat(frames).rename_axis("date").reset_index().melt(
                "date", var_name="district", value_name=f"{kind}_imd")
    if len(out) == 2:
        t = out["tmax"].merge(out["tmin"], on=["date", "district"])
        t.to_parquet(PROCESSED / "tempimd_daily.parquet", index=False)
        print(f"imd temp: {t.date.min().date()}..{t.date.max().date()}, {len(t):,} rows")
    else:
        print("imd temp: no files yet")


def build_power():
    pts = json.loads((EXTERNAL / "nasa_power" / "points.json").read_text())
    per = []
    for p in pts:
        f = EXTERNAL / "nasa_power" / f"{p['district']}_{p['lat']}_{p['lon']}.csv"
        lines = f.read_text().splitlines()
        hdr = lines.index("-END HEADER-")
        elev = float([l for l in lines[:hdr] if "elevation" in l][0].split("=")[-1].split()[0])
        d = pd.read_csv(f, skiprows=hdr + 1).replace(-999.0, np.nan)
        d["date"] = pd.to_datetime(d.YEAR.astype(str), format="%Y") + pd.to_timedelta(d.DOY - 1, unit="D")
        d["district"], d["lat"], d["elev"] = p["district"], p["lat"], elev
        per.append(d)
    raw = pd.concat(per)
    cols = ["T2M_MAX", "T2M_MIN", "T2M", "T2MDEW", "RH2M", "WS2M", "PS", "ALLSKY_SFC_SW_DWN",
            "PRECTOTCORR", "GWETROOT", "GWETTOP", "GWETPROF", "lat", "elev"]
    w = raw.groupby(["date", "district"])[cols].mean().reset_index()
    w.columns = ["date", "district", "tmax", "tmin", "tmean", "tdew", "rh", "u2", "pres_kpa", "rs",
                 "prec_power", "gwetroot", "gwettop", "gwetprof", "lat", "elev"]
    doy = w.date.dt.dayofyear.values
    pm = penman_monteith(w.tmax.values, w.tmin.values, w.tdew.values, w.rs.values, w.u2.values,
                         w.pres_kpa.values, w.lat.values, doy, w.elev.values)
    hg = hargreaves(w.tmax.values, w.tmin.values, w.lat.values, doy)
    w["et0_mm"] = np.where(np.isnan(pm), hg, pm)
    w["et0_method"] = np.where(np.isnan(pm), "hargreaves", "penman_monteith")
    es = 0.6108 * np.exp(17.27 * w.tmax / (w.tmax + 237.3)) / 2 + 0.6108 * np.exp(17.27 * w.tmin / (w.tmin + 237.3)) / 2
    ea = 0.6108 * np.exp(17.27 * w.tdew / (w.tdew + 237.3))
    w["vpd_kpa"] = (es - ea).clip(lower=0)
    w = w.drop(columns=["lat", "elev"])
    w.to_parquet(PROCESSED / "weather_daily.parquet", index=False)
    m = w.assign(month=w.date.dt.month).groupby("month").et0_mm.mean().round(2).to_dict()
    print(f"power: {w.date.min().date()}..{w.date.max().date()}, {len(w):,} rows, "
          f"hargreaves rows {int((w.et0_method == 'hargreaves').sum())}; ET0 monthly mean {m}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-temp", action="store_true")
    ap.add_argument("--only", default="rain,temp,power")
    a = ap.parse_args()
    steps = a.only.split(",")
    if "rain" in steps:
        build_rain()
    if "temp" in steps and not a.skip_temp:
        build_temp()
    if "power" in steps:
        build_power()
