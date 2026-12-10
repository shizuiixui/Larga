from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

# Fixed list of routes in v1 so one-hot columns are always in the same order
ROUTE_IDS: list[str] = [
    "lingayen-to-cubao",
    "cubao-to-lingayen",
    "lingayen-to-pasay",
    "pasay-to-lingayen",
]

CROWD_LABELS: dict[int, str] = {
    0: "Light",
    1: "Moderate",
    2: "Packed",
}

# Exact ordered list of ML feature columns produced by `build_feature_frame()`
FEATURE_COLUMNS: list[str] = [
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "is_weekend",
    "is_payday",
    "is_ph_holiday",
    "origin_rain_mm",
    "dest_rain_mm",
    "origin_is_rainy",
    "dest_is_rainy",
    "is_rush_hour",
    "is_provincial_exodus",
    *[f"route_{r.replace('-', '_')}" for r in ROUTE_IDS],
]


def _is_rush_hour(local_hour: int) -> int:
    """Morning (6-9 AM) or evening (4-8 PM) Metro Manila & highway rush."""
    return int((6 <= local_hour <= 9) or (16 <= local_hour <= 20))


def _is_provincial_exodus(route_id: str, day_of_week: int, local_hour: int) -> int:
    leaving_manila = route_id.startswith("cubao-") or route_id.startswith("pasay-")
    leaving_lingayen = route_id.startswith("lingayen-")

    friday_outbound = leaving_manila and day_of_week == 4 and (14 <= local_hour <= 22)
    sunday_return = leaving_lingayen and day_of_week == 6 and (13 <= local_hour <= 22)
    monday_early = leaving_lingayen and day_of_week == 0 and (3 <= local_hour <= 9)
    return int(friday_outbound or sunday_return or monday_early)


def build_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)

    local_hour = df["local_hour"].astype(int)
    day_of_week = df["day_of_week"].astype(int)

    out["hour_sin"] = np.sin(2 * math.pi * local_hour / 24.0)
    out["hour_cos"] = np.cos(2 * math.pi * local_hour / 24.0)
    out["dow_sin"] = np.sin(2 * math.pi * day_of_week / 7.0)
    out["dow_cos"] = np.cos(2 * math.pi * day_of_week / 7.0)

    out["is_weekend"] = df["is_weekend"].astype(int)
    out["is_payday"] = df["is_payday"].astype(int)
    out["is_ph_holiday"] = df["is_ph_holiday"].astype(int)

    out["origin_rain_mm"] = df["origin_rain_mm"].astype(float).fillna(0.0)
    out["dest_rain_mm"] = df["dest_rain_mm"].astype(float).fillna(0.0)

    # WMO weather codes >= 51 indicate drizzle, rain, showers, or thunderstorms
    origin_code = df["origin_weather_code"].astype(int).fillna(0)
    dest_code = df["dest_weather_code"].astype(int).fillna(0)
    out["origin_is_rainy"] = ((origin_code >= 51) | (out["origin_rain_mm"] > 0.1)).astype(int)
    out["dest_is_rainy"] = ((dest_code >= 51) | (out["dest_rain_mm"] > 0.1)).astype(int)

    out["is_rush_hour"] = [ _is_rush_hour(h) for h in local_hour ]
    out["is_provincial_exodus"] = [
        _is_provincial_exodus(r, d, h)
        for r, d, h in zip(df["route_id"], day_of_week, local_hour)
    ]

    for route_id in ROUTE_IDS:
        col_name = f"route_{route_id.replace('-', '_')}"
        out[col_name] = (df["route_id"] == route_id).astype(int)

    return out[FEATURE_COLUMNS]


def derive_proxy_crowd_level(df: pd.DataFrame) -> pd.Series:
    """
    Cold-start crowd label (0=Light, 1=Moderate, 2=Packed) derived from traffic
    delay + rush/exodus/payday signals until enough real `commuter_reports` exist.
    """
    scores = np.zeros(len(df), dtype=float)
    delay = df["traffic_delay_minutes"].astype(float).fillna(0.0).to_numpy()
    scores += np.where(delay >= 35, 2.0, np.where(delay >= 15, 1.0, 0.0))

    features = build_feature_frame(df)
    scores += features["is_rush_hour"].to_numpy() * 0.8
    scores += features["is_provincial_exodus"].to_numpy() * 1.2
    scores += features["is_payday"].to_numpy() * 0.6
    scores += features["is_ph_holiday"].to_numpy() * 0.6
    scores += ((features["origin_is_rainy"] + features["dest_is_rainy"]) > 0).to_numpy() * 0.4

    # Map score to 0 (Light), 1 (Moderate), 2 (Packed)
    crowd = np.where(scores >= 2.6, 2, np.where(scores >= 1.2, 1, 0))
    return pd.Series(crowd, index=df.index, name="crowd_level")


def explain_shap_contributions(
    shap_values: np.ndarray,
    raw_row: dict[str, Any],
    top_k: int = 3,
) -> list[str]:

    by_name = dict(zip(FEATURE_COLUMNS, shap_values))
    route_id = str(raw_row.get("route_id", ""))
    origin_city = "Lingayen" if route_id.startswith("lingayen-") else "Metro Manila"
    dest_city = "Metro Manila" if route_id.startswith("lingayen-") else "Lingayen"

    # Combine paired/related SHAP contributions into human-readable concepts
    grouped: list[tuple[str, float]] = [
        (
            "departure time of day",
            by_name["hour_sin"] + by_name["hour_cos"] + by_name["is_rush_hour"],
        ),
        (
            "day-of-week & weekend pattern",
            by_name["dow_sin"] + by_name["dow_cos"] + by_name["is_weekend"],
        ),
        (
            "provincial weekend/Friday rush",
            by_name["is_provincial_exodus"],
        ),
        (
            "PH payday rush",
            by_name["is_payday"],
        ),
        (
            "PH holiday travel",
            by_name["is_ph_holiday"],
        ),
        (
            f"{origin_city} rainfall",
            by_name["origin_rain_mm"] + by_name["origin_is_rainy"],
        ),
        (
            f"{dest_city} rainfall",
            by_name["dest_rain_mm"] + by_name["dest_is_rainy"],
        ),
    ]

    # Sort by absolute impact in minutes and keep the strongest factors (>= 1.5 mins)
    grouped.sort(key=lambda item: abs(item[1]), reverse=True)

    reasons: list[str] = []
    for label, minutes in grouped:
        if abs(minutes) < 1.5:
            continue
        rounded = int(round(minutes))
        if rounded == 0:
            continue
        if rounded > 0:
            reasons.append(f"+{rounded} mins expected due to {label}")
        else:
            reasons.append(f"{rounded} mins faster due to lighter {label}")
        if len(reasons) >= top_k:
            break

    if not reasons:
        reasons.append("Typical travel time for this route and departure slot")

    return reasons
