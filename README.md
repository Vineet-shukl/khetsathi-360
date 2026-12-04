<div align="center">

# KhetSathi 360

### Farmer-First Agronomic Decision, Soil Intelligence & Ecosystem Platform

**English-Canonical 10-Language PWA • Deterministic ICAR/FAO-56 Baseline + Bounded ML Residual • SHC Vision OCR • FPO & Mandi Operations**

[![CI Gate](https://img.shields.io/badge/CI-4--Phase%20Quality%20Gate-059669?style=for-the-badge)](.github/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/Pytest-100%20Passing-10b981?style=for-the-badge)](tests/)
[![Districts](https://img.shields.io/badge/Coverage-695%20Districts-f59e0b?style=for-the-badge)](data/)
[![Languages](https://img.shields.io/badge/Languages-10%20Indian%20Languages-6366f1?style=for-the-badge)](frontend/locales/)

[Live App (Render)](https://khetsathi-360.onrender.com/) · [Farmer PWA (`/`)](#application-surfaces) · [Organic Hub (`/future`)](#application-surfaces) · [Ecosystem Portal (`/portal`)](#application-surfaces) · [Swagger Docs (`/docs`)](#application-surfaces)

</div>

---

## Table of Contents

1. [What KhetSathi 360 Does](#1-what-khetsathi-360-does)
2. [How the System Fits Together](#2-how-the-system-fits-together)
3. [Repository Map (Where Everything Lives)](#3-repository-map-where-everything-lives)
4. [Backend Module Guide (`app/`)](#4-backend-module-guide-app)
5. [Application Surfaces & Multi-Language Flow](#5-application-surfaces--multi-language-flow)
6. [REST API Reference (`/api/v1/*`)](#6-rest-api-reference-apiv1)
7. [Quickstart & Local Commands](#7-quickstart--local-commands)
8. [Testing, Linting & Quality Gate](#8-testing-linting--quality-gate)
9. [Environment Variables & Deployment](#9-environment-variables--deployment)
10. [Further Reading & Docs Index](#10-further-reading--docs-index)

---

## 1. What KhetSathi 360 Does

**KhetSathi 360** turns complex soil lab numbers, live weather forecasts, satellite vegetation indices, and government fertilizer/crop schedules into a **simple 3-step plan** that any smallholder farmer can act on:

1. **Pick Farm & Crop**: Tap a village/block search or parcel polygon on the satellite map, pick a crop (`wheat`, `rice`, `mustard`, `maize`, `sugarcane`), or sign in with Phone + PIN to load your saved farm plots and history.
2. **Check Live Weather & Soil**: Pulls real-time Open-Meteo FAO-56 $\text{ET}_0$ & 48-hour rain risk, Copernicus Sentinel-2 / SoilGrids data, and either scans a physical **Soil Health Card (SHC)** photo via Gemini Vision (with 3-stage non-SHC document rejection) or falls back to **695-district Spatial IDW baselines**.
3. **Get Actionable Output**: Shows exact commercial bag counts (**DAP 50 kg**, **Urea 45 kg** after deducting DAP's $18\%$ Nitrogen credit, **MOP 50 kg**), rain guardrails, organic bio-input alternatives, certified seed subsidies + nearby Block stores, neural audio narration, and printable/WhatsApp slips—across **English + 9 regional Indian languages**.

---

## 2. How the System Fits Together

```mermaid
flowchart TD
  subgraph UI["Frontend Surfaces (frontend/ & client/)"]
    PWA["Farmer PWA (/ -> frontend/index.html)<br/>3-Step Flow • Hub Tools • Lucide SVG Sprite"]
    I18N["10-Language Layer<br/>locales/*.json + POST /api/v1/translate"]
    ORG_UI["Organic Hub (/future) & FPO Portal (/portal)"]
  end

  subgraph API["FastAPI Gateway (app/api.py + app/contracts.py)"]
    AUTH["Farmer Auth & Plot Locker<br/>app/farmer_auth_service.py (SQLite)"]
    AGRI["Agronomy Core<br/>baseline_engine + ml_residual + district_soil_model"]
    ECOSYS["Field Services<br/>crop_machinery + seed_store + organic_engine"]
    VISION["SHC Vision & Translation<br/>shc_vision_service + translation_service + tts_service"]
    ADAPT["Live Adapters & FPO<br/>weather_service + satellite_service + mandi_service + fpo_records_service"]
  end

  subgraph STORE["Models, Reference Data & Local Caches"]
    ART["artifacts/*.json (ML, IDW centroids, Yield curves)"]
    DATA["data/*.db (SQLite) & data/CropDataset-Enhanced.csv"]
    EXT["External APIs (Open-Meteo • Sentinel-2/SoilGrids • Gemini • Edge-TTS)"]
  end

  PWA --> I18N
  PWA --> AUTH
  PWA --> AGRI
  PWA --> ECOSYS
  ORG_UI --> ECOSYS
  ORG_UI --> ADAPT

  AUTH --> DATA
  AGRI --> ART
  VISION --> DATA
  VISION --> EXT
  ADAPT --> DATA
  ADAPT --> EXT
```

### Agronomic Safety Design

- **Tier 1 — Deterministic Baseline ([`app/baseline_engine.py`](app/baseline_engine.py))**: Computes ICAR nutrient requirements, subtracts DAP's $18\%$ Nitrogen before sizing Urea bags, and raises heavy-rain (`> 60%`) urea-hold warnings.
- **Tier 2 — Bounded ML Residual ([`app/ml_residual.py`](app/ml_residual.py))**: Adjusts predicted $\Delta N$ within strict $\pm 15\%$ safety clamps so ML never hallucinates toxic fertilizer doses.

---

## 3. Repository Map (Where Everything Lives)

```text
khetsathi-360/
├── app/                     # FastAPI server, Pydantic schemas, domain engines, SQLite stores, adapters
├── frontend/                # Zero-build Farmer PWA (index.html, future.html, portal.html, sw.js)
│   ├── locales/             # Pre-compiled JSON UI packs (en, hi, mr, pa, bn, gu, kn, ta, te, ml)
│   ├── icons-sprite.svg     # Unified 23-icon Lucide SVG sprite referenced by <use>
│   └── assets/              # Compiled JS/CSS bundle served by /react (from client/)
├── client/                  # React 19 + TypeScript + Tailwind secondary analytics frontend
├── ml_pipeline/             # Model training (train.py) & temporal holdout gates (evaluate.py)
├── artifacts/               # Pre-trained JSON model bundles loaded at FastAPI startup
├── data/                    # 695-district CSV baseline, crop/FAO references, and runtime SQLite DBs
├── scripts/                 # Developer utilities (CI quality gate, locale/icon builder, deck generators)
├── tests/                   # 16 automated pytest/unittest suites + sample SHC image fixtures
├── docs/                    # Architecture notes, ADRs (0001–0006), PRD, glossary, runbook
├── plans/                   # Design & rollout planning records
├── presentation/            # Pitch deck PPTX, slide renders & presentation asset catalog
├── .github/workflows/ci.yml # Automated 4-phase GitHub Actions pipeline
├── render.yaml              # Primary Render native-Python deployment config
└── requirements.txt         # Python runtime dependencies
```

---

## 4. Backend Module Guide (`app/`)

Every module inside [`app/`](app/) has a single focused responsibility:

| Group | Module | What It Owns |
|:------|:-------|:-------------|
| **Entry & Contracts** | [`api.py`](app/api.py) | FastAPI app initialization, all 35 `/api/v1/*` endpoints, static/PWA routes |
| | [`contracts.py`](app/contracts.py) | Pydantic v2 request/response schemas and enum literals |
| | [`env_loader.py`](app/env_loader.py) | Lightweight `.env` loader executed cleanly before service initialization |
| **Core Agronomy & ML** | [`baseline_engine.py`](app/baseline_engine.py) | ICAR fertilizer formulas, DAP $18\%$ N-credit math, 45 kg/50 kg bag conversion |
| | [`ml_residual.py`](app/ml_residual.py) | Bounded residual $\Delta N$ predictor clamped within $\pm 15\%$ |
| | [`district_soil_model.py`](app/district_soil_model.py) | Spatial IDW interpolation & fuzzy district lookup across 695 districts |
| | [`yield_model.py`](app/yield_model.py) | District yield curves and CACP MSP / net profit ROI calculator |
| **Farmer Ecosystem** | [`farmer_auth_service.py`](app/farmer_auth_service.py) | Phone + PIN farmer accounts, bearer sessions, Plot Locker, saved advisories (`farmers.db`) |
| | [`crop_machinery_service.py`](app/crop_machinery_service.py) | Microclimate alternate-crop pop-up, plot-scaled machinery & 5-stage timelines |
| | [`seed_store_service.py`](app/seed_store_service.py) | ICAR-certified seed varieties, Govt subsidy savings & nearby stores/KVKs |
| | [`organic_engine.py`](app/organic_engine.py) | Bio-input schedule (Jeevamrit, Beejamrit, Vermicompost) & PKVY economics |
| **FPO & Markets** | [`mandi_service.py`](app/mandi_service.py) | Live/submitted mandi crop quotes & district price spread |
| | [`fpo_records_service.py`](app/fpo_records_service.py) | FPO SQLite farmer plots, harvest aggregation lots & in-season events (`fpo_records.db`) |
| **Live External & Vision** | [`weather_service.py`](app/weather_service.py) | Open-Meteo NWP live weather, FAO-56 $\text{ET}_0$, locality geocoding & stress alerts |
| | [`satellite_service.py`](app/satellite_service.py) | Copernicus Sentinel-2 NDVI/NDRE vigor & SoilGrids physical indicators |
| | [`shc_vision_service.py`](app/shc_vision_service.py) | 3-stage document guardrails + Gemini Vision OCR for Soil Health Cards |
| **Language & Voice** | [`translation_service.py`](app/translation_service.py) | English-canonical colloquial Gemini translation + SQLite cache (`translation_cache.db`) |
| | [`tts_service.py`](app/tts_service.py) | `edge-tts` Indian neural speech synthesis across all 10 supported languages |

---

## 5. Application Surfaces & Multi-Language Flow

### Web Surfaces

| Route | File | Purpose |
|:------|:-----|:--------|
| `/` (or `/ui`) | [`frontend/index.html`](frontend/index.html) | Primary Farmer PWA: 3-step advisory flow, Hub 1-tap tools, farmer login, Scientist console, voice TTS |
| `/future` (or `/organic`) | [`frontend/future.html`](frontend/future.html) | Standalone Amrit Mati Organic Transition & Bio-Input Hub |
| `/portal` (`/login`, `/investor`) | [`frontend/portal.html`](frontend/portal.html) | FPO & Enterprise Operations Portal + role landing |
| `/react` | [`frontend/index_react.html`](frontend/index_react.html) | Secondary React 19 + TypeScript analytics dashboard built from [`client/`](client/) |
| `/legacy` | [`frontend/index_v1_legacy.html`](frontend/index_v1_legacy.html) | Preserved v1 bilingual UI surface |
| `/docs` | OpenAPI UI | Interactive FastAPI documentation |

### How Translation Works (English Canonical + 9 Regional Languages)

- **Default Language**: English (`<html lang="en">`).
- **Static UI Strings**: Switching `#lang-select` (`en`, `hi`, `mr`, `pa`, `bn`, `gu`, `kn`, `ta`, `te`, `ml`) loads pre-compiled JSON packs from [`frontend/locales/`](frontend/locales/) (`118–120/120` keys per regional language).
- **Dynamic Advisory Text**: Live weather alerts, fertilizer bag sub-labels, satellite recommendations, and irrigation instructions translate on-demand through `POST /api/v1/translate`, cached permanently in SQLite (`data/translation_cache.db`) so repeat lookups serve in milliseconds while preserving doses (`kg/ha`, `%`) and chemical tokens (`DAP`, `Urea`, `MOP`).
- **Audio Narration**: `GET /api/v1/tts/synthesize` selects a matched regional `-IN` Microsoft neural voice (Punjabi `pa` uses `hi-IN-SwaraNeural`).

---

## 6. REST API Reference (`/api/v1/*`)

All schemas live in [`app/contracts.py`](app/contracts.py) and handlers in [`app/api.py`](app/api.py).

- **Health & Spatial Location**:
  - `GET /api/v1/health` — Model, bundle & 695-district liveness probe
  - `GET /api/v1/district/baseline` — District baseline lookup or IDW interpolation by `(lat, lon)` / name
  - `GET /api/v1/location/search` — Village, tehsil, and block search
  - `GET /api/v1/analytics/coverage` & `GET /api/v1/investor/metrics` — Spatial & dataset metrics
- **Advisory, Crop, Seeds & Organic**:
  - `POST /api/v1/advisory` — Core fertilizer bags, irrigation deficit, satellite vigor & rain guardrails
  - `GET /api/v1/crop/alternative-and-machinery` — Alternate crop recommendation, machinery & 5-stage calendar
  - `GET /api/v1/seed/certified-and-stores` — Certified varieties, subsidy savings & nearby stores
  - `GET /api/v1/organic/advisory` — Bio-input schedule & PKVY economics
  - `POST /api/v1/yield/predict` & `POST /api/v1/roi/estimate` — District yield prediction & CACP ROI
- **Weather, Satellite & Soil Health Card OCR**:
  - `GET /api/v1/weather` — Live Open-Meteo forecast & stress alerts
  - `GET /api/v1/satellite/vegetation` — NDVI/NDRE & SoilGrids summary
  - `POST /api/v1/shc/parse` & `POST /api/v1/shc/ocr-upload` — Soil classification & 3-stage guarded Vision OCR
- **Farmer Auth, Plots & Ecosystem Directory**:
  - `POST /api/v1/auth/login-or-register`, `POST /api/v1/auth/logout`
  - `GET|PUT /api/v1/farmers/me`
  - `POST /api/v1/farmers/me/plots`, `DELETE /api/v1/farmers/me/plots/{plot_id}`
  - `GET|POST /api/v1/farmers/me/advisories`
  - `GET /api/v1/ecosystem/directory` — Role-grouped workflows (Farmer, FPO, Soil Lab, Agro-Dealer)
- **FPO Ledger & Mandi Markets**:
  - `GET|POST /api/v1/fpo/mandi-prices` (`/quote`)
  - `GET|POST /api/v1/fpo/records`, `PATCH|DELETE /api/v1/fpo/records/{record_id}`
  - `GET|POST /api/v1/fpo/events`
- **Multi-Language & Voice**:
  - `GET /api/v1/languages`, `POST /api/v1/translate`, `GET /api/v1/tts/synthesize`

---

## 7. Quickstart & Local Commands

### Run Locally

```powershell
# 1. Create & activate virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1      # Linux/macOS: source .venv/bin/activate

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Copy environment template and optionally add GEMINI_API_KEY
Copy-Item .env.example .env      # Linux/macOS: cp .env.example .env

# 4. Start the server
uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000` for the Farmer PWA or `http://127.0.0.1:8000/docs` for Swagger API docs.

### Useful Developer Scripts (`scripts/`)

| Script | Command | What It Does |
|:-------|:--------|:-------------|
| Quality Gate | `python scripts/quality_gate.py` | Runs formatting check, Ruff lint, and full `pytest` suite |
| Icons & Locales | `python scripts/build_icons_and_locales.py` | Regenerates `frontend/icons-sprite.svg` and `frontend/locales/*.json` |
| Bilingual Parity | `python scripts/verify_bilingual_completeness.py` | Verifies `I18N` key parity across legacy/primary/organic HTML files |
| Retrain ML | `python ml_pipeline/train.py && python ml_pipeline/evaluate.py` | Retrains bundles in `artifacts/` and runs temporal holdout gates |
| React Client | `cd client && npm install && npm run build` | Rebuilds secondary `/react` client into `frontend/` |

---

## 8. Testing, Linting & Quality Gate

The repository ships **16 test suites (`100` passing tests)** in [`tests/`](tests/) covering advisory calculations, SHC document guardrails, spatial IDW, farmer auth & plot persistence, FPO SQLite records, TTS voices, 10-language translation caching, icon sprites, and frontend accessibility/XSS contracts.

```powershell
python -m ruff format --check app tests ml_pipeline scripts
python -m ruff check app tests ml_pipeline scripts
python -m pytest -q
```

---

## 9. Environment Variables & Deployment

See [`.env.example`](.env.example) for all supported configuration keys (`HOST`, `PORT`, `ENABLE_ML_RESIDUAL`, `GEMINI_API_KEY`, `GEMINI_TRANSLATION_MODEL`, and optional SQLite paths `KHETSATHI_FARMER_DB`, `KHETSATHI_FPO_DB`, `KHETSATHI_TRANSLATION_DB`).

Deployment uses Render's single native Python configuration:
- **Render (Primary)**: [`render.yaml`](render.yaml) (`autoDeploy: true` from `main`) & [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md)
- **Container Fallback (Optional)**: [`Dockerfile`](Dockerfile) & [`.dockerignore`](.dockerignore)

---

## 10. Further Reading & Docs Index

- **Architecture & Decisions**: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/adr/README.md`](docs/adr/README.md) (`ADR-0001` through `ADR-0006`)
- **Product & Vision**: [`docs/PROJECT_FOUNDATION.md`](docs/PROJECT_FOUNDATION.md) · [`docs/PRD.md`](docs/PRD.md) · [`plans/MARKET_LAUNCH_RESTYLE_PLAN.md`](plans/MARKET_LAUNCH_RESTYLE_PLAN.md)
- **Agronomic Data & Operations**: [`docs/DATA_SOURCES_AND_GLOSSARY.md`](docs/DATA_SOURCES_AND_GLOSSARY.md) · [`docs/API-CATALOG.md`](docs/API-CATALOG.md) · [`docs/RUNBOOK.md`](docs/RUNBOOK.md) · [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md)
- **Presentation Assets**: [`presentation/PRESENTATION_IMAGE_CATALOG.md`](presentation/PRESENTATION_IMAGE_CATALOG.md)
