from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCHEDULES_PATH = PROJECT_ROOT / "data" / "victory_liner_schedules.json" 

# Estimated extra boarding/queue buffer by predicted crowd level (minutes)
CROWD_QUEUE_BUFFER: dict[str, int] = {
    "Light": 5,
    "Moderate": 12,
    "Packed": 22,
}


def load_schedules() -> dict[str, Any]:
    with open(SCHEDULES_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _format_12h(hhmm: str) -> str:
    dt = datetime.strptime(hhmm, "%H:%M")
    return dt.strftime("%I:%M %p").lstrip("0")


def find_upcoming_buses(
    route_id: str,
    depart_ph: datetime,
    schedules: dict[str, Any],
    limit: int = 3,
) -> list[dict[str, Any]]:
    route_data = schedules["routes"].get(route_id)
    if not route_data:
        return []

    trips = route_data["trips"]
    fares_by_class = route_data.get("fares_php", {})
    candidates: list[dict[str, Any]] = []

    for day_offset in (0, 1):
        base_date = (depart_ph + timedelta(days=day_offset)).date()
        for trip in trips:
            hour, minute = map(int, trip["time"].split(":"))
            trip_dt = depart_ph.replace(
                year=base_date.year,
                month=base_date.month,
                day=base_date.day,
                hour=hour,
                minute=minute,
                second=0,
                microsecond=0,
            )
            diff_mins = int(round((trip_dt - depart_ph).total_seconds() / 60.0))
            if diff_mins >= 0:
                fare = fares_by_class.get(trip["bus_class"], {})
                candidates.append(
                    {
                        "time_24h": trip["time"],
                        "time_12h": _format_12h(trip["time"]),
                        "bus_class": trip["bus_class"],
                        "service_type": trip["service_type"],
                        "fare_regular_php": fare.get("regular"),
                        "fare_discounted_php": fare.get("discounted_20pct"),
                        "minutes_until_departure": diff_mins,
                        "is_next_day": day_offset == 1,
                    }
                )
        if len(candidates) >= limit:
            break

    return candidates[:limit]


def estimate_wait_and_next_bus(
    route_id: str,
    depart_ph: datetime,
    crowd_label: str,
    schedules: dict[str, Any],
) -> dict[str, Any]:
    upcoming = find_upcoming_buses(route_id, depart_ph, schedules, limit=3)
    if not upcoming:
        return {
            "next_bus": None,
            "upcoming_buses": [],
            "wait_minutes": CROWD_QUEUE_BUFFER.get(crowd_label, 10),
            "express_adjustment_minutes": 0,
            "schedule_note": None,
        }

    next_bus = upcoming[0]
    mins_until = next_bus["minutes_until_departure"]
    queue_buffer = CROWD_QUEUE_BUFFER.get(crowd_label, 10)

    if crowd_label == "Packed" and mins_until < 10 and len(upcoming) > 1:
        caught_bus = upcoming[1]
        wait_minutes = caught_bus["minutes_until_departure"]
        schedule_note = (
            f"Terminal is likely packed — you may miss the {next_bus['time_12h']} bus "
            f"and board the {caught_bus['time_12h']} ({caught_bus['service_type']}) trip."
        )
    else:
        caught_bus = next_bus
        wait_minutes = max(mins_until, queue_buffer)
        schedule_note = None
        if caught_bus["is_next_day"]:
            schedule_note = (
                f"Past today's last trip — next Victory Liner bus is tomorrow at {caught_bus['time_12h']}."
            )
        elif caught_bus["service_type"] == "Express":
            schedule_note = f"Next bus is an Express trip ({caught_bus['bus_class']}) — ~20 mins faster!"

    # Express trips bypass inner-city stops along TPLEX/SCTEX/NLEX
    express_adjustment = -20 if caught_bus["service_type"] == "Express" else 0

    return {
        "next_bus": caught_bus,
        "upcoming_buses": upcoming,
        "wait_minutes": int(wait_minutes),
        "express_adjustment_minutes": express_adjustment,
        "schedule_note": schedule_note,
    }


def get_trips_for_date(
    route_id: str,
    target_date_str: str | None,
    now_ph: datetime,
    schedules: dict[str, Any],
) -> tuple[str, list[dict[str, Any]]]:
    """
    Return all scheduled Victory Liner trips for `target_date_str` (YYYY-MM-DD).
    - If `target_date_str` is today (or omitted), returns trips departing on or after `now_ph`.
    - If `target_date_str` is a future date (up to 7 days ahead), returns all trips for that day.
    """
    route_data = schedules["routes"].get(route_id)
    if not route_data:
        return now_ph.strftime("%Y-%m-%d"), []

    if target_date_str:
        target_date = datetime.strptime(target_date_str, "%Y-%m-%d").date()
    else:
        target_date = now_ph.date()

    is_today = target_date == now_ph.date()
    fares_by_class = route_data.get("fares_php", {})
    results: list[dict[str, Any]] = []

    for trip in route_data["trips"]:
        hour, minute = map(int, trip["time"].split(":"))
        depart_dt = now_ph.replace(
            year=target_date.year,
            month=target_date.month,
            day=target_date.day,
            hour=hour,
            minute=minute,
            second=0,
            microsecond=0,
        )
        if is_today and depart_dt < now_ph:
            continue

        fare = fares_by_class.get(trip["bus_class"], {})
        results.append(
            {
                "time_24h": trip["time"],
                "time_12h": _format_12h(trip["time"]),
                "bus_class": trip["bus_class"],
                "service_type": trip["service_type"],
                "fare_regular_php": fare.get("regular"),
                "fare_discounted_php": fare.get("discounted_20pct"),
                "depart_dt": depart_dt,
            }
        )

    return target_date.strftime("%Y-%m-%d"), results
