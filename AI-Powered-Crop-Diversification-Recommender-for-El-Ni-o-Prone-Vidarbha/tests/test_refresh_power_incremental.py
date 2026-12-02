import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "preprocessing"))

from fetch_power import PARAMS  # noqa: E402
from refresh_power_incremental import (  # noqa: E402
    aggregate_weather,
    parse_power_response,
    update_weather_table,
)


def power_payload(day_values):
    header = ["YEAR", "DOY", *PARAMS]
    lines = ["-BEGIN HEADER-", "NASA POWER", "-Site Elevation = 300 m", "-END HEADER-", ",".join(header)]
    for day, rainfall in day_values:
        values = {
            "T2M_MAX": 30, "T2M_MIN": 20, "T2M": 25, "T2MDEW": 19, "RH2M": 60,
            "WS2M": 2, "PS": 100, "ALLSKY_SFC_SW_DWN": 20, "CLRSKY_SFC_SW_DWN": 25,
            "PRECTOTCORR": rainfall, "GWETROOT": 0.2, "GWETTOP": 0.3, "GWETPROF": 0.4,
        }
        lines.append(",".join(map(str, [2026, day, *(values[param] for param in PARAMS)])))
    return ("\n".join(lines) + "\n").encode()


def test_parse_filters_missing_rainfall_and_aggregates_daily_weather():
    point = {"district": "Akola", "lat": 20.5, "lon": 76.875}
    first = parse_power_response(power_payload([(180, 1.0), (181, -999)]), point)
    second = parse_power_response(power_payload([(180, 3.0)]), point | {"lat": 21.0})

    assert first.date.dt.strftime("%Y-%m-%d").tolist() == ["2026-06-29"]
    weather = aggregate_weather([first, second])
    assert weather.loc[0, "prec_power"] == 2.0
    assert weather.loc[0, "district"] == "Akola"
    assert weather.loc[0, "et0_mm"] > 0


def test_incremental_update_replaces_overlap_and_keeps_only_valid_rows(tmp_path, monkeypatch):
    point = {"district": "Akola", "lat": 20.5, "lon": 76.875}
    old = aggregate_weather([parse_power_response(power_payload([(180, 1.0)]), point)])
    weather_file = tmp_path / "weather_daily.parquet"
    old.to_parquet(weather_file, index=False)
    points_file = tmp_path / "points.json"
    points_file.write_text(json.dumps([point]), encoding="utf-8")
    replacement = parse_power_response(power_payload([(180, 2.0), (181, 0.5), (182, -999)]), point)
    monkeypatch.setattr("refresh_power_incremental.fetch_point", lambda *_: replacement)

    latest = update_weather_table(points_file, weather_file, end_date=date(2026, 7, 1))
    refreshed = pd.read_parquet(weather_file)

    assert latest == date(2026, 6, 30)
    assert refreshed.date.dt.strftime("%Y-%m-%d").tolist() == ["2026-06-29", "2026-06-30"]
    assert refreshed.loc[0, "prec_power"] == 2.0
