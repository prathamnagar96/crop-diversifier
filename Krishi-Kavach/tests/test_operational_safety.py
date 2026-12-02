import sys
from datetime import date
from pathlib import Path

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
