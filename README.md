<div align="center">
<img src="frontend/icon-192.png" width="88" height="88" alt="KhetSathi 360 logo" />

# KhetSathi 360 · खेतसाथी 360

**A farmer-first decision-support prototype for soil nutrients, water and seasonal planning in India.**

[Farmer application](https://khetsathi.app/) · [FPO console](https://khetsathi.app/fpo) · [Amrit Mati](https://khetsathi.app/future) · [API explorer](https://khetsathi.app/docs) · [Render fallback](https://khetsathi-360.onrender.com/)

[![CI](https://github.com/Vineet-shukl/khetsathi-360/actions/workflows/ci.yml/badge.svg)](https://github.com/Vineet-shukl/khetsathi-360/actions/workflows/ci.yml)
</div>

## What problem does it address?

Smallholder farmers must combine soil-test results, crop and plot size, fertilizer products, uncertain weather and market information. KhetSathi makes those decisions easier to understand in a mobile-friendly interface that can use a Soil Health Card or a clearly identified regional estimate.

Developed by Vineet Shukla in the 1M1B Green Internship / Youth Impact Realization Program, this is a deployed, testable software prototype. It is **not a validated agronomic prescription or a completed field-impact study**.

## Explore the prototype

| Surface | Implemented workflow |
|---|---|
| Farmer PWA, `/` | Choose a plot and one of six supported crops; enter soil values or use a district estimate; calculate area-scaled NPK, commercial fertilizer bags and irrigation guidance. Optional weather, soil-card upload, seed/machinery and seasonal tools. |
| KhetMitra (खेतमित्र) | Text/voice assistant with tool-based workflows; provider-backed ASR, LLM and speech where configured, and local text intent/rule fallback. |
| FPO console, `/fpo` | Production record operations are temporarily locked. The legacy coordinator, ledger, cluster/onboarding, quote and outcome workflows are available only in explicit local synthetic mode. |
| Amrit Mati, `/future` | Organic-input planning and transition/economics scenarios, not a forecast of individual farm outcomes. |
| API, `/docs` | Interactive OpenAPI schema; the runtime contract takes precedence over documentation summaries. |

The checked-in district bundle indexes 695 district records; this is **dataset coverage**, not active users, deployed sensors or verified farm coverage. There are ten UI locale packs (including English and Hindi), but translation and speech quality for real rural users still need evaluation.

## How it works

```mermaid
flowchart TD
    UI[Farmer PWA / FPO console / Organic hub] --> API[FastAPI + Pydantic contracts]
    API --> AGR[Rule-based agronomy + bounded Ridge residual]
    API --> DATA[Weather / soil estimates / market adapters]
    API --> VOICE[KhetMitra text, voice and tool orchestration]
    API --> STORE[(SQLite or configured PostgreSQL)]
    AGR --> BUNDLE[Local JSON model artifacts]
    DATA --> PROVIDERS[Optional network providers]
    VOICE --> PROVIDERS
```

The deterministic engine calculates crop nutrient targets, credits nitrogen already present in DAP before sizing urea, and applies a rain-hold flag. A small Ridge model optionally adjusts nitrogen within ±15% of the baseline. Weather forecasts may come from live providers or fallbacks. Crop-vigor and soil-texture indicators are modeled estimates, **not live Sentinel-2 or SoilGrids observations**. Check a Soil Health Card and local agronomist before applying or changing fertilizer.

Production FPO record operations are staged off pending tenant isolation. Public market references and farmer planning remain available; known synthetic sample accounts are opt-in/read-only. See [production safety](docs/DATABASE-RELIABILITY.md#production-safety-gate-and-synthetic-sample).

## Evidence and limitations

| Evidence | What it actually establishes |
|---|---|
| Committed model metadata | 5,646 records used during training/evaluation; 3,750 up to 2015, 1,896 after 2015. Raw panel inputs are absent from this checkout. |
| Historical residual evaluation | Previously reported MAE 1.245 vs 3.084 kg N/ha, against the **rule-derived residual target**, not independently measured fertilizer demand, savings or yields. Not independently reproducible from the committed files alone. |
| District estimates and voice tests | Software-level model benchmarks and contract tests; generated voice-text holdout is not a speech recognition metric. |
| Software regression tests | Run with the commands below; CI badge links to actual status rather than a stale hard-coded pass count. |
| Field validation | No completed consented farmer interview dataset, field comparison or measured economic/environmental impact is checked in. Follow the [draft field protocol](docs/FIELD-RESEARCH-PROTOCOL.md) before claiming outcomes. |

See [Data and evidence](docs/DATA_SOURCES_AND_GLOSSARY.md) for evaluation interpretation, confidence flags and data lineage.

## Run locally

Python 3.11+; CI uses Python 3.12. No Node build is required.

```bash
python -m venv .venv
source .venv/bin/activate   # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
# Optional: copy .env.example to .env; defaults are production-safe.
# For a private, synthetic SQLite-only local FPO demo, explicitly opt in to local_demo mode.
uvicorn app.api:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Core calculations and local artifacts do not need API keys; maps, live weather, OCR, speech and upstream quotes may require network access and/or credentials. An offline cache does not guarantee every workflow works offline.

```bash
python -m pip install pytest ruff
python scripts/quality_gate.py
python scripts/verify_bilingual_completeness.py
```

Training/evaluation commands in [ml_pipeline](ml_pipeline/) have additional data requirements documented in [Data and evidence](docs/DATA_SOURCES_AND_GLOSSARY.md). Do not run demo tests against a production database.

## Repository guide

| Directory | Purpose |
|---|---|
| [app/](app/) | FastAPI routes, schemas, agronomy, data adapters, authentication and storage |
| [frontend/](frontend/) | No-build HTML/JS/CSS PWA, FPO and organic views; locale JSON and service worker |
| [artifacts/](artifacts/) | Versioned JSON model bundles, loaded locally |
| [ml_pipeline/](ml_pipeline/) | Training, feature generation and model evaluation |
| [data/](data/) | Committed reference and generated datasets; raw panel inputs must be obtained separately |
| [tests/](tests/) · [scripts/](scripts/) | Regression checks and developer scripts |
| [docs/](docs/) | Current architecture, evidence, configuration and field research protocol |

### Documentation

- [Architecture and roadmap](docs/ARCHITECTURE.md)
- [Data sources, benchmarks and limitations](docs/DATA_SOURCES_AND_GLOSSARY.md)
- [API and integration guide](docs/API-CATALOG.md)
- [Environment configuration](docs/ENV.md) · [Deployment](DEPLOYMENT_GUIDE.md) · [Operations](docs/RUNBOOK.md) · [Database reliability and production safety](docs/DATABASE-RELIABILITY.md)
- [Contributing](docs/CONTRIBUTING.md) · [Decision log](docs/adr/README.md)

Earlier product plans and duplicated design documents have been consolidated into this current-state documentation. Historical versions remain in Git history; they are not evidence of current capabilities.
