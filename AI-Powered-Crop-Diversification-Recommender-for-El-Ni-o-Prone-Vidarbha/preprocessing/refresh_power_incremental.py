"""Refresh operational weather without cloning the full research NASA CSV archive."""

import csv
import io
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from config import EXTERNAL, PROCESSED  # noqa: E402
from et0 import hargreaves, penman_monteith  # noqa: E402

PARAMS = [
    "T2M_MAX", "T2M_MIN", "T2M", "T2MDEW", "RH2M", "WS2M", "PS",
    "ALLSKY_SFC_SW_DWN", "CLRSKY_SFC_SW_DWN", "PRECTOTCORR",
    "GWETROOT", "GWETTOP", "GWETPROF",
]
API = (
    "https://power.larc.nasa.gov/api/temporal/daily/point?parameters={parameters}"
    "&community=AG&longitude={lon}&latitude={lat}&start={start}&end={end}"
    "&format=CSV&time-standard=LST"
)
POINTS_FILE = EXTERNAL / "nasa_power" / "points.json"
WEATHER_FILE = PROCESSED / "weather_daily.parquet"
OVERLAP_DAYS = 14
FETCH_ATTEMPTS = 4
FETCH_TIMEOUT_SECONDS = 600


def parse_power_response(payload, point):
    lines = payload.decode("utf-8").splitlines()
    try:
        marker = lines.index("-END HEADER-")
        header = next(csv.reader([lines[marker + 1]]))
    except (ValueError, StopIteration, IndexError) as exc:
        raise ValueError("NASA POWER response has no valid CSV header") from exc

    required = {"YEAR", "DOY", "PRECTOTCORR", *PARAMS}
    if not required.issubset(header):
        raise ValueError("NASA POWER response is missing required weather columns")
    elevation_line = next((line for line in lines[:marker] if "elevation" in line.lower()), None)
    if elevation_line is None or "=" not in elevation_line:
        raise ValueError("NASA POWER response is missing site elevation")
    try:
        elevation = float(elevation_line.split("=", 1)[1].split()[0])
    except ValueError as exc:
        raise ValueError("NASA POWER response has invalid site elevation") from exc

    frame = pd.read_csv(io.BytesIO(payload), skiprows=marker + 1).replace(-999.0, np.nan)
    dates = pd.to_datetime(
        pd.to_numeric(frame["YEAR"], errors="coerce").astype("Int64").astype("string"),
        format="%Y",
        errors="coerce",
    ) + pd.to_timedelta(pd.to_numeric(frame["DOY"], errors="coerce") - 1, unit="D")
    rainfall = pd.to_numeric(frame["PRECTOTCORR"], errors="coerce")
    valid = dates.notna() & rainfall.notna() & rainfall.ge(0)
    frame = frame.loc[valid].copy()
    frame["date"] = dates.loc[valid].values
    frame["district"] = point["district"]
    frame["lat"] = float(point["lat"])
    frame["elev"] = elevation
    return frame


def fetch_point(point, start_date, end_date):
    url = API.format(
        parameters=",".join(PARAMS),
        lat=point["lat"],
        lon=point["lon"],
        start=start_date.strftime("%Y%m%d"),
        end=end_date.strftime("%Y%m%d"),
    )
    for attempt in range(1, FETCH_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=FETCH_TIMEOUT_SECONDS) as response:
                return parse_power_response(response.read(), point)
        except (OSError, TimeoutError) as exc:
            print(f"  {point['district']} {point['lat']},{point['lon']} attempt {attempt}: {exc}", flush=True)
            if attempt == FETCH_ATTEMPTS:
                raise RuntimeError(
                    f"NASA POWER fetch failed for {point['district']} {point['lat']},{point['lon']}"
                ) from exc
            time.sleep(15 * attempt)


def aggregate_weather(point_frames):
    if not point_frames:
        raise ValueError("No NASA POWER point data was returned")
    raw = pd.concat(point_frames, ignore_index=True)
    source_columns = [
        "T2M_MAX", "T2M_MIN", "T2M", "T2MDEW", "RH2M", "WS2M", "PS",
        "ALLSKY_SFC_SW_DWN", "PRECTOTCORR", "GWETROOT", "GWETTOP", "GWETPROF", "lat", "elev",
    ]
    weather = raw.groupby(["date", "district"])[source_columns].mean().reset_index()
    weather.columns = [
        "date", "district", "tmax", "tmin", "tmean", "tdew", "rh", "u2", "pres_kpa",
        "rs", "prec_power", "gwetroot", "gwettop", "gwetprof", "lat", "elev",
    ]
    day_of_year = weather.date.dt.dayofyear.values
    pm = penman_monteith(
        weather.tmax.values, weather.tmin.values, weather.tdew.values, weather.rs.values,
        weather.u2.values, weather.pres_kpa.values, weather.lat.values, day_of_year, weather.elev.values,
    )
    hg = hargreaves(weather.tmax.values, weather.tmin.values, weather.lat.values, day_of_year)
    weather["et0_mm"] = np.where(np.isnan(pm), hg, pm)
    weather["et0_method"] = np.where(np.isnan(pm), "hargreaves", "penman_monteith")
    es = (
        0.6108 * np.exp(17.27 * weather.tmax / (weather.tmax + 237.3)) / 2
        + 0.6108 * np.exp(17.27 * weather.tmin / (weather.tmin + 237.3)) / 2
    )
    ea = 0.6108 * np.exp(17.27 * weather.tdew / (weather.tdew + 237.3))
    weather["vpd_kpa"] = (es - ea).clip(lower=0)
    return weather.drop(columns=["lat", "elev"])


def update_weather_table(points_file=POINTS_FILE, weather_file=WEATHER_FILE, end_date=None):
    points = json.loads(Path(points_file).read_text(encoding="utf-8"))
    existing = pd.read_parquet(weather_file)
    valid_dates = existing.loc[existing["prec_power"].notna(), "date"]
    if valid_dates.empty:
        raise RuntimeError("Operational weather table has no valid precipitation dates")

    end_date = end_date or datetime.now(timezone.utc).date()
    start_date = max(valid_dates.max().date() - timedelta(days=OVERLAP_DAYS), valid_dates.min().date())
    if start_date > end_date:
        return valid_dates.max().date()

    frames = [fetch_point(point, start_date, end_date) for point in points]
    updates = aggregate_weather(frames)
    existing_columns = list(existing.columns)
    if set(existing_columns) != set(updates.columns):
        raise RuntimeError("Refreshed weather columns do not match the operational table")
    updates = updates[existing_columns]
    keep = existing.loc[existing["date"] < pd.Timestamp(start_date)]
    merged = pd.concat([keep, updates], ignore_index=True)
    merged = merged.drop_duplicates(["date", "district"], keep="last").sort_values(
        ["district", "date"]
    ).reset_index(drop=True)

    temp_file = Path(weather_file).with_name(Path(weather_file).name + f".{os.getpid()}.tmp")
    try:
        merged.to_parquet(temp_file, index=False)
        os.replace(temp_file, weather_file)
    finally:
        if temp_file.exists():
            temp_file.unlink()
    return updates.loc[updates["prec_power"].notna(), "date"].max().date()


if __name__ == "__main__":
    latest = update_weather_table()
    print(f"Operational weather refreshed through {latest.isoformat()}", flush=True)
