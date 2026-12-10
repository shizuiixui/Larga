from __future__ import annotations

import calendar
import json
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
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pymongo import DESCENDING, MongoClient
from sklearn.linear_model import LinearRegression

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from api.schedule_service import estimate_wait_and_next_bus, find_upcoming_buses, load_schedules
from ml.features import (
    CROWD_LABELS,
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
}

# Response Models
class PredictRequest(BaseModel):
    route_id: str = Field(..., examples=["lingayen-to-cubao"])
    offsets_minutes: list[int] = Field(
        default=[0, 30, 60, 120],
        description="Departure offsets in minutes from now (e.g. Now, +30m, +1h, +2h).",
    )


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
                "forecast_days": 2,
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
        STATE["mongo_client"] = MongoClient(mongodb_uri, serverSelectionTimeoutMS=8000)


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

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tighten to your Vercel domain in production if desired
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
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
def submit_report(req: ReportRequest) -> dict[str, Any]:
    """Save a 1-tap commuter wait-time & crowd report to MongoDB Atlas."""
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
