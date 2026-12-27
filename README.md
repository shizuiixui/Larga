# Larga

> **AI-powered commute travel-time, crowd, and Victory Liner trip forecaster for Pangasinan ↔ Metro Manila provincial bus routes.**

**Live App:** [larga-ph.vercel.app](https://larga-ph.vercel.app) *(Beta)*

*Larga* (Filipino-Spanish for *"let's roll / depart now"*) helps provincial commuters decide **which bus trip to take** and **when to head out** — combining live highway traffic, dual-city weather forecasts, Philippine calendar signals (paydays, holidays, Friday/Sunday exodus waves), official Victory Liner timetables, explainable AI (SHAP), and 1-tap crowdsourced terminal reports.

---

## Core Features (v1)

- **7-Day Victory Liner Trip Forecaster:** Compares upcoming departures (`Deluxe Express` vs. `2x2 Inner Cities`) across 4 Pangasinan ↔ Metro Manila corridors with predicted road duration, arrival time, and both Regular & 20% Student/Senior/PWD fares.
- **Waze-Style Location-to-Terminal ETA:** Type your town/city or tap **GPS** to calculate live drive time to the departure terminal (via TomTom Routing API) and get an exact **"Head out by ..."** recommendation.
- **Explainable AI (SHAP) Tags:** Every trip card surfaces concise, plain-English drivers behind the forecast (e.g., `-20m Express`, `+19m Rush`, `+2m Rain`, `Dry roads`).
- **1-Tap Terminal Crowd Reports:** Login-free crowdsourcing sheet allowing commuters at the terminal to log real queue wait times and crowd levels (`1–5`) directly into MongoDB Atlas.
- **Mobile-First PWA + Responsive Desktop:** Installable to a phone home screen with zero APK friction, expanding cleanly into a 2-column editorial layout on desktop.
---

## Tracked Corridors (v1)

| Route ID | Origin | Destination | Daily Trips |
| :--- | :--- | :--- | :---: |
| `lingayen-to-cubao` | Lingayen Terminal, Pangasinan | Cubao, Quezon City | 20 |
| `cubao-to-lingayen` | Cubao, Quezon City | Lingayen Terminal, Pangasinan | 21 |
| `lingayen-to-pasay` | Lingayen Terminal, Pangasinan | Pasay Terminal / Rotonda | 15 |
| `pasay-to-lingayen` | Pasay Terminal / Rotonda | Lingayen Terminal, Pangasinan | 16 |

---

## System Architecture

```mermaid
flowchart LR
    GHA["GitHub Actions<br/>(Scheduled Collector)"] --> TT["TomTom Routing API<br/>(Live Traffic)"]
    GHA --> OM["Open-Meteo API<br/>(Dual-City Weather)"]
    TT --> MDB[("MongoDB Atlas<br/>route_snapshots &<br/>commuter_reports")]
    OM --> MDB
    MDB --> ML["ML Pipeline (ml/train.py)<br/>Linear · RF · XGBoost · LightGBM + SHAP"]
    ML --> ART["Saved Models<br/>(.joblib + metrics.json)"]
    ART --> API["FastAPI Service<br/>(/trips, /predict, /location-eta, /report)"]
    SCHED["Victory Liner Schedules<br/>(data/victory_liner_schedules.json)"] --> API
    MDB <--> API
    API <--> WEB["React + JS + Vite + Tailwind<br/>Mobile-First PWA (web/)"]
```

---

## Tech Stack

- **Frontend (`web/`):** React, JavaScript, Vite, Tailwind CSS v4, Lucide Icons — Mobile-first PWA deployed on **Vercel**
- **Serving API (`api/`):** FastAPI, Uvicorn, Pydantic (with CORS allowlisting, per-IP rate limiting & strict input bounds) — deployed on **Render**
- **ML & Explainability (`ml/`):** pandas, NumPy, scikit-learn, LightGBM, XGBoost, SHAP, joblib, Jupyter
- **Automated Data Collector (`collector/`):** Python, GitHub Actions (`cron`), TomTom Routing API, Open-Meteo API, `holidays` (PH)
- **Database:** MongoDB Atlas (`pymongo`)

---

## ML Benchmarks

Chronological 80/20 time-series split (no future leakage) using shared cyclical time (`sin`/`cos` of hour & day of week), PH payday/holiday flags, provincial exodus indicators, and dual-city rainfall features from [`ml/features.py`](./ml/features.py).

> **Current status:** `synthetic_bootstrap` (4,032 rows across 21 simulated days) while live MongoDB Atlas snapshots accumulate in the background. Benchmarks will be updated to live-data metrics once `python ml/train.py` is re-run on collected real snapshots.

### Travel-Time Regression (`duration_minutes`)

| Model | MAE (mins) | RMSE (mins) |
| :--- | :---: | :---: |
| **LinearRegression** | **5.70** | **7.22** |
| **LightGBM** | **5.70** | **7.23** |
| **XGBoost** | 5.75 | 7.40 |
| **RandomForest** | 5.83 | 7.43 |

### Terminal Crowd Classification (`Light` / `Moderate` / `Packed`)

- **Model:** `LGBMClassifier`
- **Macro F1:** `0.806` | **Accuracy:** `0.848`

---

## Repository Structure

```text
Larga/
├── .github/workflows/
│   └── collect_commute_data.yml     # Automated traffic + weather cron collector
├── collector/
│   ├── fetch_routes.py              # Logs 4-route traffic, weather & PH calendar to MongoDB
│   └── requirements.txt
├── data/
│   └── victory_liner_schedules.json # Official Victory Liner timetables & estimated fares
├── ml/
│   ├── notebooks/
│   │   └── 01_eda_and_training.ipynb
│   ├── features.py                  # Shared feature engineering & SHAP explainers
│   ├── train.py                     # Reproducible training & benchmarking script
│   ├── requirements.txt
│   └── models/                      # Saved .joblib artifacts (gitignored) + metrics.json
├── api/
│   ├── main.py                      # FastAPI endpoints (/trips, /predict, /location-eta, /report)
│   ├── schedule_service.py          # Timetable lookup & fare enrichment
│   └── requirements.txt
├── web/                             # React + JS + Vite + Tailwind CSS PWA
├── DESIGN.md                        # Visual design tokens & UI guidelines
└── .env.example
```

---

## Running Locally

### 1. Environment Setup

Copy `.env.example` to `.env` in the repository root and fill in your credentials:

```env
MONGODB_URI=mongodb+srv://<user>:<password>@<cluster>.mongodb.net/?retryWrites=true&w=majority
MONGODB_DB_NAME=larga
TOMTOM_API_KEY=your_tomtom_api_key
```

Create a Python virtual environment and install dependencies:

```powershell
python -m venv .venv
.venv\Scripts\pip.exe install -r collector\requirements.txt -r ml\requirements.txt -r api\requirements.txt
```

### 2. Run the Data Collector (Optional Local Test)

```powershell
# Print live snapshots without writing to MongoDB
.venv\Scripts\python.exe collector\fetch_routes.py --dry-run

# Save 4 live snapshots to MongoDB Atlas
.venv\Scripts\python.exe collector\fetch_routes.py
```

### 3. Train ML Models

```powershell
# Bootstrap locally with synthetic data
.venv\Scripts\python.exe ml\train.py --synthetic

# Train on real MongoDB Atlas snapshots (requires >= 100 rows)
.venv\Scripts\python.exe ml\train.py
```

### 4. Start FastAPI + React PWA (2 Terminals)

**Terminal 1 — FastAPI Backend (`http://localhost:8000`):**

```powershell
.venv\Scripts\uvicorn.exe api.main:app --reload --port 8000
```

Interactive Swagger docs are available at `http://localhost:8000/docs`.

**Terminal 2 — React PWA (`http://localhost:5173`):**

```powershell
cd web
npm install
npm run dev
```

---

## Roadmap (v2)

- Retrain models on 3–4 weeks of accumulated real MongoDB Atlas snapshots + real `commuter_reports` crowd labels (flipping `AI Forecast · Beta` → `AI Forecast · Live`).
- Expand coverage to Western Pangasinan corridors (**Alaminos** & **Bolinao** ↔ Cubao / Pasay).
- Add real-world **Within ±15 mins Accuracy %** tracking to `ml/models/metrics.json`.

---

## Disclaimer

*Larga is an independent commute forecaster and is not affiliated with Victory Liner, Inc. Schedules and fares are estimates and subject to change by the operator.*
