"""KrishiKavach local server — standard library only, no installs needed.

Run:  python server.py        then open http://127.0.0.1:8000
"""

import json
import math
import subprocess
from functools import lru_cache
import importlib.util
import os
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from typing import Any, Callable, Optional

import numpy as np
import pandas as pd
import chatbot
import recommender as R

ROOT = os.path.dirname(os.path.abspath(__file__))
ML_ROOT = os.path.abspath(os.path.join(ROOT, "..",
                                        "AI-Powered-Crop-Diversification-Recommender-for-El-Ni-o-Prone-Vidarbha"))
MLFarmerInput: Optional[Callable[..., Any]] = None
ml_recommend: Optional[Callable[..., Any]] = None
try:
    sys.path.insert(0, os.path.join(ML_ROOT, "integration"))
    sys.path.insert(0, os.path.join(ML_ROOT, "preprocessing"))
    sys.path.insert(0, os.path.join(ML_ROOT, "training"))
    sys.path.insert(0, os.path.join(ML_ROOT, "inference"))
    ml_module_name = "vidarbha_ml_recommender"
    ml_spec = importlib.util.spec_from_file_location(
        ml_module_name, os.path.join(ML_ROOT, "integration", "recommender.py")
    )
    if ml_spec is None or ml_spec.loader is None:
        raise ImportError("Unable to create a loader for the ML recommendation module")
    ml_module = importlib.util.module_from_spec(ml_spec)
    sys.modules[ml_module_name] = ml_module
    ml_spec.loader.exec_module(ml_module)
    MLFarmerInput = ml_module.FarmerInput
    ml_recommend = ml_module.recommend
except (ImportError, OSError, AttributeError) as exc:
    MLFarmerInput = None
    ml_recommend = None
    ML_IMPORT_ERROR = str(exc)
else:
    ML_IMPORT_ERROR = ""

STATIC = os.path.join(ROOT, "static")
DATA = os.path.abspath(os.environ.get("KRISHI_DATA_DIR", os.path.join(ROOT, "data")))
FEEDBACK_FILE = os.path.join(DATA, "feedback.json")
PORT = int(os.environ.get("PORT", "8000"))
_CROP_STAGE_LENGTHS = {
    "soybean": (15, 15, 40, 15),
    "cotton": (30, 50, 55, 45),
    "pigeonpea": (30, 45, 60, 30),
    "minor_pulses": (20, 30, 30, 20),
    "kharif_sorghum": (20, 35, 40, 30),
    "maize": (20, 35, 40, 30),
    "rice": (30, 30, 60, 30),
    "groundnut": (25, 35, 45, 25),
}
_CROP_ALIASES = {
    "green_gram": "minor_pulses", "black_gram": "minor_pulses",
    "green gram": "minor_pulses", "black gram": "minor_pulses",
    "green gram / black gram": "minor_pulses",
    "pigeonpea (tur)": "pigeonpea", "pigeon pea": "pigeonpea",
    "kharif sorghum": "kharif_sorghum", "jowar": "kharif_sorghum",
    "paddy": "rice",
}


def _stage_for_days(crop, days):
    initial, development, midseason, late = _CROP_STAGE_LENGTHS[crop]
    if days < initial:
        return "establishment"
    if days < initial + development:
        return "vegetative"
    if days < initial + development + midseason:
        return "flowering"
    if days < initial + development + midseason + late:
        return "maturity"
    return "harvested"
# 127.0.0.1 = this computer only. Set HOST=0.0.0.0 to serve other devices / cloud (Codespaces, Render).
HOST = os.environ.get("HOST", "127.0.0.1")
CORS_ORIGINS = {origin.strip() for origin in os.environ.get("CORS_ORIGINS", "").split(",") if origin.strip()}

_lock = threading.Lock()
_ml_lock = threading.RLock()
WEATHER_AUTO_REFRESH = os.environ.get("WEATHER_AUTO_REFRESH", "").lower() in ("1", "true", "yes")
WEATHER_REFRESH_INTERVAL = max(3600, int(os.environ.get("WEATHER_REFRESH_INTERVAL_SECONDS", "86400")))
WEATHER_REFRESH_STATUS: dict[str, Optional[str]] = {
    "last_attempt": None,
    "last_success": None,
    "error": None,
}
INDIA_TIMEZONE = timezone(timedelta(hours=5, minutes=30))
MAX_WEATHER_AGE_DAYS = 14
DEMO_ISSUE_DATE = "2026-07-01"
_REQUIRED_ASSETS = (
    "data/processed/crop_panel.parquet",
    "data/processed/dmi_monthly.parquet",
    "data/processed/nino34_monthly.parquet",
    "data/processed/oni_seasonal.parquet",
    "data/processed/omi_daily.parquet",
    "data/processed/prices.parquet",
    "data/processed/rain_daily.parquet",
    "data/processed/soil_classes.parquet",
    "data/processed/soil_district.parquet",
    "data/processed/weather_daily.parquet",
    "data/external/nasa_power/points.json",
    "models/model_01/best_model.joblib",
    "models/model_01/test_predictions.csv",
    "models/model_02/jun1/best_model.joblib",
    "models/model_02/jul1/best_model.joblib",
    "models/model_03/best_model.joblib",
    "models/model_03/severe_Y10/best_model.joblib",
    "models/model_04/best_model.joblib",
)


def missing_runtime_assets():
    return [asset for asset in _REQUIRED_ASSETS if not os.path.isfile(os.path.join(ML_ROOT, asset))]


def india_today():
    return datetime.now(timezone.utc).astimezone(INDIA_TIMEZONE).date()


def kharif_planning_open(today=None):
    today = today or india_today()
    return today.month in (6, 7)


@lru_cache(maxsize=1)
def _weather_data_as_of():
    weather_path = os.path.join(ML_ROOT, "data", "processed", "weather_daily.parquet")
    if not os.path.isfile(weather_path):
        return None
    weather = pd.read_parquet(weather_path, columns=["date", "prec_power"])
    valid_dates = weather.loc[weather["prec_power"].notna(), "date"]
    return valid_dates.max().date() if not valid_dates.empty else None


def weather_data_status(today=None):
    today = today or india_today()
    with _ml_lock:
        data_as_of = _weather_data_as_of()
    age_days = (today - data_as_of).days if data_as_of else None
    return {
        "weather_data_as_of": data_as_of.isoformat() if data_as_of else None,
        "weather_data_age_days": age_days,
        "weather_data_stale": age_days is None or age_days > MAX_WEATHER_AGE_DAYS,
    }


def require_fresh_weather(today):
    status = weather_data_status(today)
    if not status["weather_data_stale"]:
        return
    data_as_of = status["weather_data_as_of"]
    if data_as_of is None:
        raise RuntimeError("No valid weather data is available. Refresh the NASA POWER dataset and try again.")
    raise RuntimeError(
        f"Weather data is only available through {data_as_of}; refresh is required before a current advisory."
    )


def require_kharif_window(today):
    if not kharif_planning_open(today):
        raise ValueError("Kharif crop planning is supported only during June and July.")


def refresh_weather_data():
    """Fetch recent NASA POWER data and atomically update the inference weather table."""
    updater = os.path.join(ML_ROOT, "preprocessing", "refresh_power_incremental.py")
    WEATHER_REFRESH_STATUS["last_attempt"] = datetime.now(timezone.utc).isoformat()
    subprocess.run([sys.executable, updater], cwd=ML_ROOT, check=True, timeout=3600)
    with _ml_lock:
        data_access = importlib.import_module("data_access")
        data_access._tables.cache_clear()
        data_access.extended_rain.cache_clear()
        data_access.quantile_maps.cache_clear()
        _weather_data_as_of.cache_clear()
        WEATHER_REFRESH_STATUS["last_success"] = datetime.now(timezone.utc).isoformat()
        WEATHER_REFRESH_STATUS["error"] = None


def _weather_refresh_loop():
    while True:
        try:
            refresh_weather_data()
        except (OSError, subprocess.SubprocessError, ImportError) as exc:
            WEATHER_REFRESH_STATUS["error"] = f"{type(exc).__name__}: {exc}"
            print(f"[weather-refresh] failed: {WEATHER_REFRESH_STATUS['error']}", flush=True)
        time.sleep(WEATHER_REFRESH_INTERVAL)


def start_weather_refresh():
    if WEATHER_AUTO_REFRESH:
        threading.Thread(target=_weather_refresh_loop, name="weather-refresh", daemon=True).start()


def ml_query(data):
    """Translate the farmer form into the validated ML decision layer."""
    recommend = ml_recommend
    if recommend is None:
        raise RuntimeError("ML recommendation engine is unavailable: " + ML_IMPORT_ERROR)
    today = india_today()
    require_kharif_window(today)
    season_year = int(data.get("season_year", today.year))
    if season_year != today.year:
        raise ValueError("Only the current year's Kharif season is supported.")
    require_fresh_weather(today)
    district = str(data.get("district", "")).strip().title()
    soil = {"black": "deep_black", "medium": "medium_black", "light": "shallow"}.get(data.get("soil"), "unknown")
    irrigation = {"rain": "none", "drip": "protective", "well": "protective", "canal": "assured"}.get(
        data.get("water"), "none")
    land_area = float(data.get("land_area", 5))
    area_unit = data.get("area_unit", "acre")
    if area_unit not in ("acre", "ha"):
        raise ValueError("area_unit must be acre or ha")
    previous = data.get("previous_crop")
    if previous in ("", "other", "none"):
        previous = None
    elif previous == "pulses":
        previous = "minor_pulses"
    sowing = {"early": "early", "normal": "normal", "delayed": "late"}.get(data.get("sowing_window"), "normal")
    with _ml_lock:
        return recommend(MLFarmerInput(
            district=district,
            land_area=land_area,
            area_unit=area_unit,
            soil_type=soil,
            irrigation=irrigation,
            previous_crop=previous,
            sowing_period=sowing,
            risk_preference=data.get("risk_preference", "balanced"),
            season_year=season_year,
        ))


def ml_for_frontend(result):
    """Add compact card fields while retaining the complete auditable ML report."""
    labels = {"soybean": "Soybean", "cotton": "Cotton", "pigeonpea": "Pigeonpea (tur)",
              "rice": "Paddy (rice)", "kharif_sorghum": "Kharif sorghum (jowar)",
              "minor_pulses": "Green gram / black gram", "maize": "Maize", "groundnut": "Groundnut"}
    suitability = result["crop_suitability"]
    crops = []
    for item in result["recommended_plan"]["allocation"]:
        detail = suitability[item["crop"]]
        crops.append({
            "id": item["crop"],
            "label": item["label"],
            "share": item["share"],
            "area": item["area"],
            "area_unit": result["input"]["area_unit"],
            "expected_k_rs_ha": detail.get("expected_net_return_k_rs_ha"),
            "worst20_k_rs_ha": detail.get("worst20pct_net_return_k_rs_ha"),
            "yield_kg_ha": detail.get("expected_yield_kg_ha"),
            "why": ("Selected for a projected expected return of Rs %.1fk/ha and "
                    "worst-20%% return of Rs %.1fk/ha." %
                    (detail.get("expected_net_return_k_rs_ha", 0), detail.get("worst20pct_net_return_k_rs_ha", 0))),
        })
    result["crops"] = crops
    result["excluded_crops"] = [
        {"id": crop, "label": labels.get(crop, crop), "reason": detail["reason"]}
        for crop, detail in suitability.items() if not detail["feasible"]
    ]
    return result


@lru_cache(maxsize=32)
def historical_demo_result(district="Akola", land_area=5.0, area_unit="acre", soil="black",
                           water="rain", previous_crop="other", sowing_window="normal",
                           risk_preference="balanced"):
    """Run the recommendation model with bounded historical demonstration inputs."""
    recommend = ml_recommend
    if recommend is None:
        raise RuntimeError("ML recommendation engine is unavailable: " + ML_IMPORT_ERROR)
    districts = {name.lower(): name for name in R.DISTRICTS}
    district_key = districts.get(str(district).strip().lower())
    if district_key is None:
        raise ValueError("Select a supported Vidarbha district")
    district = district_key.title()
    try:
        land_area = float(land_area)
    except (TypeError, ValueError):
        raise ValueError("land_area must be a positive number")
    if not 0 < land_area <= 10000:
        raise ValueError("land_area must be greater than 0 and no more than 10000")
    if area_unit not in ("acre", "ha"):
        raise ValueError("area_unit must be acre or ha")
    soil_types = {"black": "deep_black", "medium": "medium_black", "light": "shallow"}
    if soil not in soil_types:
        raise ValueError("Select a supported soil type")
    irrigation_levels = {"rain": "none", "drip": "protective", "well": "protective", "canal": "assured"}
    if water not in irrigation_levels:
        raise ValueError("Select a supported water source")
    previous_crops = {"soybean": "soybean", "cotton": "cotton", "pulses": "minor_pulses",
                      "other": None, "none": None}
    if previous_crop not in previous_crops:
        raise ValueError("Select a supported previous crop")
    sowing_periods = {"early": "early", "normal": "normal", "delayed": "late"}
    if sowing_window not in sowing_periods:
        raise ValueError("Select a supported sowing window")
    if risk_preference not in ("cautious", "balanced", "return_seeking"):
        raise ValueError("Select a supported risk preference")
    scenario = MLFarmerInput(
        district=district,
        land_area=land_area,
        area_unit=area_unit,
        soil_type=soil_types[soil],
        irrigation=irrigation_levels[water],
        previous_crop=previous_crops[previous_crop],
        sowing_period=sowing_periods[sowing_window],
        risk_preference=risk_preference,
        season_year=2026,
        issue_date=DEMO_ISSUE_DATE,
    )
    with _ml_lock:
        result = ml_for_frontend(recommend(scenario))
    result["demo"] = {
        "issue_date": DEMO_ISSUE_DATE,
        "data_as_of": result["dry_spell_risk"]["data_as_of"],
        "inputs": {
            "district": district,
            "land_area": land_area,
            "area_unit": area_unit,
            "soil": soil,
            "water": water,
            "previous_crop": previous_crop,
            "sowing_window": sowing_window,
            "risk_preference": risk_preference,
        },
    }
    return result


def historical_demo_surveillance(data):
    """Run post-sowing models against the fixed historical demonstration date."""
    allowed = {"district", "soil", "water", "crops", "actual_sowing_date"}
    if set(data) - allowed:
        raise ValueError("Unsupported demonstration input")
    crops = data.get("crops")
    if not isinstance(crops, list) or not crops or len(crops) > len(_CROP_STAGE_LENGTHS):
        raise ValueError("Select between one and eight demonstration crops")
    if any(not isinstance(crop, str) for crop in crops):
        raise ValueError("Demonstration crops must be crop names")
    for field in ("district", "soil", "water", "actual_sowing_date"):
        if field in data and not isinstance(data[field], str):
            raise ValueError(f"{field} must be a string")
    sowing_date = data.get("actual_sowing_date", "2026-06-25")
    try:
        parsed_sowing_date = date.fromisoformat(sowing_date)
    except ValueError as exc:
        raise ValueError("actual_sowing_date must use YYYY-MM-DD format") from exc
    if parsed_sowing_date.isoformat() != sowing_date:
        raise ValueError("actual_sowing_date must use YYYY-MM-DD format")
    if not date(2026, 6, 1) <= parsed_sowing_date <= date.fromisoformat(DEMO_ISSUE_DATE):
        raise ValueError("Demonstration sowing date must be between 2026-06-01 and 2026-07-01")
    result = surveillance_query({
        "district": data.get("district", "Akola"),
        "soil": data.get("soil", "black"),
        "water": data.get("water", "rain"),
        "crops": crops,
        "actual_sowing_date": sowing_date,
        "current_date": DEMO_ISSUE_DATE,
        "growth_stage": "auto",
    })
    result["demo"] = {
        "issue_date": DEMO_ISSUE_DATE,
        "data_as_of": result["data_as_of"],
    }
    return result


@lru_cache(maxsize=128)
def _surveillance_query_cached(district, soil, water, crop, actual_sowing_date, current_date, growth_stage):
    """Run the in-season Model 3 + Model 4 surveillance view for one crop."""
    recommend = ml_recommend
    if recommend is None:
        raise RuntimeError("ML recommendation engine is unavailable: " + ML_IMPORT_ERROR)
    district = str(district).strip().title()
    if district not in {"Akola", "Amravati", "Buldhana", "Washim", "Yavatmal", "Nagpur",
                        "Wardha", "Bhandara", "Gondia", "Chandrapur", "Gadchiroli"}:
        raise ValueError("Select a supported Vidarbha district")
    crop = str(crop).strip()
    crop = _CROP_ALIASES.get(crop.lower(), crop)
    if crop not in {"soybean", "cotton", "pigeonpea", "minor_pulses", "kharif_sorghum", "maize", "rice", "groundnut"}:
        raise ValueError("Unsupported in-season crop")
    current_date = str(current_date).strip()
    sowing_date = str(actual_sowing_date).strip()
    if not current_date or not sowing_date:
        raise ValueError("current_date and actual_sowing_date are required")
    try:
        sowing = pd.Timestamp(sowing_date)
        current = pd.Timestamp(current_date)
    except (TypeError, ValueError):
        raise ValueError("Dates must use YYYY-MM-DD format")
    if pd.isna(sowing) or pd.isna(current):
        raise ValueError("Dates must use YYYY-MM-DD format")
    if current < sowing:
        raise ValueError("current_date cannot be before actual_sowing_date")
    today = india_today()
    if current.date() > today:
        raise ValueError("current_date cannot be in the future")
    require_fresh_weather(current.date())
    soil = {"black": "deep_black", "medium": "medium_black", "light": "shallow"}.get(soil, "unknown")
    irrigation = {"rain": "none", "drip": "protective", "well": "protective", "canal": "assured"}.get(
        water, "none")
    with _ml_lock:
        result = recommend(MLFarmerInput(
            district=district, land_area=1, area_unit="acre", soil_type=soil, irrigation=irrigation,
            sowing_period="normal", issue_date=current_date, actual_sowing_date=sowing_date,
            selected_crop=crop, season_year=current.year,
        ))
    dry = result["dry_spell_risk"]
    water = result["soil_water"]
    days_after_sowing = (current - sowing).days
    stage = growth_stage or "auto"
    if stage == "auto":
        stage = _stage_for_days(crop, days_after_sowing)
    stage_factor = {"establishment": 1.0, "vegetative": 1.0, "flowering": 1.25,
                    "pod_filling": 1.3, "maturity": 1.1, "harvested": 0.5}.get(stage, 1.0)
    stress_probability = min(1.0, water["relative_available_water_in_14d"] < 0.3 and dry["p_ge7_consecutive_dry_days_next14"] * stage_factor)
    if stress_probability >= 0.4:
        alert = "High"
        actions = ["Apply protective supplemental irrigation if available.", "Use soil-cover mulch to slow root-zone depletion."]
    elif stress_probability >= 0.2:
        alert = "Moderate"
        actions = ["Inspect the field every 2–3 days and prepare protective irrigation.", "Prioritise mulch and weed control to conserve moisture."]
    else:
        alert = "Watch"
        actions = ["Continue field scouting and avoid unnecessary irrigation.", "Recheck after the next rainfall update."]
    return {
        "phase": "post_sowing", "district": district, "crop": crop, "growth_stage": stage,
        "actual_sowing_date": sowing_date, "current_date": current_date,
        "days_after_sowing": days_after_sowing, "alert": alert, "actions": actions,
        "dry_spell_risk": dry, "soil_water": water,
        "data_as_of": dry.get("data_as_of"),
        "model_note": "Model 3 forecasts a 7+ day dry spell over the next 14 days; Model 4 estimates crop-specific root-zone water.",
    }


def surveillance_query(data):
    crops = data.get("crops")
    if isinstance(crops, list):
        if not crops:
            raise ValueError("Select at least one planted crop")
        results = []
        for crop in crops:
            item = dict(data)
            item.pop("crops", None)
            item["crop"] = crop.get("id") if isinstance(crop, dict) else crop
            results.append(surveillance_query(item))
        return {"phase": "post_sowing", "district": results[0]["district"],
                "current_date": results[0]["current_date"], "data_as_of": results[0]["data_as_of"],
                "crops": results}
    return _surveillance_query_cached(
        data.get("district", ""), data.get("soil", "unknown"), data.get("water", "rain"),
        data.get("crop", ""), data.get("actual_sowing_date", ""),
        data.get("current_date", ""), data.get("growth_stage", "vegetative"))


def load_feedback():
    try:
        with open(FEEDBACK_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return []


def save_feedback(items):
    os.makedirs(DATA, exist_ok=True)
    tmp = FEEDBACK_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=1)
    os.replace(tmp, FEEDBACK_FILE)


def local_images():
    """Photo keys saved in static/img/<key>.jpg (used before the online copy)."""
    folder = os.path.join(STATIC, "img")
    if not os.path.isdir(folder):
        return []
    return sorted(f[:-4] for f in os.listdir(folder) if f.endswith(".jpg"))


def feedback_summary(district=None):
    items = load_feedback()
    by_crop = {}
    for it in items:
        if district and it.get("district") != district:
            continue
        s = by_crop.setdefault(it["crop"], {"count": 0, "good": 0, "quintals": 0.0})
        s["count"] += 1
        s["good"] += 1 if it.get("rating") == "good" else 0
        s["quintals"] += float(it.get("quintals") or 0)
    for s in by_crop.values():
        s["avg_quintals"] = round(s["quintals"] / s["count"], 1) if s["count"] else 0
        del s["quintals"]
    total = sum(1 for it in items if not district or it.get("district") == district)
    return {"total": total, "all_total": len(items), "by_crop": by_crop}


def _json_safe(value):
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, fmt, *args):
        print("[%s] %s" % (time.strftime("%H:%M:%S"), fmt % args))

    # ---- helpers
    def _json(self, obj, status=200):
        body = json.dumps(_json_safe(obj), ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        origin = self.headers.get("Origin")
        if origin is not None and ("*" in CORS_ORIGINS or origin in CORS_ORIGINS):
            self.send_header("Access-Control-Allow-Origin", "*" if "*" in CORS_ORIGINS else origin)
            self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        if self.path.startswith("/api/"):
            origin = self.headers.get("Origin")
            if origin is None or ("*" not in CORS_ORIGINS and origin not in CORS_ORIGINS):
                self.send_error(403)
                return
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*" if "*" in CORS_ORIGINS else origin)
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            return
        self.send_error(404)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def end_headers(self):
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    # ---- routes
    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/health":
            missing = missing_runtime_assets()
            ready = ml_recommend is not None and not missing
            return self._json({
                "status": "ok" if ready else "unavailable",
                "service": "krishikavach-api",
                "models_available": ready,
                "missing_assets": missing,
                "model_import_error": ML_IMPORT_ERROR,
                **weather_data_status(),
                "kharif_planning_open": kharif_planning_open(),
                "weather_refresh_enabled": WEATHER_AUTO_REFRESH,
                "weather_refresh": WEATHER_REFRESH_STATUS,
            }, 200 if ready else 503)
        if url.path == "/api/meta":
            return self._json({
                **weather_data_status(),
                "kharif_planning_open": kharif_planning_open(),
                "districts": {k: {l: v[l] for l in ("en", "mr", "hi")} | {"normal_rain": v["normal_rain"]}
                              for k, v in R.DISTRICTS.items()},
                "crops": {k: {"name": c["name"], "season": c["season"], "tips": c["tips"],
                              "sow": c["sow"], "harvest": c["harvest"], "days": c["days"]}
                          for k, c in R.CROPS.items()},
                "chat_mode": chatbot.mode(),
                "local_images": local_images(),
            })
        if url.path == "/api/feedback/summary":
            q = dict(p.split("=", 1) for p in url.query.split("&") if "=" in p)
            return self._json(feedback_summary(q.get("district")))
        if url.path.startswith("/api/"):
            return self._json({"error": "not found"}, 404)
        return super().do_GET()

    def do_POST(self):
        url = urlparse(self.path)
        try:
            data = self._body()
        except (ValueError, json.JSONDecodeError):
            return self._json({"error": "bad json"}, 400)
        if not isinstance(data, dict):
            return self._json({"error": "request body must be a JSON object"}, 400)

        if url.path == "/api/recommend":
            try:
                res = ml_for_frontend(ml_query(data))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except RuntimeError as e:
                return self._json({"error": str(e)}, 503)
            return self._json(res)

        if url.path == "/api/demo/recommend":
            try:
                allowed = {"district", "land_area", "area_unit", "soil", "water",
                           "previous_crop", "sowing_window", "risk_preference"}
                if set(data) - allowed:
                    return self._json({"error": "Unsupported demonstration input"}, 400)
                if any(not isinstance(value, (str, int, float)) or isinstance(value, bool)
                       for value in data.values()):
                    return self._json({"error": "Demonstration inputs must be scalar values"}, 400)
                return self._json(historical_demo_result(
                    district=data.get("district", "Akola"),
                    land_area=data.get("land_area", 5),
                    area_unit=data.get("area_unit", "acre"),
                    soil=data.get("soil", "black"),
                    water=data.get("water", "rain"),
                    previous_crop=data.get("previous_crop", "other"),
                    sowing_window=data.get("sowing_window", "normal"),
                    risk_preference=data.get("risk_preference", "balanced"),
                ))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except (RuntimeError, KeyError) as e:
                return self._json({"error": str(e)}, 503)

        if url.path == "/api/demo/surveillance":
            try:
                return self._json(historical_demo_surveillance(data))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except (RuntimeError, KeyError) as e:
                return self._json({"error": str(e)}, 503)

        if url.path == "/api/surveillance":
            try:
                return self._json(surveillance_query(data))
            except ValueError as e:
                return self._json({"error": str(e)}, 400)
            except (RuntimeError, KeyError) as e:
                return self._json({"error": str(e)}, 503)

        if url.path == "/api/chat":
            res = chatbot.reply(data.get("message", ""), data.get("lang", "mr"),
                                data.get("profile"), data.get("history"))
            return self._json(res)

        if url.path == "/api/feedback":
            crop = data.get("crop")
            if crop not in R.CROPS or data.get("rating") not in ("good", "okay", "bad"):
                return self._json({"error": "bad input"}, 400)
            item = {
                "crop": crop,
                "district": data.get("district") if data.get("district") in R.DISTRICTS else None,
                "quintals": max(0.0, min(100.0, float(data.get("quintals") or 0))),
                "rating": data["rating"],
                "season": data.get("season"),
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            with _lock:
                items = load_feedback()
                items.append(item)
                save_feedback(items)
            return self._json({"ok": True, "summary": feedback_summary(item["district"])})

        return self._json({"error": "not found"}, 404)


if __name__ == "__main__":
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    start_weather_refresh()
    print(f"KrishiKavach running at http://{HOST}:{PORT}  (chatbot mode: {chatbot.mode()})", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
