from __future__ import annotations

import calendar
import json
import math
import os
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import holidays
import joblib
import numpy as np
import pandas as pd
import requests
import shap
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pymongo import DESCENDING, MongoClient
from sklearn.linear_model import LinearRegression

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from api.schedule_service import (
    estimate_wait_and_next_bus,
    find_upcoming_buses,
    get_trips_for_date,
    load_schedules,
)
from ml.features import (
    CROWD_LABELS,
    FEATURE_COLUMNS,
    ROUTE_IDS,
    build_feature_frame,
    explain_shap_contributions,
)
from ml.train import generate_synthetic_snapshots, train_and_evaluate 

load_dotenv()

PH_TZ = timezone(timedelta(hours=8))
MODELS_DIR = PROJECT_ROOT / "ml" / "models"
OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"

LOCATIONS: dict[str, dict[str, Any]] = {
    "lingayen": {"name": "Lingayen Terminal, Pangasinan", "lat": 16.0217, "lon": 120.2314},
    "cubao": {"name": "Cubao, Quezon City", "lat": 14.6178, "lon": 121.0572},
    "pasay": {"name": "Pasay Terminal / Rotonda", "lat": 14.5378, "lon": 121.0014},
}

ROUTE_META: dict[str, dict[str, str]] = {
    "lingayen-to-cubao": {
        "origin_key": "lingayen",
        "dest_key": "cubao",
        "label": "Lingayen → Cubao",
        "origin": "Lingayen Terminal, Pangasinan",
        "destination": "Cubao, Quezon City",
    },
    "cubao-to-lingayen": {
        "origin_key": "cubao",
        "dest_key": "lingayen",
        "label": "Cubao → Lingayen",
        "origin": "Cubao, Quezon City",
        "destination": "Lingayen Terminal, Pangasinan",
    },
    "lingayen-to-pasay": {
        "origin_key": "lingayen",
        "dest_key": "pasay",
        "label": "Lingayen → Pasay",
        "origin": "Lingayen Terminal, Pangasinan",
        "destination": "Pasay Terminal / Rotonda",
    },
    "pasay-to-lingayen": {
        "origin_key": "pasay",
        "dest_key": "lingayen",
        "label": "Pasay → Lingayen",
        "origin": "Pasay Terminal / Rotonda",
        "destination": "Lingayen Terminal, Pangasinan",
    },
}

# Shared app state populated on startup
STATE: dict[str, Any] = {
    "duration_model": None,
    "crowd_model": None,
    "shap_explainer": None,
    "metrics": {},
    "schedules": {},
    "mongo_client": None,
    "weather_cache": {},
    "rate_limits": {},
}


def _get_client_ip(request: Request) -> str:
    """Extract client IP safely behind reverse proxies like Render."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _enforce_rate_limit(
    bucket: str,
    request: Request,
    max_requests: int,
    window_seconds: int = 600,
) -> None:
    """Sliding-window in-memory per-IP rate limiter."""
    now_ts = time.time()
    cutoff = now_ts - window_seconds
    key = (bucket, _get_client_ip(request))
    hits = [ts for ts in STATE["rate_limits"].get(key, []) if ts > cutoff]
    if len(hits) >= max_requests:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please wait a few minutes and try again.",
        )
    hits.append(now_ts)
    STATE["rate_limits"][key] = hits
    if len(STATE["rate_limits"]) > 2000:
        STATE["rate_limits"] = {
            k: [t for t in v if t > cutoff]
            for k, v in STATE["rate_limits"].items()
            if any(t > cutoff for t in v)
        }

# Response Models
class PredictRequest(BaseModel):
    route_id: str = Field(..., examples=["lingayen-to-cubao"])
    offsets_minutes: list[int] = Field(
        default=[0, 30, 60, 120],
        max_length=12,
        description="Departure offsets in minutes from now (e.g. Now, +30m, +1h, +2h).",
    )


class TripsRequest(BaseModel):
    route_id: str = Field(..., examples=["lingayen-to-pasay"])
    date: str | None = Field(
        default=None,
        description="Target date in YYYY-MM-DD (PH time), up to 7 days ahead. Defaults to today.",
    )


class LocationEtaRequest(BaseModel):
    route_id: str = Field(..., examples=["lingayen-to-pasay"])
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    query: str | None = Field(default=None, max_length=120, examples=["Aguilar, Pangasinan"])


class ReportRequest(BaseModel):
    route_id: str = Field(..., examples=["lingayen-to-cubao"])
    terminal_wait_minutes: int = Field(..., ge=0, le=300, examples=[25])
    crowd_level: int = Field(..., ge=1, le=5, description="1 = Empty, 5 = Packed", examples=[4])
    bus_line: str = Field(default="Victory Liner", max_length=60)
    note: str = Field(default="", max_length=240)

# Helpers: Calendar, Weather Forecast (cached 15 mins), MongoDB

def _get_ph_calendar_flags(dt_ph: datetime) -> dict[str, Any]:
    day = dt_ph.day
    last_day = calendar.monthrange(dt_ph.year, dt_ph.month)[1]
    is_payday = day in (14, 15, 29, 30, 31) or day == last_day
    ph_holidays = holidays.country_holidays("PH", years=[dt_ph.year])
    return {
        "local_hour": dt_ph.hour,
        "day_of_week": dt_ph.weekday(),
        "is_weekend": dt_ph.weekday() >= 5,
        "is_payday": is_payday,
        "is_ph_holiday": dt_ph.date() in ph_holidays,
    }


def _fetch_city_hourly_weather(city_key: str) -> dict[str, dict[str, Any]]:
    cache = STATE["weather_cache"].get(city_key)
    now_ts = time.time()
    if cache and (now_ts - cache["fetched_at"] < 900):
        return cache["hourly"]

    loc = LOCATIONS[city_key]
    try:
        resp = requests.get(
            OPEN_METEO_URL,
            params={
                "latitude": loc["lat"],
                "longitude": loc["lon"],
                "hourly": "rain,weather_code",
                "timezone": "Asia/Manila",
                "forecast_days": 7,
            },
            timeout=8,
        )
        resp.raise_for_status()
        hourly = resp.json().get("hourly", {})
        times = hourly.get("time", [])
        rains = hourly.get("rain", [])
        codes = hourly.get("weather_code", [])

        by_hour = {
            t: {"rain_mm": float(r or 0.0), "weather_code": int(c or 0)}
            for t, r, c in zip(times, rains, codes)
        }
        STATE["weather_cache"][city_key] = {"fetched_at": now_ts, "hourly": by_hour}
        return by_hour
    except Exception:
        # Graceful offline fallback so /predict never crashes if Open-Meteo is unreachable
        return cache["hourly"] if cache else {}


def _weather_for_slot(city_key: str, dt_ph: datetime) -> dict[str, Any]:
    hourly = _fetch_city_hourly_weather(city_key)
    hour_key = dt_ph.strftime("%Y-%m-%dT%H:00")
    return hourly.get(hour_key, {"rain_mm": 0.0, "weather_code": 0})


def _get_mongo_db():
    client = STATE.get("mongo_client")
    if client is None:
        return None
    db_name = os.getenv("MONGODB_DB_NAME", "larga")
    return client[db_name]


def _format_offset_label(offset_mins: int) -> str:
    if offset_mins == 0:
        return "Now"
    if offset_mins % 60 == 0:
        return f"+{offset_mins // 60}h"
    return f"+{offset_mins}m"

# App Startup & Lifespan
def _load_models_and_resources() -> None:
    duration_path = MODELS_DIR / "duration_model.joblib"
    crowd_path = MODELS_DIR / "crowd_model.joblib"
    metrics_path = MODELS_DIR / "metrics.json"

    # Auto-bootstrap models on a fresh cloud deployment
    if not duration_path.exists() or not crowd_path.exists():
        print("[startup] Trained model files not found — bootstrapping with synthetic data...")
        df_boot = generate_synthetic_snapshots(days=21)
        train_and_evaluate(df_boot, data_source="synthetic_bootstrap")

    duration_model = joblib.load(duration_path)
    crowd_model = joblib.load(crowd_path)
    metrics = json.loads(metrics_path.read_text(encoding="utf-8")) if metrics_path.exists() else {}

    # Build SHAP explainer once at startup
    if isinstance(duration_model, LinearRegression):
        bg_df = generate_synthetic_snapshots(days=4)
        bg_X = build_feature_frame(bg_df).sample(n=100, random_state=42)
        explainer = shap.LinearExplainer(duration_model, bg_X)
    else:
        explainer = shap.TreeExplainer(duration_model)

    STATE["duration_model"] = duration_model
    STATE["crowd_model"] = crowd_model
    STATE["shap_explainer"] = explainer
    STATE["metrics"] = metrics
    STATE["schedules"] = load_schedules()

    mongodb_uri = os.getenv("MONGODB_URI")
    if mongodb_uri and "your_mongodb_atlas" not in mongodb_uri:
        try:
            STATE["mongo_client"] = MongoClient(mongodb_uri, serverSelectionTimeoutMS=8000)
        except Exception as exc:
            print(f"[startup] Warning: MongoDB connection failed ({exc}); running without DB.")
            STATE["mongo_client"] = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    _load_models_and_resources()
    yield
    client = STATE.get("mongo_client")
    if client is not None:
        client.close()


app = FastAPI(
    title="Larga Commute Forecaster API",
    description="AI-powered travel time, Victory Liner wait time, crowd level & SHAP explanations for Pangasinan <-> Metro Manila bus routes.",
    version="1.0.0",
    lifespan=lifespan,
)

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# Endpoints
@app.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "model_loaded": STATE["duration_model"] is not None,
        "best_duration_model": STATE["metrics"].get("best_duration_model"),
        "data_source": STATE["metrics"].get("data_source"),
        "dataset_rows": STATE["metrics"].get("dataset_rows"),
        "mongodb_configured": STATE["mongo_client"] is not None,
    }


@app.get("/routes")
def list_routes() -> dict[str, Any]:
    """Return all 4 tracked corridors with their Victory Liner schedule summary."""
    now_ph = datetime.now(PH_TZ)
    schedules = STATE["schedules"]
    items = []
    for route_id in ROUTE_IDS:
        meta = ROUTE_META[route_id]
        upcoming = find_upcoming_buses(route_id, now_ph, schedules, limit=2)
        total_trips = len(schedules["routes"][route_id]["trips"])
        items.append(
            {
                "route_id": route_id,
                "label": meta["label"],
                "origin": meta["origin"],
                "destination": meta["destination"],
                "daily_trips": total_trips,
                "next_bus": upcoming[0] if upcoming else None,
            }
        )
    return {
        "operator": schedules.get("operator", "Victory Liner"),
        "current_time_ph": now_ph.strftime("%Y-%m-%d %I:%M %p"),
        "routes": items,
    }


@app.post("/predict")
def predict(req: PredictRequest) -> dict[str, Any]:
    """Forecast travel time, Victory Liner wait time, crowd level, and SHAP reasons."""
    if req.route_id not in ROUTE_META:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown route_id '{req.route_id}'. Choose one of: {ROUTE_IDS}",
        )

    meta = ROUTE_META[req.route_id]
    now_ph = datetime.now(PH_TZ)
    offsets = sorted(set(o for o in req.offsets_minutes if 0 <= o <= 720)) or [0, 30, 60, 120]

    raw_rows: list[dict[str, Any]] = []
    slot_datetimes: list[datetime] = []

    for offset in offsets:
        depart_ph = now_ph + timedelta(minutes=offset)
        slot_datetimes.append(depart_ph)
        cal = _get_ph_calendar_flags(depart_ph)
        origin_wx = _weather_for_slot(meta["origin_key"], depart_ph)
        dest_wx = _weather_for_slot(meta["dest_key"], depart_ph)

        raw_rows.append(
            {
                "route_id": req.route_id,
                **cal,
                "origin_rain_mm": origin_wx["rain_mm"],
                "origin_weather_code": origin_wx["weather_code"],
                "dest_rain_mm": dest_wx["rain_mm"],
                "dest_weather_code": dest_wx["weather_code"],
            }
        )

    feature_df = build_feature_frame(pd.DataFrame(raw_rows))
    duration_preds = STATE["duration_model"].predict(feature_df)
    crowd_preds = STATE["crowd_model"].predict(feature_df)
    shap_values = STATE["shap_explainer"].shap_values(feature_df)

    forecasts: list[dict[str, Any]] = []
    for i, offset in enumerate(offsets):
        depart_ph = slot_datetimes[i]
        crowd_idx = int(crowd_preds[i])
        crowd_label = CROWD_LABELS[crowd_idx]

        sched_info = estimate_wait_and_next_bus(
            route_id=req.route_id,
            depart_ph=depart_ph,
            crowd_label=crowd_label,
            schedules=STATE["schedules"],
        )

        base_travel_mins = float(duration_preds[i])
        adjusted_travel_mins = round(
            max(150.0, base_travel_mins + sched_info["express_adjustment_minutes"]), 1
        )
        wait_mins = sched_info["wait_minutes"]
        total_mins = round(adjusted_travel_mins + wait_mins, 1)

        reasons = explain_shap_contributions(shap_values[i], raw_rows[i], top_k=3)
        if sched_info["schedule_note"]:
            reasons = [sched_info["schedule_note"], *reasons[:2]]

        eta_ph = depart_ph + timedelta(minutes=total_mins)

        forecasts.append(
            {
                "offset_minutes": offset,
                "slot_label": _format_offset_label(offset),
                "departure_time_ph": depart_ph.strftime("%I:%M %p").lstrip("0"),
                "estimated_arrival_ph": eta_ph.strftime("%I:%M %p").lstrip("0"),
                "travel_minutes": adjusted_travel_mins,
                "wait_minutes": wait_mins,
                "total_minutes": total_mins,
                "crowd_level": crowd_label,
                "crowd_score": crowd_idx + 1,  # 1=Light, 2=Moderate, 3=Packed
                "next_bus": sched_info["next_bus"],
                "upcoming_buses": sched_info["upcoming_buses"],
                "weather": {
                    "origin_rain_mm": raw_rows[i]["origin_rain_mm"],
                    "dest_rain_mm": raw_rows[i]["dest_rain_mm"],
                },
                "reasons": reasons,
                "is_recommended": False,
            }
        )

    # Mark the slot with the lowest total door-to-door time as recommended
    best_idx = int(np.argmin([f["total_minutes"] for f in forecasts]))
    forecasts[best_idx]["is_recommended"] = True

    return {
        "route_id": req.route_id,
        "label": meta["label"],
        "origin": meta["origin"],
        "destination": meta["destination"],
        "generated_at_ph": now_ph.strftime("%Y-%m-%d %I:%M %p"),
        "model_info": {
            "model": STATE["metrics"].get("best_duration_model", "unknown"),
            "data_source": STATE["metrics"].get("data_source", "unknown"),
        },
        "recommended_slot": forecasts[best_idx]["slot_label"],
        "forecasts": forecasts,
    }


@app.post("/report")
def submit_report(req: ReportRequest, request: Request) -> dict[str, Any]:
    """Save a 1-tap commuter wait-time & crowd report to MongoDB Atlas."""
    _enforce_rate_limit("report", request, max_requests=5, window_seconds=600)
    if req.route_id not in ROUTE_META:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown route_id '{req.route_id}'. Choose one of: {ROUTE_IDS}",
        )

    db = _get_mongo_db()
    if db is None:
        raise HTTPException(
            status_code=503,
            detail="MongoDB is not configured on this server (missing MONGODB_URI).",
        )

    doc = {
        "route_id": req.route_id,
        "timestamp_utc": datetime.now(timezone.utc).replace(microsecond=0),
        "terminal_wait_minutes": req.terminal_wait_minutes,
        "crowd_level": req.crowd_level,
        "bus_line": req.bus_line.strip() or "Victory Liner",
        "note": req.note.strip(),
    }
    result = db["commuter_reports"].insert_one(doc)
    return {
        "status": "saved",
        "report_id": str(result.inserted_id),
        "route_id": req.route_id,
    }


@app.get("/reports/{route_id}")
def get_recent_reports(route_id: str, limit: int = 5) -> dict[str, Any]:
    """Return the most recent crowdsourced commuter reports for a route."""
    if route_id not in ROUTE_META:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown route_id '{route_id}'. Choose one of: {ROUTE_IDS}",
        )

    db = _get_mongo_db()
    if db is None:
        return {"route_id": route_id, "reports": []}

    cursor = (
        db["commuter_reports"]
        .find({"route_id": route_id}, {"_id": 0})
        .sort("timestamp_utc", DESCENDING)
        .limit(min(max(limit, 1), 20))
    )
    reports = []
    for doc in cursor:
        ts = doc.get("timestamp_utc")
        if isinstance(ts, datetime):
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            doc["timestamp_ph"] = ts.astimezone(PH_TZ).strftime("%b %d, %I:%M %p")
            doc["timestamp_utc"] = ts.isoformat().replace("+00:00", "Z")
        reports.append(doc)

    return {"route_id": route_id, "reports": reports}


# ---------------------------------------------------------------------------
# Phase 4 Helpers & Endpoints: Victory Liner Trip Forecasts + Location ETA
# ---------------------------------------------------------------------------
PH_PLACES: dict[str, tuple[str, float, float]] = {
    "aguilar": ("Aguilar, Pangasinan", 15.8902, 120.2400),
    "lingayen": ("Lingayen, Pangasinan", 16.0217, 120.2314),
    "binmaley": ("Binmaley, Pangasinan", 16.0315, 120.2683),
    "bugallon": ("Bugallon, Pangasinan", 15.9554, 120.2179),
    "labrador": ("Labrador, Pangasinan", 16.0268, 120.1449),
    "sual": ("Sual, Pangasinan", 16.0660, 120.0956),
    "san carlos": ("San Carlos City, Pangasinan", 15.9285, 120.3487),
    "dagupan": ("Dagupan City, Pangasinan", 16.0433, 120.3333),
    "calasiao": ("Calasiao, Pangasinan", 16.0124, 120.3574),
    "mangatarem": ("Mangatarem, Pangasinan", 15.7876, 120.2925),
    "alaminos": ("Alaminos, Pangasinan", 16.1505, 119.9857),
    "bolinao": ("Bolinao, Pangasinan", 16.3894, 119.8901),
    "urdaneta": ("Urdaneta, Pangasinan", 15.9761, 120.5710),
    "cubao": ("Cubao, Quezon City", 14.6178, 121.0572),
    "quezon city": ("Quezon City", 14.6760, 121.0437),
    "pasay": ("Pasay City", 14.5378, 121.0014),
    "makati": ("Makati City", 14.5547, 121.0244),
    "bgc": ("BGC, Taguig", 14.5508, 121.0507),
    "taguig": ("Taguig City", 14.5176, 121.0509),
    "manila": ("Manila", 14.5995, 120.9842),
    "mandaluyong": ("Mandaluyong", 14.5794, 121.0359),
    "ortigas": ("Ortigas, Pasig", 14.5869, 121.0614),
    "alabang": ("Alabang, Muntinlupa", 14.4167, 121.0439),
}


def _weather_short_label(rain_mm: float, code: int) -> str:
    if rain_mm >= 4.0 or code >= 65:
        return "Heavy rain"
    if rain_mm >= 0.5 or code >= 61:
        return "Light rain"
    if code >= 2:
        return "Cloudy"
    return "Dry"


def _concise_shap_tags(
    shap_vec: np.ndarray,
    service_type: str,
    origin_rain: float,
    dest_rain: float,
    is_last_trip: bool = False,
) -> list[dict[str, str]]:
    """Return 2-3 ultra-scannable tags (no wordy sentences) for mobile trip cards."""
    by_name = dict(zip(FEATURE_COLUMNS, shap_vec))
    tags: list[dict[str, str]] = []

    if service_type == "Express":
        tags.append({"text": "-20m Express", "tone": "good"})

    time_impact = round(float(by_name["hour_sin"] + by_name["hour_cos"] + by_name["is_rush_hour"]))
    exodus_impact = round(float(by_name["is_provincial_exodus"]))
    payday_impact = round(float(by_name["is_payday"]))
    rain_impact = round(
        float(
            by_name["origin_rain_mm"]
            + by_name["origin_is_rainy"]
            + by_name["dest_rain_mm"]
            + by_name["dest_is_rainy"]
        )
    )

    if exodus_impact >= 4:
        tags.append({"text": f"+{exodus_impact}m Rush wave", "tone": "warn"})
    elif time_impact >= 3:
        tags.append({"text": f"+{time_impact}m Rush", "tone": "warn"})
    elif time_impact <= -3:
        tags.append({"text": f"{time_impact}m Off-peak", "tone": "good"})

    if payday_impact >= 3:
        tags.append({"text": f"+{payday_impact}m Payday", "tone": "warn"})

    if rain_impact >= 2 or (origin_rain > 0.2 or dest_rain > 0.2):
        tags.append({"text": f"+{max(2, rain_impact)}m Rain", "tone": "warn"})
    elif len(tags) < 3:
        tags.append({"text": "Dry roads", "tone": "good"})

    if is_last_trip and len(tags) < 3:
        tags.append({"text": "Last trip", "tone": "warn"})
    elif service_type != "Express" and len(tags) < 3:
        tags.append({"text": "Inner stops", "tone": "neutral"})

    return tags[:3]


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


@app.post("/trips")
def forecast_trips(req: TripsRequest) -> dict[str, Any]:
    """
    Forecast upcoming Victory Liner departures for a route on a target date (up to 7 days ahead).
    Powers the main mobile & desktop trip cards.
    """
    if req.route_id not in ROUTE_META:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown route_id '{req.route_id}'. Choose one of: {ROUTE_IDS}",
        )

    meta = ROUTE_META[req.route_id]
    now_ph = datetime.now(PH_TZ)
    try:
        date_str, scheduled_trips = get_trips_for_date(
            route_id=req.route_id,
            target_date_str=req.date,
            now_ph=now_ph,
            schedules=STATE["schedules"],
        )
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Expected YYYY-MM-DD.")

    target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    day_diff = (target_date - now_ph.date()).days
    if day_diff < 0 or day_diff > 7:
        raise HTTPException(
            status_code=400,
            detail="Date must be between today and 7 days ahead (PH time).",
        )
    if day_diff == 0:
        date_label = f"Today, {target_date.strftime('%b %d')}"
    elif day_diff == 1:
        date_label = f"Tomorrow, {target_date.strftime('%b %d')}"
    else:
        date_label = target_date.strftime("%a, %b %d")

    # For Today, show live weather right now; for future days, show first trip's forecast
    ref_dt = now_ph if day_diff == 0 else (scheduled_trips[0]["depart_dt"] if scheduled_trips else now_ph)
    origin_wx_now = _weather_for_slot(meta["origin_key"], ref_dt)
    dest_wx_now = _weather_for_slot(meta["dest_key"], ref_dt)

    if not scheduled_trips:
        return {
            "route_id": req.route_id,
            "label": meta["label"],
            "origin": meta["origin"],
            "destination": meta["destination"],
            "date": date_str,
            "date_label": date_label,
            "weather": {
                "origin": {
                    "label": _weather_short_label(origin_wx_now["rain_mm"], origin_wx_now["weather_code"]),
                    "rain_mm": origin_wx_now["rain_mm"],
                },
                "destination": {
                    "label": _weather_short_label(dest_wx_now["rain_mm"], dest_wx_now["weather_code"]),
                    "rain_mm": dest_wx_now["rain_mm"],
                },
            },
            "model_info": {
                "model": STATE["metrics"].get("best_duration_model", "LightGBM"),
                "data_source": STATE["metrics"].get("data_source", "synthetic_bootstrap"),
                "dataset_rows": STATE["metrics"].get("dataset_rows", 0),
            },
            "trips": [],
        }

    raw_rows: list[dict[str, Any]] = []
    for trip in scheduled_trips:
        dep_dt = trip["depart_dt"]
        cal = _get_ph_calendar_flags(dep_dt)
        owx = _weather_for_slot(meta["origin_key"], dep_dt)
        dwx = _weather_for_slot(meta["dest_key"], dep_dt)
        raw_rows.append(
            {
                "route_id": req.route_id,
                **cal,
                "origin_rain_mm": owx["rain_mm"],
                "origin_weather_code": owx["weather_code"],
                "dest_rain_mm": dwx["rain_mm"],
                "dest_weather_code": dwx["weather_code"],
            }
        )

    feature_df = build_feature_frame(pd.DataFrame(raw_rows))
    duration_preds = STATE["duration_model"].predict(feature_df)
    crowd_preds = STATE["crowd_model"].predict(feature_df)
    shap_values = STATE["shap_explainer"].shap_values(feature_df)

    # Identify last trip of the day for helpful badge
    all_day_trips = STATE["schedules"]["routes"][req.route_id]["trips"]
    last_trip_time = all_day_trips[-1]["time"] if all_day_trips else ""

    trips_out: list[dict[str, Any]] = []
    for i, trip in enumerate(scheduled_trips):
        dep_dt = trip["depart_dt"]
        crowd_label = CROWD_LABELS[int(crowd_preds[i])]
        express_adj = -20.0 if trip["service_type"] == "Express" else 0.0
        road_mins = int(round(max(165.0, float(duration_preds[i]) + express_adj)))
        arr_dt = dep_dt + timedelta(minutes=road_mins)
        early_buffer = 25 if crowd_label == "Packed" else (15 if crowd_label == "Moderate" else 10)

        tags = _concise_shap_tags(
            shap_vec=shap_values[i],
            service_type=trip["service_type"],
            origin_rain=raw_rows[i]["origin_rain_mm"],
            dest_rain=raw_rows[i]["dest_rain_mm"],
            is_last_trip=(trip["time_24h"] == last_trip_time),
        )

        trips_out.append(
            {
                "time_24h": trip["time_24h"],
                "time_12h": trip["time_12h"],
                "arrival_12h": arr_dt.strftime("%I:%M %p").lstrip("0"),
                "road_minutes": road_mins,
                "bus_class": "2x2" if trip["bus_class"] == "2x2 Class" else trip["bus_class"],
                "service_type": trip["service_type"],
                "fare_regular_php": trip["fare_regular_php"],
                "fare_discounted_php": trip["fare_discounted_php"],
                "crowd_level": crowd_label,
                "early_buffer_minutes": early_buffer,
                "tags": tags,
                "is_best": False,
            }
        )

    # Mark the fastest trip among the first 5 upcoming options as "Best"
    window = trips_out[: min(5, len(trips_out))]
    best_local_idx = int(np.argmin([t["road_minutes"] for t in window]))
    trips_out[best_local_idx]["is_best"] = True

    return {
        "route_id": req.route_id,
        "label": meta["label"],
        "origin": meta["origin"],
        "destination": meta["destination"],
        "date": date_str,
        "date_label": date_label,
        "weather": {
            "origin": {
                "label": _weather_short_label(origin_wx_now["rain_mm"], origin_wx_now["weather_code"]),
                "rain_mm": origin_wx_now["rain_mm"],
            },
            "destination": {
                "label": _weather_short_label(dest_wx_now["rain_mm"], dest_wx_now["weather_code"]),
                "rain_mm": dest_wx_now["rain_mm"],
            },
        },
        "model_info": {
            "model": STATE["metrics"].get("best_duration_model", "LightGBM"),
            "data_source": STATE["metrics"].get("data_source", "synthetic_bootstrap"),
            "dataset_rows": STATE["metrics"].get("dataset_rows", 0),
        },
        "trips": trips_out,
    }


@app.post("/location-eta")
def location_eta(req: LocationEtaRequest, request: Request) -> dict[str, Any]:
    """
    Estimate drive time from a user's GPS coordinates or typed PH town/address
    to the departure terminal of `route_id` using TomTom Routing API (with fallback).
    """
    _enforce_rate_limit("location_eta", request, max_requests=20, window_seconds=600)
    if req.route_id not in ROUTE_META:
        raise HTTPException(status_code=400, detail=f"Unknown route_id '{req.route_id}'.")

    origin_terminal = LOCATIONS[ROUTE_META[req.route_id]["origin_key"]]
    tomtom_key = os.getenv("TOMTOM_API_KEY")
    if tomtom_key and "your_tomtom_api_key" in tomtom_key:
        tomtom_key = None

    user_lat, user_lon = req.lat, req.lon
    place_label = "Current location"

    if (user_lat is None or user_lon is None) and req.query:
        q_clean = req.query.strip().lower()
        matched = None
        for key, val in PH_PLACES.items():
            if key in q_clean:
                matched = val
                break

        if matched:
            place_label, user_lat, user_lon = matched
        elif tomtom_key:
            try:
                geo_url = f"https://api.tomtom.com/search/2/geocode/{requests.utils.quote(req.query.strip(), safe='')}.json"
                gresp = requests.get(
                    geo_url,
                    params={"key": tomtom_key, "countrySet": "PH", "limit": 1},
                    timeout=8,
                )
                gresp.raise_for_status()
                results = gresp.json().get("results", [])
                if results:
                    pos = results[0]["position"]
                    user_lat, user_lon = float(pos["lat"]), float(pos["lon"])
                    addr = results[0].get("address", {})
                    place_label = addr.get("municipality") or addr.get("freeformAddress") or req.query.strip()
            except Exception:
                pass

    if user_lat is None or user_lon is None:
        raise HTTPException(
            status_code=400,
            detail="Could not locate that address. Try a PH town/city name (e.g. Aguilar, Binmaley, Makati) or tap GPS.",
        )

    # Calculate drive time via TomTom Routing API (fallback to distance-based estimate)
    minutes_to_terminal: int | None = None
    distance_km: float | None = None
    if tomtom_key:
        try:
            url = (
                f"https://api.tomtom.com/routing/1/calculateRoute/"
                f"{user_lat},{user_lon}:{origin_terminal['lat']},{origin_terminal['lon']}/json"
            )
            rresp = requests.get(
                url,
                params={"key": tomtom_key, "traffic": "true", "travelMode": "car"},
                timeout=8,
            )
            rresp.raise_for_status()
            routes = rresp.json().get("routes", [])
            if routes:
                summary = routes[0]["summary"]
                minutes_to_terminal = max(3, int(round(summary["travelTimeInSeconds"] / 60.0)))
                distance_km = round(summary["lengthInMeters"] / 1000.0, 1)
        except Exception:
            pass

    if minutes_to_terminal is None:
        dist = _haversine_km(user_lat, user_lon, origin_terminal["lat"], origin_terminal["lon"])
        distance_km = round(dist * 1.25, 1)
        minutes_to_terminal = max(5, int(round((distance_km / 35.0) * 60.0)))

    return {
        "label": place_label,
        "terminal": origin_terminal["name"],
        "minutes_to_terminal": minutes_to_terminal,
        "distance_km": distance_km,
    }
