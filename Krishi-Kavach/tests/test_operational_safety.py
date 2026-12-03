import sys
from datetime import date
import json
from pathlib import Path

import numpy as np
import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

import chatbot  # noqa: E402
import server  # noqa: E402


@pytest.mark.parametrize(
    ("current", "expected"),
    [
        (date(2026, 5, 31), False),
        (date(2026, 6, 1), True),
        (date(2026, 7, 31), True),
        (date(2026, 8, 1), False),
    ],
)
def test_kharif_planning_window(current, expected):
    assert server.kharif_planning_open(current) is expected


def test_weather_freshness_uses_fourteen_day_advisory_horizon(monkeypatch):
    monkeypatch.setattr(server, "_weather_data_as_of", lambda: date(2026, 6, 1))

    assert server.weather_data_status(date(2026, 6, 15))["weather_data_stale"] is False
    assert server.weather_data_status(date(2026, 6, 16))["weather_data_stale"] is True


def test_stale_weather_blocks_current_advisories(monkeypatch):
    monkeypatch.setattr(server, "_weather_data_as_of", lambda: date(2026, 6, 1))

    with pytest.raises(RuntimeError, match="only available through 2026-06-01"):
        server.require_fresh_weather(date(2026, 6, 16))


def test_missing_weather_data_is_stale(monkeypatch):
    monkeypatch.setattr(server, "_weather_data_as_of", lambda: None)

    with pytest.raises(RuntimeError, match="No valid weather data"):
        server.require_fresh_weather(date(2026, 6, 15))


def test_historical_demo_uses_fixed_past_inputs_without_live_advisory_gates(monkeypatch):
    seen = {}

    def fake_recommend(farmer_input):
        seen["input"] = farmer_input
        return {
            "input": {
                "district": farmer_input.district,
                "land_area": farmer_input.land_area,
                "area_unit": farmer_input.area_unit,
                "season_year": farmer_input.season_year,
            },
            "crop_suitability": {"soybean": {"feasible": True}},
            "recommended_plan": {
                "allocation": [{"crop": "soybean", "label": "Soybean", "share": 1.0, "area": 5.0}]
            },
            "dry_spell_risk": {"data_as_of": "2026-06-30"},
        }

    monkeypatch.setattr(server, "india_today", lambda: date(2026, 12, 3))
    monkeypatch.setattr(server, "require_fresh_weather", lambda *_: pytest.fail("live freshness gate called"))
    monkeypatch.setattr(server, "require_kharif_window", lambda *_: pytest.fail("live season gate called"))
    monkeypatch.setattr(server, "ml_recommend", fake_recommend)
    server.historical_demo_result.cache_clear()
    try:
        result = server.historical_demo_result(
            "Wardha", 2, "ha", "medium", "well", "soybean", "delayed", "cautious"
        )
    finally:
        server.historical_demo_result.cache_clear()

    assert seen["input"].district == "Wardha"
    assert seen["input"].land_area == 2
    assert seen["input"].area_unit == "ha"
    assert seen["input"].soil_type == "medium_black"
    assert seen["input"].irrigation == "protective"
    assert seen["input"].previous_crop == "soybean"
    assert seen["input"].sowing_period == "late"
    assert seen["input"].risk_preference == "cautious"
    assert seen["input"].season_year == 2026
    assert seen["input"].issue_date == "2026-07-01"
    assert result["demo"]["issue_date"] == "2026-07-01"
    assert result["demo"]["data_as_of"] == "2026-06-30"
    assert result["crops"][0]["id"] == "soybean"
    assert result["demo"]["inputs"]["district"] == "Wardha"
    assert result["demo"]["inputs"]["soil"] == "medium"
    assert result["demo"]["inputs"]["water"] == "well"


@pytest.mark.parametrize(
    ("inputs", "message"),
    [
        ({"district": "Pune"}, "supported Vidarbha district"),
        ({"land_area": 0}, "land_area must be greater than 0"),
        ({"soil": "unknown"}, "supported soil type"),
        ({"water": "river"}, "supported water source"),
    ],
)
def test_historical_demo_rejects_invalid_scenario_inputs(inputs, message):
    with pytest.raises(ValueError, match=message):
        server.historical_demo_result(**inputs)


def test_historical_demo_surveillance_uses_fixed_issue_date(monkeypatch):
    seen = {}

    def fake_surveillance(data):
        seen.update(data)
        return {
            "phase": "post_sowing",
            "current_date": data["current_date"],
            "data_as_of": "2026-06-30",
            "crops": [{"crop": "soybean"}],
        }

    monkeypatch.setattr(server, "surveillance_query", fake_surveillance)
    result = server.historical_demo_surveillance({
        "district": "Wardha",
        "soil": "medium",
        "water": "well",
        "crops": ["soybean"],
        "actual_sowing_date": "2026-06-25",
    })

    assert seen["current_date"] == "2026-07-01"
    assert seen["district"] == "Wardha"
    assert seen["crops"] == ["soybean"]
    assert result["demo"] == {"issue_date": "2026-07-01", "data_as_of": "2026-06-30"}


def test_historical_demo_surveillance_rejects_client_supplied_issue_date():
    with pytest.raises(ValueError, match="Unsupported demonstration input"):
        server.historical_demo_surveillance({
            "crops": ["soybean"],
            "current_date": "2026-12-03",
        })


@pytest.mark.parametrize(
    ("sowing_date", "message"),
    [
        ("2026-05-31", "between 2026-06-01 and 2026-07-01"),
        ("2026-07-02", "between 2026-06-01 and 2026-07-01"),
        ("not-a-date", "YYYY-MM-DD"),
    ],
)
def test_historical_demo_surveillance_bounds_sowing_date(sowing_date, message):
    with pytest.raises(ValueError, match=message):
        server.historical_demo_surveillance({
            "crops": ["soybean"],
            "actual_sowing_date": sowing_date,
        })


def test_json_responses_encode_non_finite_model_values_as_null():
    safe = server._json_safe({
        "model_stat": float("nan"),
        "nested": [float("inf"), np.float32("nan"), np.int64(2), 0.5],
    })

    assert safe == {"model_stat": None, "nested": [None, None, 2, 0.5]}
    assert json.loads(json.dumps(safe, allow_nan=False)) == safe


def test_surveillance_rejects_future_dates(monkeypatch):
    monkeypatch.setattr(server, "india_today", lambda: date(2026, 6, 30))

    with pytest.raises(ValueError, match="current_date cannot be in the future"):
        server._surveillance_query_cached(
            "Akola", "black", "rain", "soybean", "2026-06-25", "2026-07-01", "auto"
        )


def test_off_season_weather_questions_do_not_claim_an_el_nino_forecast():
    response = chatbot.offline_reply("Will it rain this year?", "en", None)

    assert "can't provide a live rainfall forecast" in response
    assert "El Niño is likely" not in response


def test_chat_does_not_generate_a_second_crop_recommendation():
    profile = {"district": "akola", "soil": "black", "water": "rain", "season": "kharif"}

    response = chatbot.offline_reply("Which crop should I grow?", "en", profile)

    assert "Chat can't produce a current crop recommendation" in response
