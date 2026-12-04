# KhetSathi 360 — Market-Launch Restyle, Simplification & Farmer-First Personalization Plan

**Status:** Executing (Autonomous Market-Launch Build)  
**North Star:** Preserve 100% of KhetSathi 360's 8-pillar agronomic science while removing vertical UI bloat, classifying every capability by ecosystem persona, and introducing a Login-First personalized farmer experience with hub-and-spoke diversion from the main view.

---

## 1. Ecosystem Persona Classification & Function Routing

Every backend capability in `app/api.py` is classified into **4 clear user personas** in the agricultural ecosystem, each reachable cleanly from the main hub without cluttering the primary farmer outcome screen:

| Persona | Role ID | Target User | Core Outcome Needed | Primary Functions & Endpoints |
| --- | --- | --- | --- | --- |
| **Farmer (किसान)** | `farmer` | Smallholder & progressive farmers (Class-5 friendly, voice-first) | Clear 30-second answer: *what crop/seed, how many fertilizer bags or bio-inputs, when to irrigate, rain safety* | Login/Profile (`/api/v1/auth/*`, `/api/v1/farmers/me`), My Plots (`/api/v1/farmers/me/plots`), Pinpoint Location (`/api/v1/location/search`, `/api/v1/district/baseline`), Weather (`/api/v1/weather`), Hybrid Advisory (`/api/v1/advisory`), SHC OCR & Parse (`/api/v1/shc/*`), Seeds & Govt Stores (`/api/v1/seed/certified-and-stores`), Machinery & Lifecycle (`/api/v1/crop/alternative-and-machinery`), Organic Mode (`/api/v1/organic/advisory`), Satellite NDVI (`/api/v1/satellite/vegetation`), Neural TTS (`/api/v1/tts/synthesize`) |
| **FPO Coordinator / Krishi Sakhi** | `fpo` | FPO managers, village procurement leads, Krishi Sakhis | Manage village cluster lots, verify member SHCs, track & update live APMC spot quotes, log field events | Live Mandi Prices (`/api/v1/fpo/mandi-prices`, `/quote`), Farmer Cluster Ledger (`/api/v1/fpo/records`), Mid-Season Assimilation Log (`/api/v1/fpo/events`) |
| **Agronomist / Extension Officer** | `agronomist` | KVK scientists, block agri officers, researchers | Inspect ICAR STCR equations, tune N/P/K/pH/OC/Zn scenarios, audit ±15% Ridge ML residuals & bootstrap CIs | Scientific Console (`#scientific-console-card`), Advisory Engine (`/api/v1/advisory`), SHC Parser (`/api/v1/shc/parse`), Satellite Remote Sensing (`/api/v1/satellite/vegetation`) |
| **Partner / Investor / Admin** | `investor` | Agri-banks, state missions, impact investors, seed partners | District/state coverage across 695 districts, MAE/model benchmarks, yield & CACP MSP/C2 ROI projections | Investor Metrics (`/api/v1/investor/metrics`), Coverage Analytics (`/api/v1/analytics/coverage`), Yield Prediction (`/api/v1/yield/predict`), ROI Estimator (`/api/v1/roi/estimate`), Portals (`/portal`, `/react`) |

---

## 2. Main View Hub-and-Spoke Diversion Architecture

1. **Login-First Personalization Gate (`किसान लॉगिन`)**:
   - Mobile number + 4-digit PIN (salted PBKDF2-HMAC-SHA256 in SQLite) with instant **New Farmer Auto-Onboarding**, **1-Tap Demo Farmer Login** (`9876543210` / `1234` — Rameshwar Prasad, Ghazipur), or **Continue as Guest** so no workflow is blocked.
   - Logged-in farmers receive personalized **My Plots (`मेरे खेत`)**, saved Soil Health Card defaults, saved advisory history, and a persistent top profile pill.
2. **Simplified Main View (`किसान होम`)**:
   - Shows **only** 3 clean, high-contrast steps to the farmer's primary outcome:
     1. **My Plot & Crop** (Saved plot quick-pick or Village search / GPS / Map + Crop grid + Area).
     2. **Weather & Safety Check** (Live temp, rain hold-urea guardrail, Smart Alt-Crop pill).
     3. **Clear Action Plan** (3 Bag Cards OR 3 Bio-Input Cards + Irrigation Timeline + Audio Readout / WhatsApp / Print).
   - Below the outcome: **Ecosystem Tools Hub (`सभी सेवाएं`)** with tactile cards that **divert** cleanly into focused single-purpose sub-views (with a persistent `← मुख्य होम पर वापस जाएं / Back to Home` header) instead of vertical page bloat:
     - `soil-lab` -> SHC Camera OCR + 12-Param Analyzer + District Baseline
     - `seeds-stores` -> ICAR Certified Seed Varieties + Govt Subsidized Beej Bhandar Locator
     - `machinery-plan` -> Plot-Scaled Tools + 5-Stage Crop Lifecycle + Smart Alt-Crop
     - `organic-hub` -> Amrit Maati Economics, PKVY ₹50k/ha, Bio-Recipes & Direct Buyers (+ `/future`)
     - `satellite-radar` -> Sentinel-2 NDVI/NDRE + SoilGrids 250m + 4-Axis Microclimate

---

## 3. Phased Implementation Roadmap

### Phase 1 — Backend Farmer Auth, Personalization & Ecosystem Directory
- **Scope**: Add `farmer_profiles`, `farmer_plots`, `farmer_sessions`, `saved_advisories` SQLite tables in `app/farmer_auth_service.py`; add Pydantic schemas in `app/contracts.py`; expose `/api/v1/auth/login-or-register`, `/api/v1/auth/logout`, `/api/v1/farmers/me`, `/api/v1/farmers/me/plots`, `/api/v1/farmers/me/advisories`, and `/api/v1/ecosystem/directory` in `app/api.py`.
- **Security**: Salted PBKDF2-HMAC-SHA256 PIN verification, opaque `secrets.token_urlsafe` bearer tokens, parameterized SQLite queries, strict Pydantic bounds, zero PII leakage in public responses.
- **TDD**: Write `tests/test_farmer_auth_and_ecosystem.py` first (RED -> GREEN).

### Phase 2 — Restyle & Simplify Main Web App (`frontend/index.html`)
- **Scope**: Redesign `frontend/index.html` into a calm, modern, sun-legible **Hub-and-Spoke UI** with Login-First personalization, Ecosystem Role Switcher (`Farmer` | `FPO` | `Agronomist` | `Analytics`), simplified 3-step Main View, and focused diverted tool workspaces.
- **Compatibility**: Preserve all existing DOM IDs, `I18N` keys, `escapeHtml`, `CROP_DB`, skeleton loaders, `min-h-[44px]` WCAG 2.2 touch targets, and `aria-live` semantics required by the automated test suite.

### Phase 3 — Secondary Portals Restyle & PWA Cache Refresh
- **Scope**: Restyle `frontend/future.html` (Amrit Maati Organic) and `frontend/portal.html` (National Analytics & Investor Portal) to share unified design tokens and clean back-to-home routing; bump `CACHE_NAME` in `frontend/sw.js`.

### Phase 4 — Full Verification, Security Audit & Launch Readiness
- **Scope**: Run full `pytest` regression + new tests, verify HTML tag balance, XSS sanitization, WCAG touch targets, bilingual parity, and API health/endpoint integrity.
