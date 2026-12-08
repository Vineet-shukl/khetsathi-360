<div align="center">

<img src="frontend/icon-192.png" width="88" height="88" alt="KhetSathi 360 Logo" />

# KhetSathi 360 (`खेतसाथी 360`)

### Precision Agronomic Intelligence, Soil Advisory & **KhetMitra (`खेतमित्र`)** Voice Copilot

**10-Language Zero-Build PWA • KhetMitra (`खेतमित्र`) Autonomous Tool Agent • ICAR/FAO-56 + Bounded ML Residual • SHC Vision OCR • FPO & Mandi Console**

[![CI Gate](https://img.shields.io/badge/CI-4--Phase%20Quality%20Gate-059669?style=for-the-badge&logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Tests](https://img.shields.io/badge/Pytest-116%20Passing%20(18%20Suites)-10b981?style=for-the-badge&logo=pytest&logoColor=white)](tests/)
[![Districts](https://img.shields.io/badge/Spatial%20Coverage-695%20Indian%20Districts-d97706?style=for-the-badge)](data/)
[![Languages](https://img.shields.io/badge/I18N-10%20Indian%20Languages-0d9488?style=for-the-badge)](frontend/locales/)
[![KhetMitra](https://img.shields.io/badge/Voice%20AI-KhetMitra%20(%E0%A4%96%E0%A5%87%E0%A4%A4%E0%A4%AE%E0%A4%BF%E0%A4%A4%E0%A5%8D%E0%A4%B0)-15803d?style=for-the-badge)](app/voice_agent_service.py)

[**Live App (Render)**](https://khetsathi-360.onrender.com/) · [**Farmer PWA (`/`)**](https://khetsathi-360.onrender.com/) · [**Amrit Mati Organic Hub (`/future`)**](https://khetsathi-360.onrender.com/future) · [**Swagger Docs (`/docs`)**](https://khetsathi-360.onrender.com/docs)

</div>

---

## Navigation

[Capabilities](#1-core-capabilities) · [Conventions & Instructions](#2-project-conventions-naming--voice-instructions) · [Architecture](#3-system-architecture) · [KhetMitra Agent](#4-khetmitra-खेतमित्र-voice--tool-engine) · [ML Benchmarks](#5-ml--voice-pipeline-benchmarks) · [Repo Map](#6-repository-map) · [Modules (`app/`)](#7-backend-module-guide-app) · [REST API](#8-rest-api-reference-45-endpoints-apiv1) · [Quickstart](#9-quickstart--local-development) · [Quality Gate](#10-testing-linting--ci-quality-gate) · [Deployment](#11-environment-variables--deployment) · [Docs](#12-documentation-index)

---

## 1. Core Capabilities

**KhetSathi 360** turns complex soil lab metrics, live weather forecasts, satellite vegetation indices, and market prices into clear, verified action for Indian smallholder farmers across mobile and web:

| Pillar | What Farmers & FPOs Get |
| :--- | :--- |
| **3-Step Farm & Crop Planner** | Interactive satellite map & village/block lookup across **695 Indian districts**, Phone + PIN **Plot Locker**, crop selection (`wheat`, `rice`, `mustard`, `maize`, `sugarcane`), live **Open-Meteo** FAO-56 $\text{ET}_0$, and **Sentinel-2 / SoilGrids** health signals. |
| **ICAR + Bounded ML Bag Sizing** | Deterministic nutrient math deducting **DAP's 18% Nitrogen credit** before computing exact **DAP (50 kg)**, **Urea (45 kg)**, and **MOP (50 kg)** bag counts, protected by $\pm 15\%$ ML residual clamps and heavy-rain (`> 60%`) urea-hold warnings. |
| **SHC Vision OCR & Spatial IDW** | Upload photos of physical **Soil Health Cards (SHC)** via Gemini Vision (with 3-stage non-SHC document rejection) or auto-hydrate soil N/P/K baselines using 695-district **Spatial IDW interpolation**. |
| **KhetMitra (`खेतमित्र`) Voice AI** | Bilingual Hindi/English & regional conversational agent with **Sarvam → Groq → Gemini** speech recognition, **11 executable platform tools**, live plot awareness, persistent **Mute toggle**, and natural agronomic TTS pronunciation. |
| **Amrit Mati Organic Hub (`/future`)** | Complete organic conversion plans (*Jeevamrit*, *Beejamrit*, *Vermicompost*), PKVY subsidy ROI comparison vs conventional farming, certified seed subsidies, and nearby KVK / Govt seed stores. |
| **FPO Cluster & Mandi Console** | Harvest aggregation lot tracking, member records, and live CACP MSP vs district mandi spreads backed by PostgreSQL (`DATABASE_URL`) or zero-config SQLite WAL stores. |

---

## 2. Project Conventions, Naming & Voice Instructions

> [!IMPORTANT]
> Follow these mandatory engineering, terminology, and voice UX rules for every code edit, prompt update, test, and documentation change in this repository.

1. **Unified Indian Brand Identity — Always `KhetMitra` (`खेतमित्र`)**
   - Every user-facing title, hero button, mobile dock button, modal header (`KhetMitra · खेतमित्र`), LLM system prompt, greeting, mode badge (`khetmitra-groq-120b`, `khetmitra-gemini-3.5`, `khetmitra-nlu`), module name ([`app/khetmitra_tools.py`](app/khetmitra_tools.py)), and log copy must use **`KhetMitra` / `खेतमित्र`**.
   - **Never** introduce fictional western persona names or deprecated alternate assistant codenames anywhere in docs, prompts, code comments, UI labels, or tests. Automated contract tests in [`tests/test_voice_agent.py`](tests/test_voice_agent.py) actively enforce clean naming compliance.

2. **Natural Agronomic Speech Pronunciation (Mandatory for All TTS)**
   - Spoken responses must sound natural when read aloud by Indian neural voices (`hi-IN-SwaraNeural`, `en-IN-NeerjaNeural`) and browser Web Speech APIs — **never** leave raw abbreviations to be mispronounced literally:
     - `ha` → **`"hectare"` / `"hectares"` (`en`)** or **`"हेक्टेयर"` (`hi`/`mr`/`pa`)** (strictly boundary-safe so words like `"has"`, `"had"`, and `"Maharajganj"` stay untouched)
     - `kg/ha`, `t/ha`, `q/ha`, `/q`, `g/L`, `ml/L`, `km/h` → full spoken units (`"kilograms per hectare"`, `"per quintal"`, `"grams per liter"`, `"kilometers per hour"` / `"किलोग्राम प्रति हेक्टेयर"`, `"प्रति क्विंटल"`, `"ग्राम प्रति लीटर"`)
     - `°C`, `%`, `₹`, numeric ranges (`2-3`), and acronyms (`DAP`, `MOP`, `NPK`, `SSP`, `MSP`, `FPO`, `KVK`, `SHC`, `PKVY`, `pH`, `ZnSO4`, `CO2`) → expanded phonetically before synthesis
   - Every voice and audio endpoint must pass text through [`prepare_spoken_text`](app/tts_service.py) on the backend and [`window.KhetMitra.formatForSpeech`](frontend/vaani-copilot.js) on the client before `SpeechSynthesisUtterance` playback.

3. **Zero-Hallucination Grounding & Agronomic Safety**
   - Never fabricate fertilizer bags, MSP/mandi prices, forecasts, or farmer plot details outside [`app/baseline_engine.py`](app/baseline_engine.py), [`app/ml_residual.py`](app/ml_residual.py), and grounded tools in [`app/khetmitra_tools.py`](app/khetmitra_tools.py).
   - Keep `frontend/sw.js` cache versioning (`CACHE_NAME`) and `?v=` script query tags in [`frontend/index.html`](frontend/index.html) and [`frontend/future.html`](frontend/future.html) bumped together whenever frontend scripts change.

4. **Pre-Push Verification Standard**
   - Every PR/commit must pass formatting, Ruff lint, ML promotion gates, and regression tests via `python scripts/quality_gate.py` and `python ml_pipeline/evaluate.py` with zero skipped checks and zero secret leaks.

---

## 3. System Architecture

```mermaid
flowchart TD
  subgraph UI["Frontend Zero-Build PWA (frontend/)"]
    PWA["Primary PWA (/ -> index.html)<br/>3-Step Planner • Farmer Locker • FPO Ledger • 39 SVG Icons"]
    AGENT_UI["KhetMitra HUD (vaani-copilot.js)<br/>Voice Loop • Mute Toggle • Spoken Speech Normalizer"]
    ORG_UI["Amrit Mati Organic Hub (/future -> future.html)"]
    SW["Network-First Service Worker (sw.js) + 10 Locale JSON Packs"]
  end

  subgraph API["FastAPI Gateway (app/api.py + app/contracts.py · 45 Routes)"]
    AGENT["KhetMitra Orchestrator<br/>voice_asr_service -> voice_nlu_service -> voice_agent_service<br/>11 Grounded Tools (khetmitra_tools.py)"]
    AGRI["Agronomy & ML Core<br/>baseline_engine + ml_residual + district_soil_model + yield_model"]
    ECOSYS["Field & Organic Services<br/>crop_machinery + seed_store + organic_engine + season_analytics"]
    VISION["Vision, Translation & Speech<br/>shc_vision_service + translation_service + tts_service"]
    DATA_STORE["Dual Storage & Live Adapters<br/>db.py (PostgreSQL / SQLite WAL) • farmer_auth • fpo_records • weather • satellite • mandi"]
  end

  subgraph EXT["Pre-Trained Bundles & External Services"]
    ART["artifacts/*.json (Residual ML, Spatial IDW, Yield, Intent/Symptom NLU)"]
    CLOUD["External APIs (Sarvam ASR • Groq LLM/Whisper • Gemini Vision • Open-Meteo • Edge-TTS)"]
  end

  UI --> API
  PWA --> AGENT_UI
  PWA --> SW
  ORG_UI --> AGENT_UI
  AGENT --> AGRI
  AGENT --> ECOSYS
  AGENT --> VISION
  AGENT --> DATA_STORE
  AGRI --> ART
  AGENT --> CLOUD
  VISION --> CLOUD
  DATA_STORE --> CLOUD
```

---

## 4. KhetMitra (`खेतमित्र`) Voice & Tool Engine

KhetMitra combines speech capture, Indic phonetic repair, multi-step LLM tool-calling, offline Pure-NumPy intelligence, and pronunciation-normalized voice synthesis:

| Stage | Pipeline & Fallback Chain | What It Guarantees |
| :--- | :--- | :--- |
| **1. Audio Capture & ASR** | Browser Mic (`MediaRecorder` + RMS VAD) → **Sarvam Saaras v3** → **Groq Whisper Large v3 Turbo** → **Gemini** → Web Speech API | Works across rural Hindi, Hinglish, and regional farmer accents with transcript cleanup & domain prompting. |
| **2. Local NLU Guardrails** | `voice_features.py` filler removal + **ML #2 Lexicon Trie Repair** + **ML #1 Intent Classifier** + **ML #3 Symptom Triage** | Repairs garbled crop/chemical spellings (`yuria` → Urea), converts regional units (`bigha`/`acre` → hectares), and escalates high-risk symptoms to **KVK Helpline `1800-180-1551`**. |
| **3. Autonomous Tool Loop** | **Groq `openai/gpt-oss-120b`** (up to 5 reasoning turns) → **Gemini `gemini-3.5-flash-lite`** → **Offline Sovereign NLU (`khetmitra-nlu`)** | Reads authenticated farmer profile, plots, season calendar & Soil Cards, then invokes **11 grounded tools** (`switch_active_plot`, `create_farm_plot`, `log_field_action`, `calculate_fertilizer_and_advisory`, `get_live_weather_and_spray_check`, `get_mandi_prices_and_fpo_ledger`, `diagnose_crop_symptom`, `compare_crops_and_organic_roi`, `get_plot_season_tasks`, `start_or_update_plot_season`, `execute_ui_command`). |
| **4. Mute & Speech Synthesis** | Persistent **Mute Toggle (`ks_mitra_muted`)** + `prepare_spoken_text` + **Edge Neural TTS (`edge-tts`)** + `formatForSpeech` fallback | Muting stops audio immediately and sends `include_audio: false` to save bandwidth while keeping on-demand `"Listen Again"` replay working cleanly; unmuted playback expands all agricultural shorthand (`ha`, `/q`, `kg/ha`, `°C`, `DAP`) for natural human speech. |

---

## 5. ML & Voice Pipeline Benchmarks

Verified by [`ml_pipeline/evaluate.py`](ml_pipeline/evaluate.py) on **1,896 temporal holdout samples** (`year > 2015` from `5,646` district samples across `695` Indian districts):

| Model / Gate | Bundle Artifact | Verified Metric | Promotion Gate |
| :--- | :--- | :--- | :--- |
| **Nitrogen Residual (`hybrid-ridge-v2-real-seed42`)** | [`artifacts/model_bundle.json`](artifacts/model_bundle.json) | **1.245 kg N/ha** MAE vs naive **3.084** (**59.6% gain**) | `>= 25.0%` improvement |
| **Agro-Climatic Max Zone Error** | [`artifacts/model_bundle.json`](artifacts/model_bundle.json) | **3.822 kg N/ha** max zone MAE (`0.0002 ms` p95) | `<= 5.0 kg N/ha`, `<= 50 ms` |
| **District Spatial Baseline (`695` districts)** | [`artifacts/district_soil_bundle.json`](artifacts/district_soil_bundle.json) | Low-N MAE **19.59** (baseline 34.85) · Low-P **12.55** (baseline 15.2) | Improves spatial baseline |
| **Yield & ROI Curve Model (`yield-ridge-v1-real`)** | [`artifacts/yield_model_bundle.json`](artifacts/yield_model_bundle.json) | **1,299** district-crop yield & C2/MSP cost curves | Temporal holdout clean |
| **Voice Intent Classifier (ML #1)** | [`artifacts/voice_intent_bundle.json`](artifacts/voice_intent_bundle.json) | Macro F1 **0.9736** (`< 1 ms` p95 inference) | High accuracy, low latency |
| **Indic Phonetic Lexicon Repair (ML #2)** | [`artifacts/voice_lexicon_trie.json`](artifacts/voice_lexicon_trie.json) | **100.00%** Top-1 phonetic entity repair | Exact glossary resolution |
| **Symptom + SHC Triage (ML #3)** | [`artifacts/symptom_triage_bundle.json`](artifacts/symptom_triage_bundle.json) | **100.00%** Top-2 symptom recall + KVK escalation | Zero missed red alerts |

---

## 6. Repository Map

```text
khetsathi-360/
├── app/                     # 26 FastAPI, ML, NLU, voice, vision, auth, and DB backend modules
├── frontend/                # Zero-build PWA (index.html, future.html, vaani-copilot.js, sw.js)
│   ├── locales/             # 10 pre-compiled JSON UI locale packs (en, hi, mr, pa, bn, gu, kn, ta, te, ml)
│   ├── icons-sprite.svg     # Unified 39-symbol Lucide SVG sprite
│   └── icon-*.png           # PWA launcher icons (192px & 512px)
├── ml_pipeline/             # Training, voice dataset generation, and holdout gate evaluators (6 scripts + Colab notebooks)
├── artifacts/               # 7 pre-trained JSON model bundles & version metadata loaded at startup
├── data/                    # 695-district datasets, crop/FAO tables, and runtime SQLite fallback DBs
├── scripts/                 # Plankton CI quality gate, asset/locale builder, bilingual checker & deck generators
├── tests/                   # 18 automated pytest/unittest suites (116 tests) + test fixtures
├── docs/                    # Architecture notes, 6 ADRs, PRD, API catalog, data glossary, runbook
├── plans/                   # Build & market-launch design records
├── .github/workflows/ci.yml # Automated 4-phase GitHub Actions quality pipeline
├── render.yaml              # Render deployment manifest (Python 3.11.9)
└── requirements.txt         # Runtime Python dependencies
```

---

## 7. Backend Module Guide (`app/`)

| Domain | Module | Responsibility |
| :--- | :--- | :--- |
| **API & Hardening** | [`api.py`](app/api.py) | FastAPI app wiring, **45** `/api/v1/*` routes, static PWA mount, and startup hydration |
| | [`contracts.py`](app/contracts.py) | Strict Pydantic v2 request/response contracts and literals |
| | [`db.py`](app/db.py) | Unified PostgreSQL (`DATABASE_URL` / Neon) + local SQLite WAL connection & schema manager |
| | [`env_loader.py`](app/env_loader.py) | Safe `.env` loader prior to service initialization |
| | [`launch_hardening.py`](app/launch_hardening.py) | CORS/security headers (`Permissions-Policy` mic permissions), rate limiter, safe error handling |
| **KhetMitra AI** | [`voice_agent_service.py`](app/voice_agent_service.py) | Multi-turn KhetMitra loop (**Groq `gpt-oss-120b` → Gemini 3.5 → Offline Sovereign NLU**) |
| | [`khetmitra_tools.py`](app/khetmitra_tools.py) | Farmer context hydrator, proactive briefings, and **11 executable platform tools** |
| | [`voice_asr_service.py`](app/voice_asr_service.py) | Multi-provider audio ASR cascade (**Sarvam Saaras v3 → Groq Whisper → Gemini**) |
| | [`voice_nlu_service.py`](app/voice_nlu_service.py) | Pure-NumPy inference for intent classification, phonetic slot extraction, and symptom triage |
| | [`voice_features.py`](app/voice_features.py) | Spoken filler cleaning, Indic digit normalization, self-correction parser, n-gram hashing |
| | [`tts_service.py`](app/tts_service.py) | Agronomic speech normalizer (`prepare_spoken_text`) + **Edge Neural TTS** across 10 languages |
| **Agronomy & ML** | [`baseline_engine.py`](app/baseline_engine.py) | Tier-1 ICAR fertilizer dosing, DAP 18% N credit, 45 kg/50 kg bag conversion, rain guardrails |
| | [`ml_residual.py`](app/ml_residual.py) | Tier-2 bounded Nitrogen residual model clamped within $\pm 15\%$ |
| | [`district_soil_model.py`](app/district_soil_model.py) | Spatial IDW interpolation and fuzzy district matching across 695 districts |
| | [`yield_model.py`](app/yield_model.py) | District-crop yield curves, CACP MSP gross revenue, C2 input costs, and `ROIEstimate` math |
| **Farmer Ecosystem** | [`farmer_auth_service.py`](app/farmer_auth_service.py) | Phone + PIN authentication, bearer sessions, Plot Locker, saved advisories & field actions |
| | [`season_analytics_service.py`](app/season_analytics_service.py) | Growth-stage phenology, water deficit tracker, and prioritized seasonal task checklists |
| | [`crop_machinery_service.py`](app/crop_machinery_service.py) | Alternate microclimate crop suggestions, plot-scaled machinery, and 5-stage timelines |
| | [`seed_store_service.py`](app/seed_store_service.py) | ICAR-certified seed varieties, DBT/subsidy savings, and nearby Block seed stores & KVKs |
| | [`organic_engine.py`](app/organic_engine.py) | Bio-input schedules (*Jeevamrit*, *Vermicompost*, *Beejamrit*) & PKVY transition economics |
| **FPO, Markets & Vision** | [`fpo_records_service.py`](app/fpo_records_service.py) | FPO member farmer plots, aggregation lots, and assimilation events |
| | [`mandi_service.py`](app/mandi_service.py) | Live mandi quotes (`data.gov.in` + fallback spreads) vs CACP MSP benchmarks |
| | [`weather_service.py`](app/weather_service.py) | Open-Meteo NWP forecast, WeatherAPI optional tier, NASA POWER failover, FAO-56 $\text{ET}_0$ |
| | [`satellite_service.py`](app/satellite_service.py) | Sentinel-2 NDVI/NDRE crop vigor & SoilGrids physical topsoil indicators |
| | [`shc_vision_service.py`](app/shc_vision_service.py) | 3-stage document validation + Gemini Vision OCR for Soil Health Cards |
| | [`translation_service.py`](app/translation_service.py) | Colloquial Gemini translation + permanent DB cache preserving units and nutrients |

---

## 8. REST API Reference (`45` Endpoints · `/api/v1/*`)

Interactive OpenAPI schemas live at `/docs` and in [`app/contracts.py`](app/contracts.py).

<details>
<summary><strong>Click to view all 45 routes grouped by domain</strong></summary>

- **Health, Geography & Analytics (`5`)**:
  - `GET|HEAD /api/v1/health` · `GET /api/v1/district/baseline` · `GET /api/v1/location/search` · `GET /api/v1/analytics/coverage` · `GET /api/v1/ecosystem/directory`
- **Agronomy, Weather, Satellite & SHC OCR (`10`)**:
  - `POST /api/v1/advisory` · `GET /api/v1/weather` · `GET /api/v1/satellite/vegetation` · `GET /api/v1/crop/alternative-and-machinery` · `GET /api/v1/seed/certified-and-stores` · `GET /api/v1/organic/advisory` · `POST /api/v1/yield/predict` · `POST /api/v1/roi/estimate` · `POST /api/v1/shc/parse` · `POST /api/v1/shc/ocr-upload`
- **KhetMitra Voice Copilot & Translation (`7`)**:
  - `GET /api/v1/voice/briefing` · `POST /api/v1/voice/transcribe` · `POST /api/v1/voice/chat` · `POST /api/v1/voice/feedback` · `GET /api/v1/tts/synthesize` · `GET /api/v1/languages` · `POST /api/v1/translate`
- **Farmer Auth, Plot Locker & Season Tracking (`15`)**:
  - `POST /api/v1/auth/login-or-register` · `POST /api/v1/auth/login` · `POST /api/v1/auth/register` · `POST /api/v1/auth/logout` · `GET|PUT /api/v1/farmers/me` · `POST /api/v1/farmers/me/plots` · `DELETE /api/v1/farmers/me/plots/{plot_id}` · `PATCH /api/v1/farmers/me/plots/{plot_id}/season` · `GET /api/v1/farmers/me/plots/{plot_id}/season-weather` · `POST /api/v1/farmers/me/plots/{plot_id}/actions` · `GET|POST /api/v1/farmers/me/advisories` · `GET /api/v1/farmers/me/export` · `POST /api/v1/feedback`
- **FPO Cluster Ledger & Mandi Quotes (`8`)**:
  - `GET /api/v1/fpo/mandi-prices` · `POST /api/v1/fpo/mandi-prices/quote` · `GET|POST /api/v1/fpo/records` · `PATCH|DELETE /api/v1/fpo/records/{record_id}` · `GET|POST /api/v1/fpo/events`

</details>

---

## 9. Quickstart & Local Development

### Run Locally (Windows PowerShell)

```powershell
# 1. Create & activate a Python virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install runtime dependencies
pip install -r requirements.txt

# 3. Copy environment template and fill optional API keys (Gemini, Groq, Sarvam, Postgres)
Copy-Item .env.example .env

# 4. Launch FastAPI server with live reload
uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

### Run Locally (Linux / macOS)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.api:app --host 127.0.0.1 --port 8000 --reload
```

Open **`http://127.0.0.1:8000`** for the Farmer PWA, **`http://127.0.0.1:8000/future`** for the Organic Hub, or **`http://127.0.0.1:8000/docs`** for interactive OpenAPI testing.

### Developer Utility Scripts

| Task | Command | Description |
| :--- | :--- | :--- |
| **Plankton Quality Gate** | `python scripts/quality_gate.py` | Runs Ruff format check, Ruff lint, and full `pytest` regression suite |
| **Retrain & Verify ML** | `python ml_pipeline/train.py && python ml_pipeline/evaluate.py` | Rebuilds agronomic & yield bundles in `artifacts/` and verifies temporal holdout gates |
| **Retrain Voice NLU** | `python ml_pipeline/train_voice_intent.py && python ml_pipeline/train_symptom_triage.py` | Retrains Pure-NumPy intent (`ML #1`) and symptom (`ML #3`) bundles |
| **Rebuild Icons & Locales** | `python scripts/build_icons_and_locales.py` | Regenerates `frontend/icons-sprite.svg` (`39` symbols) and `frontend/locales/*.json` (`10` packs) |
| **Verify Bilingual Parity** | `python scripts/verify_bilingual_completeness.py` | Checks I18N completeness across HTML templates |

---

## 10. Testing, Linting & CI Quality Gate

The repository includes **18 test files (`116` automated tests)** in [`tests/`](tests/) covering advisory math, SHC OCR guardrails, spatial IDW interpolation, Farmer Plot Locker & Neon/SQLite parity, FPO ledgers, KhetMitra tool-calling, mute/TTS pronunciation normalization, 10-language caching, and accessibility/XSS contracts.

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs a **4-phase gate** on every push and PR to `main`:

```powershell
python -m ruff format --check app tests ml_pipeline scripts
python -m ruff check app tests ml_pipeline scripts
python scripts/quality_gate.py
python -m pytest -q
```

---

## 11. Environment Variables & Deployment

All keys are documented in [`.env.example`](.env.example). **Never commit `.env` or secrets.**

| Variable | Purpose | Default / Behavior if Unset |
| :--- | :--- | :--- |
| `HOST` / `PORT` | Uvicorn network binding | `0.0.0.0` / `8000` |
| `ENABLE_ML_RESIDUAL` | Enable Tier-2 $\pm 15\%$ ML Nitrogen adjustment | `"true"` |
| `ENABLE_KHETMITRA_LLM` | Enable cloud LLM reasoning loop in KhetMitra | `"true"` (falls back to `khetmitra-nlu` if `"false"` or offline) |
| `SARVAM_API_KEY` | Primary Indian rural speech ASR (`sarvam-saaras-v3`) | Falls back to Groq Whisper / Gemini / Web Speech |
| `GROQ_API_KEY` | Groq Whisper ASR + `openai/gpt-oss-120b` agent brain | Falls back to Gemini / deterministic offline NLU |
| `GEMINI_API_KEY` | SHC Vision OCR, translation, ASR & Gemini 3.5 failover | Deterministic cached / offline fallbacks active |
| `DATABASE_URL` | PostgreSQL URI (Neon / Render / Supabase) | Uses local SQLite WAL DBs under `data/` |
| `ALLOWED_ORIGINS` | Comma-separated production CORS origins | Localhost / Render defaults |
| `KHETSATHI_RATE_LIMIT_ENABLED` | API endpoint rate limiter toggle | `"true"` |

- **Primary Render Deploy**: [`render.yaml`](render.yaml) (`Python 3.11.9`, native build & health check `/api/v1/health`, `autoDeploy: true` from `main`) + [`DEPLOYMENT_GUIDE.md`](DEPLOYMENT_GUIDE.md).
- **Container Option**: [`Dockerfile`](Dockerfile) & [`.dockerignore`](.dockerignore).

---

## 12. Documentation Index

- **Architecture & Decisions**: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · [`docs/adr/README.md`](docs/adr/README.md) (`ADR-0001`–`ADR-0006`)
- **Product & Strategy**: [`docs/PROJECT_FOUNDATION.md`](docs/PROJECT_FOUNDATION.md) · [`docs/PRD.md`](docs/PRD.md) · [`plans/MARKET_LAUNCH_RESTYLE_PLAN.md`](plans/MARKET_LAUNCH_RESTYLE_PLAN.md)
- **APIs, Data & Ops**: [`docs/API-CATALOG.md`](docs/API-CATALOG.md) · [`docs/DATA_SOURCES_AND_GLOSSARY.md`](docs/DATA_SOURCES_AND_GLOSSARY.md) · [`docs/ENV.md`](docs/ENV.md) · [`docs/RUNBOOK.md`](docs/RUNBOOK.md) · [`docs/CONTRIBUTING.md`](docs/CONTRIBUTING.md)
- **Research & Decks**: [`docs/FIELD-RESEARCH-PROTOCOL.md`](docs/FIELD-RESEARCH-PROTOCOL.md) · [`docs/SCHOLAR-EVALUATION.md`](docs/SCHOLAR-EVALUATION.md) · [`presentation/PRESENTATION_IMAGE_CATALOG.md`](presentation/PRESENTATION_IMAGE_CATALOG.md)
