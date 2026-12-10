from __future__ import annotations

import argparse
import calendar
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from typing import Any

import holidays
import requests
from dotenv import load_dotenv
from pymongo import ASCENDING, MongoClient

# Load variables from a local `.env` file if present
load_dotenv()

# Philippines Standard Time is always UTC+8 (no Daylight Saving Time).
PH_TZ = timezone(timedelta(hours=8))

# Terminal coordinates (latitude, longitude)
LOCATIONS: dict[str, dict[str, Any]] = {
    "lingayen": {
        "name": "Lingayen Terminal, Pangasinan",
        "lat": 16.0217,
        "lon": 120.2314,
    },
    "cubao": {
        "name": "Cubao, Quezon City",
        "lat": 14.6178,
        "lon": 121.0572,
    },
    "pasay": {
        "name": "Pasay Terminal / Rotonda",
        "lat": 14.5378,
        "lon": 121.0014,
    },
}

# The 4 target provincial bus corridors tracked in Larga v1
ROUTES: list[dict[str, str]] = [
    {
        "route_id": "lingayen-to-cubao",
        "origin_key": "lingayen",
        "dest_key": "cubao",
    },
    {
        "route_id": "cubao-to-lingayen",
        "origin_key": "cubao",
        "dest_key": "lingayen",
    },
    {
        "route_id": "lingayen-to-pasay",
        "origin_key": "lingayen",
        "dest_key": "pasay",
    },
    {
        "route_id": "pasay-to-lingayen",
        "origin_key": "pasay",
        "dest_key": "lingayen",
    },
]

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
TOMTOM_ROUTE_URL = "https://api.tomtom.com/routing/1/calculateRoute/{origin}:{dest}/json"
HTTP_TIMEOUT_SECONDS = 20


def get_ph_calendar_signals(now_utc: datetime) -> dict[str, Any]:
    """Compute Philippine local time and calendar features for ML training."""
    now_ph = now_utc.astimezone(PH_TZ)
    day = now_ph.day
    last_day_of_month = calendar.monthrange(now_ph.year, now_ph.month)[1]

    # PH paydays typically fall on the 15th and 30th (or end of month in Feb).
    # We also include the day before (14th / 29th) when payday rush often starts.
    is_payday = day in (14, 15, 29, 30, 31) or day == last_day_of_month

    ph_holidays = holidays.country_holidays("PH", years=[now_ph.year])
    is_ph_holiday = now_ph.date() in ph_holidays

    return {
        "local_hour": now_ph.hour,
        "day_of_week": now_ph.weekday(),  # 0 = Monday, 6 = Sunday
        "is_weekend": now_ph.weekday() >= 5,
        "is_payday": is_payday,
        "is_ph_holiday": is_ph_holiday,
    }


def fetch_weather(lat: float, lon: float) -> dict[str, Any]:
    """
    Fetch current rainfall (mm) and WMO weather code from Open-Meteo.
    Open-Meteo is completely free and requires no API key.
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "rain,weather_code",
        "timezone": "Asia/Manila",
    }
    response = requests.get(OPEN_METEO_URL, params=params, timeout=HTTP_TIMEOUT_SECONDS)
    response.raise_for_status()
    current = response.json().get("current", {})

    return {
        "rain_mm": float(current.get("rain", 0.0)),
        "weather_code": int(current.get("weather_code", 0)),
    }


def fetch_tomtom_traffic(
    origin: dict[str, Any],
    dest: dict[str, Any],
    api_key: str,
) -> dict[str, float]:
    """
    Fetch live travel duration and traffic delay (in minutes) from TomTom Routing API.
    """
    origin_coords = f"{origin['lat']},{origin['lon']}"
    dest_coords = f"{dest['lat']},{dest['lon']}"
    url = TOMTOM_ROUTE_URL.format(origin=origin_coords, dest=dest_coords)

    params = {
        "key": api_key,
        "traffic": "true",
        "travelMode": "car",  # Standard baseline with live traffic across PH highways
        "departAt": "now",
    }
    response = requests.get(url, params=params, timeout=HTTP_TIMEOUT_SECONDS)
    response.raise_for_status()

    routes = response.json().get("routes", [])
    if not routes:
        raise ValueError(f"TomTom returned no routes for {origin['name']} -> {dest['name']}")

    summary = routes[0]["summary"]
    duration_minutes = round(summary["travelTimeInSeconds"] / 60.0, 1)
    traffic_delay_minutes = round(summary.get("trafficDelayInSeconds", 0) / 60.0, 1)

    return {
        "duration_minutes": duration_minutes,
        "traffic_delay_minutes": traffic_delay_minutes,
    }


def collect_snapshots(tomtom_api_key: str | None, dry_run: bool = False) -> list[dict[str, Any]]:
    """Build one snapshot document per route."""
    now_utc = datetime.now(timezone.utc).replace(microsecond=0)
    calendar_signals = get_ph_calendar_signals(now_utc)

    # Fetch weather once per unique city so we don't make duplicate HTTP requests
    weather_by_city: dict[str, dict[str, Any]] = {}
    for city_key, loc in LOCATIONS.items():
        weather_by_city[city_key] = fetch_weather(loc["lat"], loc["lon"])

    snapshots: list[dict[str, Any]] = []
    for route in ROUTES:
        origin = LOCATIONS[route["origin_key"]]
        dest = LOCATIONS[route["dest_key"]]
        origin_weather = weather_by_city[route["origin_key"]]
        dest_weather = weather_by_city[route["dest_key"]]

        if tomtom_api_key:
            traffic = fetch_tomtom_traffic(origin, dest, tomtom_api_key)
        elif dry_run:
            # Allow testing weather + calendar signals locally before setting up TomTom
            traffic = {
                "duration_minutes": None,
                "traffic_delay_minutes": None,
            }
        else:
            raise RuntimeError(
                "Missing TOMTOM_API_KEY environment variable. "
                "Add it to your .env file or GitHub Secrets."
            )

        snapshot = {
            "route_id": route["route_id"],
            "timestamp_utc": now_utc,
            **calendar_signals,
            "duration_minutes": traffic["duration_minutes"],
            "traffic_delay_minutes": traffic["traffic_delay_minutes"],
            "origin_rain_mm": origin_weather["rain_mm"],
            "origin_weather_code": origin_weather["weather_code"],
            "dest_rain_mm": dest_weather["rain_mm"],
            "dest_weather_code": dest_weather["weather_code"],
        }
        snapshots.append(snapshot)

    return snapshots


def save_to_mongodb(snapshots: list[dict[str, Any]], mongodb_uri: str, db_name: str) -> int:
    """Insert snapshots into MongoDB Atlas `route_snapshots` collection."""
    client: MongoClient = MongoClient(mongodb_uri, serverSelectionTimeoutMS=15000)
    try:
        db = client[db_name]
        collection = db["route_snapshots"]

        # Create a compound index so ML training & API queries by route + time stay fast
        collection.create_index([("route_id", ASCENDING), ("timestamp_utc", ASCENDING)])

        result = collection.insert_many(snapshots)
        return len(result.inserted_ids)
    finally:
        client.close()


def format_for_display(snapshots: list[dict[str, Any]]) -> str:
    """Serialize snapshots to pretty JSON (converting datetime to ISO-8601 string)."""
    serializable = []
    for doc in snapshots:
        copy = dict(doc)
        copy["timestamp_utc"] = copy["timestamp_utc"].isoformat().replace("+00:00", "Z")
        serializable.append(copy)
    return json.dumps(serializable, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect Larga route traffic & weather snapshots.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch data and print JSON to terminal without writing to MongoDB.",
    )
    args = parser.parse_args()

    tomtom_api_key = os.getenv("TOMTOM_API_KEY")
    mongodb_uri = os.getenv("MONGODB_URI")
    db_name = os.getenv("MONGODB_DB_NAME", "larga")

    # Treat placeholder values from .env.example as unset
    if tomtom_api_key and "your_tomtom_api_key" in tomtom_api_key:
        tomtom_api_key = None
    if mongodb_uri and "your_mongodb_atlas" in mongodb_uri:
        mongodb_uri = None

    if args.dry_run and not tomtom_api_key:
        print(
            "[dry-run] TOMTOM_API_KEY not set — fetching live Open-Meteo weather & "
            "PH calendar signals only (traffic fields will be null).\n"
        )

    snapshots = collect_snapshots(tomtom_api_key=tomtom_api_key, dry_run=args.dry_run)

    if args.dry_run:
        print(format_for_display(snapshots))
        print(f"\n[dry-run] Prepared {len(snapshots)} snapshots. Nothing written to MongoDB.")
        return 0

    if not mongodb_uri:
        print(
            "ERROR: Missing MONGODB_URI environment variable. "
            "Add it to your .env file or GitHub Secrets.",
            file=sys.stderr,
        )
        return 1

    inserted_count = save_to_mongodb(snapshots, mongodb_uri=mongodb_uri, db_name=db_name)
    print(f"Successfully saved {inserted_count} snapshots to {db_name}.route_snapshots.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
