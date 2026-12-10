from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import shap
from dotenv import load_dotenv
from lightgbm import LGBMClassifier, LGBMRegressor
from pymongo import MongoClient
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import accuracy_score, f1_score, mean_absolute_error, root_mean_squared_error
from xgboost import XGBRegressor

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ml.features import (
    CROWD_LABELS,
    FEATURE_COLUMNS,
    ROUTE_IDS,
    build_feature_frame,
    derive_proxy_crowd_level,
    explain_shap_contributions,
)

load_dotenv()

MODELS_DIR = PROJECT_ROOT / "ml" / "models"
MIN_REAL_ROWS = 100


def load_snapshots_from_mongodb() -> pd.DataFrame:
    """Fetch all route_snapshots documents from MongoDB Atlas sorted by time."""
    mongodb_uri = os.getenv("MONGODB_URI")
    db_name = os.getenv("MONGODB_DB_NAME", "larga")
    if not mongodb_uri:
        raise RuntimeError("Missing MONGODB_URI in .env. Set it or run with --synthetic.")

    client: MongoClient = MongoClient(mongodb_uri, serverSelectionTimeoutMS=15000)
    try:
        cursor = client[db_name]["route_snapshots"].find(
            {"duration_minutes": {"$ne": None}},
            {"_id": 0},
        ).sort("timestamp_utc", 1)
        docs = list(cursor)
    finally:
        client.close()

    return pd.DataFrame(docs)


def generate_synthetic_snapshots(days: int = 21, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start_utc = datetime(2026, 11, 15, 0, 0, tzinfo=timezone.utc)
    ph_tz = timezone(timedelta(hours=8))

    base_durations = {
        "lingayen-to-cubao": 225.0,
        "cubao-to-lingayen": 222.0,
        "lingayen-to-pasay": 236.0,
        "pasay-to-lingayen": 233.0,
    }

    rows: list[dict[str, Any]] = []
    total_steps = days * 48 

    for step in range(total_steps):
        ts_utc = start_utc + timedelta(minutes=30 * step)
        ts_ph = ts_utc.astimezone(ph_tz)
        hour = ts_ph.hour
        dow = ts_ph.weekday()
        is_weekend = dow >= 5
        is_payday = ts_ph.day in (14, 15, 29, 30)
        is_ph_holiday = (ts_ph.month == 11 and ts_ph.day == 30)

        # Simulate rain bursts 
        lingayen_rain = float(rng.exponential(3.0)) if rng.random() < 0.18 else 0.0
        manila_rain = float(rng.exponential(4.5)) if rng.random() < 0.24 else 0.0
        lingayen_rain = round(min(lingayen_rain, 25.0), 2)
        manila_rain = round(min(manila_rain, 30.0), 2)

        lingayen_code = 63 if lingayen_rain > 4 else (51 if lingayen_rain > 0.1 else 1)
        manila_code = 63 if manila_rain > 4 else (51 if manila_rain > 0.1 else 1)

        for route_id in ROUTE_IDS:
            leaving_lingayen = route_id.startswith("lingayen-")
            origin_rain = lingayen_rain if leaving_lingayen else manila_rain
            dest_rain = manila_rain if leaving_lingayen else lingayen_rain
            origin_code = lingayen_code if leaving_lingayen else manila_code
            dest_code = manila_code if leaving_lingayen else lingayen_code

            # Realistic delay components (minutes)
            delay = 5.0
            if 6 <= hour <= 9:
                delay += 22.0
            elif 16 <= hour <= 20:
                delay += 30.0
            elif 0 <= hour <= 4:
                delay -= 8.0  # Late-night expressway cruising

            # Provincial weekend exodus waves
            if (not leaving_lingayen) and dow == 4 and 14 <= hour <= 22:
                delay += 38.0  # Friday evening Manila -> Pangasinan
            if leaving_lingayen and dow == 6 and 13 <= hour <= 22:
                delay += 35.0  # Sunday evening Pangasinan -> Manila
            if leaving_lingayen and dow == 0 and 3 <= hour <= 9:
                delay += 26.0  # Monday early-morning commute to Manila

            if is_payday:
                delay += 18.0
            if is_ph_holiday:
                delay += 24.0
            if is_weekend:
                delay += 6.0

            # Rainfall impact (Metro Manila rain slows EDSA/NLEX more heavily)
            delay += origin_rain * (1.6 if not leaving_lingayen else 1.1)
            delay += dest_rain * (2.2 if leaving_lingayen else 1.2)

            # Random real-world variance (accidents, roadworks, bus stops)
            noise = float(rng.normal(0.0, 7.5))
            traffic_delay = round(max(0.0, delay + noise), 1)
            duration = round(base_durations[route_id] + traffic_delay, 1)

            rows.append(
                {
                    "route_id": route_id,
                    "timestamp_utc": ts_utc,
                    "local_hour": hour,
                    "day_of_week": dow,
                    "is_weekend": is_weekend,
                    "is_payday": is_payday,
                    "is_ph_holiday": is_ph_holiday,
                    "duration_minutes": duration,
                    "traffic_delay_minutes": traffic_delay,
                    "origin_rain_mm": origin_rain,
                    "origin_weather_code": origin_code,
                    "dest_rain_mm": dest_rain,
                    "dest_weather_code": dest_code,
                }
            )

    return pd.DataFrame(rows)


def train_and_evaluate(df: pd.DataFrame, data_source: str) -> dict[str, Any]:
    """Train & benchmark duration regressors + crowd classifier, then save artifacts."""
    df = df.sort_values("timestamp_utc").reset_index(drop=True)
    X = build_feature_frame(df)
    y_duration = df["duration_minutes"].astype(float)
    y_crowd = derive_proxy_crowd_level(df)

    # Chronological 80/20 split
    split_idx = int(len(df) * 0.8)
    X_train, X_test = X.iloc[:split_idx], X.iloc[split_idx:]
    y_dur_train, y_dur_test = y_duration.iloc[:split_idx], y_duration.iloc[split_idx:]
    y_crowd_train, y_crowd_test = y_crowd.iloc[:split_idx], y_crowd.iloc[split_idx:]

    candidates: dict[str, Any] = {
        "LinearRegression": LinearRegression(),
        "RandomForest": RandomForestRegressor(
            n_estimators=200, max_depth=12, random_state=42, n_jobs=-1
        ),
        "XGBoost": XGBRegressor(
            n_estimators=250,
            learning_rate=0.05,
            max_depth=6,
            subsample=0.8,
            random_state=42,
            n_jobs=-1,
        ),
        "LightGBM": LGBMRegressor(
            n_estimators=250,
            learning_rate=0.05,
            num_leaves=31,
            random_state=42,
            verbose=-1,
        ),
    }

    print(f"\nDataset: {len(df)} snapshots ({data_source}) -> Train: {len(X_train)}, Test: {len(X_test)}")
    print("\n--- Travel-Time Regression Benchmarks (predicting duration_minutes) ---")
    print(f"{'Model':<18} {'MAE (mins)':>12} {'RMSE (mins)':>13}")
    print("-" * 45)

    benchmarks: dict[str, dict[str, float]] = {}
    best_name = ""
    best_model = None
    best_mae = float("inf")

    for name, model in candidates.items():
        model.fit(X_train, y_dur_train)
        preds = model.predict(X_test)
        mae = round(float(mean_absolute_error(y_dur_test, preds)), 2)
        rmse = round(float(root_mean_squared_error(y_dur_test, preds)), 2)
        benchmarks[name] = {"mae_minutes": mae, "rmse_minutes": rmse}
        print(f"{name:<18} {mae:>12.2f} {rmse:>13.2f}")

        if mae < best_mae:
            best_mae = mae
            best_name = name
            best_model = model

    print(f"\nBest Duration Model: {best_name} (MAE = {best_mae:.2f} mins)")

    # Crowd-level classifier (0=Light, 1=Moderate, 2=Packed)
    crowd_model = LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        random_state=42,
        verbose=-1,
    )
    crowd_model.fit(X_train, y_crowd_train)
    crowd_preds = crowd_model.predict(X_test)
    crowd_f1 = round(float(f1_score(y_crowd_test, crowd_preds, average="macro")), 3)
    crowd_acc = round(float(accuracy_score(y_crowd_test, crowd_preds)), 3)
    print(f"Crowd Classifier (LightGBM): Macro F1 = {crowd_f1:.3f}, Accuracy = {crowd_acc:.3f}")

    # Verify SHAP explanations on 2 sample test rows
    print("\n--- Sample SHAP Plain-English Explanations ---")
    if best_name == "LinearRegression":
        explainer = shap.LinearExplainer(best_model, X_train)
    else:
        explainer = shap.TreeExplainer(best_model)

    sample_indices = [0, min(15, len(X_test) - 1)]
    sample_X = X_test.iloc[sample_indices]
    sample_shap = explainer.shap_values(sample_X)

    for i, test_pos in enumerate(sample_indices):
        raw_row = df.iloc[split_idx + test_pos].to_dict()
        pred_mins = float(best_model.predict(sample_X.iloc[[i]])[0])
        pred_crowd = CROWD_LABELS[int(crowd_model.predict(sample_X.iloc[[i]])[0])]
        reasons = explain_shap_contributions(sample_shap[i], raw_row, top_k=3)
        print(
            f"Route: {raw_row['route_id']} | Hour: {raw_row['local_hour']:02d}:00 "
            f"| Predicted: {pred_mins:.1f} mins ({pred_crowd})"
        )
        for reason in reasons:
            print(f"  - {reason}")

    # Save trained artifacts
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_model, MODELS_DIR / "duration_model.joblib")
    joblib.dump(crowd_model, MODELS_DIR / "crowd_model.joblib")

    metrics = {
        "trained_at_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "data_source": data_source,
        "dataset_rows": len(df),
        "train_rows": len(X_train),
        "test_rows": len(X_test),
        "best_duration_model": best_name,
        "duration_benchmarks": benchmarks,
        "crowd_classifier": {
            "model": "LGBMClassifier",
            "macro_f1": crowd_f1,
            "accuracy": crowd_acc,
            "label_source": "proxy_cold_start",
        },
        "feature_columns": FEATURE_COLUMNS,
    }
    with open(MODELS_DIR / "metrics.json", "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2)

    print(f"\nSaved artifacts to: {MODELS_DIR}")
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Train Larga travel-time & crowd ML models.")
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Train on a realistic 21-day synthetic dataset (for bootstrapping & learning).",
    )
    args = parser.parse_args()

    if args.synthetic:
        df = generate_synthetic_snapshots(days=21)
        train_and_evaluate(df, data_source="synthetic_bootstrap")
        return 0

    df = load_snapshots_from_mongodb()
    if len(df) < MIN_REAL_ROWS:
        print(
            f"Found {len(df)} real snapshots in MongoDB Atlas (need at least {MIN_REAL_ROWS} "
            "for a reliable train/test split).\n"
            "Let your GitHub Actions collector accumulate data for a few days, or run:\n"
            "  python ml/train.py --synthetic"
        )
        return 1

    train_and_evaluate(df, data_source="mongodb_atlas")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
