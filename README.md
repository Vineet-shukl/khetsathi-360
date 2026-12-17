<div align="center">

<img src="frontend/icon-192.png" width="88" height="88" alt="KhetSathi 360 Logo" />

# KhetSathi 360 (`खेतसाथी 360`)

### Precision Agronomic Intelligence, Soil Health Advisory & **KhetMitra (`खेतमित्र`)** Voice Copilot

**10-Language Modular PWA • KhetMitra (`खेतमित्र`) Autonomous Tool Agent • ICAR/FAO-56 + Bounded ML Residual • SHC Vision OCR • Dedicated FPO Operations Console**

[![Live on Render](https://img.shields.io/badge/Render-Live%20Production-46E3B7?style=for-the-badge&logo=render&logoColor=0b2818)](https://khetsathi-360.onrender.com/)
[![CI Gate](https://img.shields.io/badge/CI-4--Phase%20Quality%20Gate-059669?style=for-the-badge&logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/Pytest-118%20Passing%20(19%20Suites)-10b981?style=for-the-badge&logo=pytest&logoColor=white)](tests/)
[![Coverage](https://img.shields.io/badge/Spatial%20Coverage-695%20Indian%20Districts-d97706?style=for-the-badge)](data/)
[![Languages](https://img.shields.io/badge/I18N-10%20Indian%20Languages-0d9488?style=for-the-badge)](frontend/locales/)
[![KhetMitra](https://img.shields.io/badge/Voice%20AI-KhetMitra%20(%E0%A4%96%E0%A5%87%E0%A4%A4%E0%A4%AE%E0%A4%BF%E0%A4%A4%E0%A5%8D%E0%A4%B0)-15803d?style=for-the-badge)](app/voice_agent_service.py)

[**Farmer PWA (`/`)**](https://khetsathi-360.onrender.com/) · [**FPO Operations Console (`/fpo`)**](https://khetsathi-360.onrender.com/fpo) · [**Amrit Mati Organic Hub (`/future`)**](https://khetsathi-360.onrender.com/future) · [**OpenAPI Docs (`/docs`)**](https://khetsathi-360.onrender.com/docs) · [**Health Check (`/api/v1/health`)**](https://khetsathi-360.onrender.com/api/v1/health)

</div>

---

## Table of Contents

1. [Overview & Live Surfaces](#1-overview--live-surfaces)
2. [Core Capabilities](#2-core-capabilities)
3. [System Architecture](#3-system-architecture)
4. [KhetMitra (`खेतमित्र`) Voice & Tool Engine](#4-khetmitra-खेतमित्र-voice--tool-engine)
5. [ML & Agronomic Evaluation Benchmarks](#5-ml--agronomic-evaluation-benchmarks)
6. [Repository Structure](#6-repository-structure)
7. [Backend Module Guide (`app/`)](#7-backend-module-guide-app)
8. [REST API Overview (`58` `/api/v1/*` Endpoints)](#8-rest-api-overview-58-apiv1-endpoints)
9. [Quickstart & Local Development](#9-quickstart--local-development)
10. [Quality Gate, Testing & Conventions](#10-quality-gate-testing--conventions)
11. [Environment Variables & Render Deployment](#11-environment-variables--render-deployment)
12. [Documentation Index](#12-documentation-index)

---

## 1. Overview & Live Surfaces

**KhetSathi 360** transforms Soil Health Card (SHC) diagnostics, hyperlocal NWP weather forecasts, Copernicus Sentinel-2 vegetation signals, and live CACP/APMC mandi benchmarks into exact, plot-scaled decisions for Indian smallholder farmers and Farmer Producer Organizations (FPOs).

The production application is deployed on **Render** and cleanly separates farmer-facing advisory tools from authenticated coordinator operations:

| Live Surface | Route & Production URL | Target User | Key Workflow |
| :--- | :--- | :--- | :--- |
| **Farmer Advisory PWA** | [`/`](https://khetsathi-360.onrender.com/) | Smallholder Farmers | 3-Step NPK & Irrigation Planner, Tactile Land Converter (`Bigha` / `Acre` / `Ha`), Interactive Field Task Checklist, Multilingual Sign-Up Tutorial, and Read-Only Mandi Revenue Estimator + 12-Param SHC Standards. |
| **FPO Operations Console** | [`/fpo`](https://khetsathi-360.onrender.com/fpo) | Krishi Sakhis & FPO Coordinators | Isolated Coordinator Session (`khetsathi_fpo_token`), Live Operational KPI Quick-Filters, Cluster Impact Scorecard, Farmer Lot Ledger with Estimated INR Value & CSV Export, Offline Sync Queue, and Spot Mandi Quote Publishing. |
| **Amrit Mati Organic Hub** | [`/future`](https://khetsathi-360.onrender.com/future) | Transitioning & Natural Farmers | Interactive 1-to-30 Year Soil Health Timeline Simulator, *Jeevamrit* / *Vermicompost* / *Neem Cake* schedules, PKVY 3-year subsidy economics, and institutional buyer routes. |
| **Interactive API Explorer** | [`/docs`](https://khetsathi-360.onrender.com/docs) | Developers & Integrators | Live Swagger / OpenAPI 3.1 documentation for all `58` versioned `/api/v1/*` endpoints. |

---

## 2. Core Capabilities

| Pillar | What Farmers & FPOs Get |
| :--- | :--- |
| **3-Step Farm & Crop Planner** | Interactive satellite map & polygon area measurement across **695 Indian districts** (`36` States/UTs), Phone + PIN **Plot Locker**, 6 major crops (`wheat`, `rice`, `maize`, `mustard`, `gram`, `sugarcane`), live **Open-Meteo** FAO-56 $\text{ET}_0$, and **Sentinel-2 / SoilGrids** vigor indicators. |
| **ICAR + Bounded ML Bag Sizing** | Deterministic nutrient math deducting **DAP's 18% Nitrogen credit** before computing exact **DAP (50 kg)**, **Urea (45 kg)**, and **MOP (50 kg)** bag counts, protected by $\pm 15\%$ ML residual bounds and heavy-rain (`> 60%`) urea-hold guardrails. |
| **SHC Vision OCR & Spatial IDW** | Upload smartphone photos or PDFs of official 12-parameter **DAC&FW Soil Health Cards** via Gemini Vision (with 3-stage non-SHC document rejection) or auto-hydrate district soil baselines via **Spatial IDW interpolation**. |
| **KhetMitra (`खेतमित्र`) Voice AI** | Conversational field copilot across Hindi, English, and regional Indian languages with **Sarvam → Groq → Gemini** ASR cascade, **11 grounded platform tools**, persistent **Mute toggle**, and natural agronomic speech normalization. |
| **Multilingual Onboarding & 10 Locales** | Instant UI switching across `10` Indian languages (`en`, `hi`, `mr`, `pa`, `bn`, `gu`, `kn`, `ta`, `te`, `ml`) plus an automatic 4-step **Sign-Up Onboarding Tutorial** rendered in the farmer's preferred language. |
| **Role-Separated FPO & Mandi Engine** | Unified **CACP 2025–26 MSP** benchmarks (`Wheat ₹2,585/q`, `Rice ₹2,369/q`, `Maize ₹2,400/q`, `Mustard ₹6,200/q`, `Gram ₹5,875/q`, `Sugarcane ₹340/q`), authenticated FPO write protection, cohort dose-recall audits, and PostgreSQL / SQLite WAL persistence. |

---

## 3. System Architecture

```mermaid
flowchart TD
  subgraph UI["Modular Zero-Build Frontend PWA (frontend/)"]
    FARMER["Farmer PWA (/ -> index.html + farmer-modules.js)<br/>3-Step Planner • Land Slider • Task Checklist • Read-Only Mandi Calc"]
    FPO_UI["FPO Operations Console (/fpo -> fpo.html + fpo-console.js)<br/>Isolated Coordinator Auth • Cluster KPIs • Lot Ledger • Offline Queue"]
    ORG_UI["Amrit Mati Hub (/future -> future.html)<br/>30-Year Soil Simulator • PKVY Bio-Inputs & Buyer Routes"]
    SHARED["Shared Design System & Offline Layer<br/>styles.css • vaani-copilot.js • sw.js (v5.7) • 39 SVG Icons • 10 Locales"]
  end

  subgraph API["FastAPI Gateway (app/api.py + app/contracts.py · 58 /api/v1 Routes)"]
    HARDEN["Launch Hardening Middleware (launch_hardening.py)<br/>Bounded Sliding-Window Rate Limiter • Security Headers • Role Auth Guards"]
    AGENT["KhetMitra Voice & Tool Orchestrator<br/>voice_asr_service -> voice_nlu_service -> voice_agent_service<br/>11 Grounded Tools (khetmitra_tools.py)"]
    AGRI["Agronomy & ML Core<br/>baseline_engine • ml_residual • district_soil_model • yield_model"]
    ECOSYS["Ecosystem & Seasonal Services<br/>crop_machinery • seed_store • organic_engine • season_analytics • pilot_service"]
    VISION["Vision, Translation & Speech<br/>shc_vision_service • translation_service • tts_service"]
    STORE["Dual Storage & Live Data Adapters<br/>db.py (PostgreSQL / SQLite WAL) • farmer_auth • fpo_records • weather • satellite • mandi"]
  end

  subgraph EXT["Pre-Trained Model Bundles & External Providers"]
    ART["artifacts/*.json (Minified Residual ML, 695-District IDW, Yield, Voice Intent & Symptom NLU)"]
    CLOUD["External APIs (Sarvam ASR • Groq LLM/Whisper • Gemini Vision • Open-Meteo • Edge-TTS)"]
  end

  FARMER --> SHARED
  FPO_UI --> SHARED
  ORG_UI --> SHARED
  UI --> HARDEN --> API
  AGENT --> AGRI & ECOSYS & VISION & STORE
  AGRI --> ART
  AGENT & VISION & STORE --> CLOUD
```

---

## 4. KhetMitra (`खेतमित्र`) Voice & Tool Engine

KhetMitra combines low-latency rural speech recognition, Indic phonetic entity repair, multi-turn LLM tool execution, deterministic offline fallback, and pronunciation-normalized neural speech:

| Stage | Pipeline & Failover Cascade | Engineering Guarantee |
| :--- | :--- | :--- |
| **1. Audio Capture & ASR** | Browser Mic (`MediaRecorder` + RMS VAD) → **Sarvam Saaras v3** → **Groq Whisper Large v3 Turbo** → **Gemini** → Web Speech API | Handles rural Hindi, Hinglish, and regional accents with domain prompting and noise filtering. |
| **2. Local NLU Guardrails** | `voice_features.py` filler cleaning + **ML #2 Lexicon Trie Repair** + **ML #1 Intent Classifier** + **ML #3 Symptom Triage** | Repairs phonetic spellings (`yuria` → Urea), normalizes local land units (`bigha`/`acre` → `ha`), and escalates critical crop symptoms to **KCC Helpline `1800-180-1551`**. |
| **3. Autonomous Tool Loop** | **Groq `openai/gpt-oss-120b`** (up to 5 reasoning turns) → **Gemini Flash-Lite** → **Offline Sovereign NLU (`khetmitra-nlu`)** | Hydrates authenticated farmer plots, season logs & Soil Cards, executing **11 grounded tools** (`switch_active_plot`, `create_farm_plot`, `log_field_action`, `calculate_fertilizer_and_advisory`, `get_live_weather_and_spray_check`, `get_mandi_prices_and_fpo_ledger`, `diagnose_crop_symptom`, `compare_crops_and_organic_roi`, `get_plot_season_tasks`, `start_or_update_plot_season`, `execute_ui_command`). |
| **4. Mute & Neural Speech** | Persistent **Mute Toggle (`ks_mitra_muted`)** + `prepare_spoken_text` + **Edge Neural TTS (`edge-tts`)** + `window.KhetMitra.formatForSpeech` | Muting halts audio immediately and passes `include_audio: false` to save mobile data; unmuted playback expands shorthand (`ha` → `"hectare"` / `"हेक्टेयर"`, `/q`, `kg/ha`, `°C`, `DAP`, `MSP`) for natural pronunciation. |

---

## 5. ML & Agronomic Evaluation Benchmarks

Evaluated deterministically via [`ml_pipeline/evaluate.py`](ml_pipeline/evaluate.py) across **695 Indian districts** and temporal holdout splits (`year > 2015`, `1,896` holdout samples):

| Model / Promotion Gate | Minified Artifact | Verified Holdout Metric | Gate Status |
| :--- | :--- | :--- | :--- |
| **Nitrogen Residual (`hybrid-ridge-v2-real-seed42`)** | [`artifacts/model_bundle.json`](artifacts/model_bundle.json) | **1.245 kg N/ha** MAE vs naive **3.084** (**59.6% improvement**) | Pass (`>= 25%` req.) |
| **Agro-Climatic Max Zone Error** | [`artifacts/model_bundle.json`](artifacts/model_bundle.json) | **3.822 kg N/ha** max zone MAE (`< 0.01 ms` p95 latency) | Pass (`<= 5.0 kg N/ha`) |
| **District Spatial Soil Baseline (`695` districts)** | [`artifacts/district_soil_bundle.json`](artifacts/district_soil_bundle.json) | Low-N MAE **19.30** (vs `34.85`) · Low-P **12.58** (vs `15.20`) · Low-K **12.20** (vs `16.90`) | Pass |
| **Yield & CACP ROI Model (`yield-ridge-v1-real`)** | [`artifacts/yield_model_bundle.json`](artifacts/yield_model_bundle.json) | **100.0% CI coverage** across 6 crops & **1,299** district-crop curves | Pass |
| **Voice Intent Classifier (ML #1)** | [`artifacts/voice_intent_bundle.json`](artifacts/voice_intent_bundle.json) | **0.9736** holdout Macro-F1 (`0.56 ms` p95 inference) | Pass |
| **Indic Phonetic Lexicon Repair (ML #2)** | [`artifacts/voice_lexicon_trie.json`](artifacts/voice_lexicon_trie.json) | **100.0%** Top-1 phonetic entity resolution | Pass |
| **Crop Symptom & SHC Triage (ML #3)** | [`artifacts/symptom_triage_bundle.json`](artifacts/symptom_triage_bundle.json) | **100.0%** Top-2 symptom recall + KCC/KVK escalation | Pass |

---

## 6. Repository Structure

```text
khetsathi-360/
├── app/                         # 28 FastAPI, agronomy, ML, voice, vision, auth, FPO & DB modules
├── frontend/                    # Modular zero-build PWA (offline-capable via Service Worker v5.7)
│   ├── index.html               # Farmer Advisory PWA & Read-Only Mandi Revenue/SHC View
│   ├── farmer-modules.js        # Modular SHC OCR, Leaflet Map Pointer, Machinery, Seeds & Onboarding Tutorial
│   ├── fpo.html                 # Dedicated FPO & Krishi Sakhi Operations Console (/fpo)
│   ├── fpo-console.js           # Coordinator Auth, Cluster Impact Scorecard, Lot Ledger & Offline Sync Queue
│   ├── future.html              # Amrit Mati 30-Year Soil Health Simulator & Organic Hub (/future)
│   ├── styles.css               # Shared glassmorphism design tokens, tactile micro-interactions & print slip CSS
│   ├── vaani-copilot.js         # KhetMitra Voice AI HUD, mute state & client speech normalizer
│   ├── sw.js                    # Network-first offline Service Worker & API cache
│   ├── icons-sprite.svg         # Unified 39-symbol Lucide SVG icon sprite
│   └── locales/                 # 10 JSON UI locale packs (en, hi, mr, pa, bn, gu, kn, ta, te, ml)
├── artifacts/                   # Minified pre-trained JSON model bundles loaded at startup (~1.27 MB total)
├── ml_pipeline/                 # Reproducible training, voice dataset generation & holdout evaluation gates
├── data/                        # 695-district agronomic tables, symptom knowledge base & SQLite fallback dir
├── scripts/                     # Plankton 3-phase quality gate, icon/locale builder & bilingual parity verifier
├── tests/                       # 19 pytest/unittest suites (118 passing tests) + SHC sample fixtures
├── docs/                        # System architecture, 6 ADRs, PRD, API catalog, data glossary & runbook
├── .github/workflows/ci.yml     # Automated 4-phase GitHub Actions CI pipeline
├── Dockerfile                   # Production container image with stdlib HTTP healthcheck
├── render.yaml                  # Render BluePrint deployment manifest (autoDeploy on main)
└── requirements.txt             # Pinned Python runtime dependencies
```

---

## 7. Backend Module Guide (`app/`)

| Domain | Module | Responsibility |
| :--- | :--- | :--- |
| **Gateway & Security** | [`api.py`](app/api.py) | FastAPI gateway, **58** `/api/v1/*` routes, PWA routes (`/`, `/fpo`, `/future`), FPO write guards |
| | [`contracts.py`](app/contracts.py) | Strict Pydantic v2 request/response schemas and validated enums |
| | [`db.py`](app/db.py) | Unified PostgreSQL (`DATABASE_URL`) and local SQLite WAL connection & DDL manager |
| | [`launch_hardening.py`](app/launch_hardening.py) | Bounded `SlidingWindowRateLimiter`, anti-spoof IP resolution, CORS, CSP/Permissions headers, SEO sitemap |
| | [`env_loader.py`](app/env_loader.py) | Deterministic `.env` loader prior to service initialization |
| **KhetMitra Voice AI** | [`voice_agent_service.py`](app/voice_agent_service.py) | Multi-turn KhetMitra reasoning loop (**Groq → Gemini → Offline Sovereign NLU**) + regional translation |
| | [`khetmitra_tools.py`](app/khetmitra_tools.py) | Authenticated farmer context hydrator, proactive briefings & **11 executable platform tools** |
| | [`voice_asr_service.py`](app/voice_asr_service.py) | Multi-provider rural speech ASR cascade (**Sarvam Saaras v3 → Groq Whisper → Gemini**) |
| | [`voice_nlu_service.py`](app/voice_nlu_service.py) | Pure-NumPy intent classifier, phonetic lexicon repair & symptom triage |
| | [`voice_features.py`](app/voice_features.py) | Filler stripping, Indic numeral normalization, self-correction parsing & n-gram hashing |
| | [`tts_service.py`](app/tts_service.py) | Agronomic speech normalizer (`prepare_spoken_text`) + **Edge Neural TTS** across 10 languages |
| **Agronomy & ML** | [`baseline_engine.py`](app/baseline_engine.py) | Tier-1 ICAR STCR dosing, DAP 18% N credit, commercial bag rounding & rain guardrails |
| | [`ml_residual.py`](app/ml_residual.py) | Tier-2 bounded Nitrogen residual model clamped within $\pm 15\%$ |
| | [`district_soil_model.py`](app/district_soil_model.py) | 695-district Spatial IDW interpolation & 36-State/UT agro-climatic zone mapping |
| | [`yield_model.py`](app/yield_model.py) | District-crop yield curves, unified CACP 2025–26 `MSP_TABLE`, C2 costs & `ROIEstimate` math |
| **Farmer & Season** | [`farmer_auth_service.py`](app/farmer_auth_service.py) | Phone + PIN sessions, Plot Locker, daily weather backfill, action logs & full data export |
| | [`season_analytics_service.py`](app/season_analytics_service.py) | Crop growth-stage phenology, water deficit balance & prioritized field task checklists |
| | [`crop_machinery_service.py`](app/crop_machinery_service.py) | Microclimate alternative crops, plot-scaled implements & crop-specific 5-stage lifecycles |
| | [`seed_store_service.py`](app/seed_store_service.py) | Certified seed varieties, DBT subsidy calculations & coordinate-aware KVK / Block seed stores |
| | [`organic_engine.py`](app/organic_engine.py) | Bio-input packages (*Jeevamrit*, *Vermicompost*, *Neem Cake*) & PKVY subsidy ROI |
| **FPO, Markets & Vision** | [`fpo_records_service.py`](app/fpo_records_service.py) | FPO farmer lot ledger, cluster enrollments, fertilizer ledgers, recall audits & CSV/JSON exports |
| | [`pilot_service.py`](app/pilot_service.py) | Cohort KPI aggregation (DAP bags saved, changed input decision %, net gain per hectare) |
| | [`mandi_service.py`](app/mandi_service.py) | Live Agmarknet / FPO spot quotes vs unified CACP MSP benchmarks across agro-climatic zones |
| | [`weather_service.py`](app/weather_service.py) | Open-Meteo NWP forecast, optional WeatherAPI tier, NASA POWER failover & FAO-56 $\text{ET}_0$ |
| | [`satellite_service.py`](app/satellite_service.py) | Crop-duration-scaled Sentinel-2 NDVI/NDRE canopy vigor & SoilGrids 250m topsoil metrics |
| | [`shc_vision_service.py`](app/shc_vision_service.py) | 3-stage document guardrail + Gemini Vision OCR with DAC&FW district baseline offline fallback |
| | [`translation_service.py`](app/translation_service.py) | Colloquial Gemini translation + persistent cache preserving units and nutrient formulas |

---

## 8. REST API Overview (`58` `/api/v1/*` Endpoints)

Full interactive request/response schemas are available at [`/docs`](https://khetsathi-360.onrender.com/docs) and defined in [`app/contracts.py`](app/contracts.py).

<details>
<summary><strong>Expand endpoint catalog by domain</strong></summary>

- **Health, Geography & Ecosystem (`5`)**
  - `GET|HEAD /api/v1/health` · `GET /api/v1/district/baseline` · `GET /api/v1/location/search` · `GET /api/v1/analytics/coverage` · `GET /api/v1/ecosystem/directory`
- **Agronomy, Weather, Satellite, Seeds & SHC Vision (`10`)**
  - `POST /api/v1/advisory` · `GET /api/v1/weather` · `GET /api/v1/satellite/vegetation` · `GET /api/v1/crop/alternative-and-machinery` · `GET /api/v1/seed/certified-and-stores` · `GET /api/v1/organic/advisory` · `POST /api/v1/yield/predict` · `POST /api/v1/roi/estimate` · `POST /api/v1/shc/parse` · `POST /api/v1/shc/ocr-upload`
- **KhetMitra Voice AI, TTS & Translation (`7`)**
  - `GET /api/v1/voice/briefing` · `POST /api/v1/voice/transcribe` · `POST /api/v1/voice/chat` · `POST /api/v1/voice/feedback` · `GET /api/v1/tts/synthesize` · `GET /api/v1/languages` · `POST /api/v1/translate`
- **Farmer Auth, Plot Locker & Seasonal Ledger (`18`)**
  - `POST /api/v1/auth/login-or-register` · `POST /api/v1/auth/login` · `POST /api/v1/auth/register` · `POST /api/v1/auth/logout` · `GET|PUT /api/v1/farmers/me` · `POST /api/v1/farmers/me/plots` · `DELETE /api/v1/farmers/me/plots/{plot_id}` · `PATCH /api/v1/farmers/me/plots/{plot_id}/season` · `GET /api/v1/farmers/me/plots/{plot_id}/season-weather` · `POST /api/v1/farmers/me/plots/{plot_id}/actions` · `GET|PUT /api/v1/farmers/me/plots/{plot_id}/baseline` · `GET|PUT /api/v1/farmers/me/plots/{plot_id}/outcome` · `GET|POST /api/v1/farmers/me/advisories` · `GET /api/v1/farmers/me/export` · `POST /api/v1/feedback`
- **FPO Operations, Cluster Cohorts & Mandi Quotes (`18`)**
  - `POST /api/v1/auth/fpo/register` · `POST /api/v1/auth/fpo/login` · `GET|POST /api/v1/fpo/clusters` · `POST /api/v1/fpo/clusters/{cluster_id}/onboard-farmer` · `GET /api/v1/fpo/clusters/{cluster_id}/enrollments` · `GET /api/v1/fpo/clusters/{cluster_id}/pilot-kpis` · `GET /api/v1/fpo/clusters/{cluster_id}/pilot-export` · `GET|PUT /api/v1/fpo/enrollments/{enrollment_id}/fertilizer-ledger` · `PUT /api/v1/fpo/enrollments/{enrollment_id}/outcome` · `PATCH /api/v1/fpo/enrollments/{enrollment_id}/recall` · `POST /api/v1/fpo/enrollments/{enrollment_id}/alert-compliance` · `GET /api/v1/fpo/mandi-prices` · `POST /api/v1/fpo/mandi-prices/quote` · `GET|POST /api/v1/fpo/records` · `PATCH|DELETE /api/v1/fpo/records/{record_id}` · `GET|POST /api/v1/fpo/events`

</details>

---

## 9. Quickstart & Local Development

### Linux / macOS

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # Optional: runs 100% offline/deterministically even without external keys
uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

### Windows (PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

### Local Surfaces
- **Farmer PWA**: `http://127.0.0.1:8000/`
- **FPO Operations Console**: `http://127.0.0.1:8000/fpo`
- **Amrit Mati Organic Hub**: `http://127.0.0.1:8000/future`
- **Swagger OpenAPI UI**: `http://127.0.0.1:8000/docs`

### Developer Commands

| Command | Purpose |
| :--- | :--- |
| `python scripts/quality_gate.py` | Runs the 3-phase Plankton gate (`ruff format --check`, `ruff check`, full `pytest` suite) |
| `python scripts/verify_bilingual_completeness.py` | Verifies 100% Hindi/English `I18N` and DOM `idMap` parity across HTML templates |
| `python ml_pipeline/evaluate.py` | Evaluates residual ML, 695-district spatial IDW, yield CI coverage, and voice NLU promotion gates |
| `python scripts/build_icons_and_locales.py` | Rebuilds `frontend/icons-sprite.svg` (`39` icons) and syncs `frontend/locales/*.json` (`10` languages) |

---

## 10. Quality Gate, Testing & Conventions

The repository ships with **19 automated test suites (`118` passing tests)** under [`tests/`](tests/) and a 4-phase GitHub Actions pipeline ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) running on every push and pull request to `main`.

> [!IMPORTANT]
> **Core Engineering & Voice Conventions**
> 1. **Unified Brand Identity (`KhetMitra` / `खेतमित्र`)**: Always use `KhetMitra` (`खेतमित्र`) across UI labels, voice prompts, mode tags (`khetmitra-groq-120b`, `khetmitra-nlu`), and docs — never introduce legacy or western assistant persona names (enforced by [`tests/test_voice_agent.py`](tests/test_voice_agent.py)).
> 2. **Natural Agronomic Speech Pronunciation**: Pass all spoken text through [`prepare_spoken_text`](app/tts_service.py) on the backend and [`window.KhetMitra.formatForSpeech`](frontend/vaani-copilot.js) on the client so units (`ha`, `kg/ha`, `/q`, `°C`, `₹`) and acronyms (`DAP`, `MOP`, `NPK`, `MSP`, `FPO`, `SHC`, `PKVY`) are spoken naturally.
> 3. **Zero-Hallucination Grounding & Cache Hygiene**: Never fabricate fertilizer doses or MSP rates outside [`app/baseline_engine.py`](app/baseline_engine.py), [`app/yield_model.py`](app/yield_model.py), and [`app/khetmitra_tools.py`](app/khetmitra_tools.py). Bump `CACHE_NAME` in [`frontend/sw.js`](frontend/sw.js) alongside `?v=` asset tags whenever static JS/CSS changes.

---

## 11. Environment Variables & Render Deployment

All optional configuration variables are documented in [`.env.example`](.env.example). **Never commit `.env` or raw credentials.**

| Variable | Purpose | Default / Fallback Behavior |
| :--- | :--- | :--- |
| `PORT` / `HOST` | Uvicorn server binding (auto-injected by Render) | `8000` / `0.0.0.0` |
| `DATABASE_URL` | PostgreSQL connection URI (Render Postgres / Neon / Supabase) | Local SQLite WAL databases under `data/` |
| `ENABLE_ML_RESIDUAL` | Toggle Tier-2 $\pm 15\%$ ML Nitrogen residual adjustment | `"true"` |
| `ENABLE_KHETMITRA_LLM` | Toggle cloud LLM tool-calling loop in KhetMitra | `"true"` (gracefully falls back to `khetmitra-nlu`) |
| `SARVAM_API_KEY` | Primary Indian rural speech ASR (`sarvam-saaras-v3`) | Failover to Groq Whisper → Gemini → Web Speech |
| `GROQ_API_KEY` | Groq Whisper ASR + `openai/gpt-oss-120b` agent reasoning | Failover to Gemini → deterministic offline NLU |
| `GEMINI_API_KEY` | SHC Vision OCR, regional translation & voice failover | Deterministic DAC&FW district baselines & locale packs |
| `KHETSATHI_FPO_ONBOARD_SECRET` | Invite secret for registering new FPO Coordinators | Protects `/api/v1/auth/fpo/register` |
| `ALLOWED_ORIGINS` | Comma-separated production CORS allowlist | Localhost & `https://khetsathi-360.onrender.com` |
| `KHETSATHI_RATE_LIMIT_ENABLED` | Sliding-window API rate limiter toggle | `"true"` |

### Deploying on Render
1. **Blueprint (`render.yaml`)**: Connect the GitHub repository on Render; [`render.yaml`](render.yaml) configures the web service (`uvicorn app.api:app --host 0.0.0.0 --port $PORT`), `/api/v1/health` zero-downtime health probe, and `autoDeploy: true` from `main`.
2. **Docker (`Dockerfile`)**: Alternatively build and run anywhere via Docker:
   ```bash
   docker build -t khetsathi-360 .
   docker run -p 8000:8000 khetsathi-360
   ```
   See [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) for step-by-step cloud setup instructions.

---

## 12. Documentation Index

- **Architecture & ADRs**: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/adr/README.md`](docs/adr/README.md) (`ADR-0001`–`ADR-0006`)
- **Product & Requirements**: [`docs/PROJECT_FOUNDATION.md`](docs/PROJECT_FOUNDATION.md) · [`docs/PRD.md`](docs/PRD.md)
- **API, Data & Operations**: [`docs/API-CATALOG.md`](docs/API-CATALOG.md) · [`docs/DATA_SOURCES_AND_GLOSSARY.md`](docs/DATA_SOURCES_AND_GLOSSARY.md) · [`docs/ENV.md`](docs/ENV.md) · [`docs/RUNBOOK.md`](docs/RUNBOOK.md) · [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md) · [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md)
- **Research & Field Protocol**: [`docs/FIELD-RESEARCH-PROTOCOL.md`](docs/FIELD-RESEARCH-PROTOCOL.md) · [`docs/SCHOLAR-EVALUATION.md`](docs/SCHOLAR-EVALUATION.md)
