# Architecture and technical roadmap

Status: deployed software prototype; no field-impact validation claimed.

## Runtime boundaries

| Layer | Implementation |
|---|---|
| Presentation | `frontend/index.html`, `farmer-modules.js`, `fpo.html`, `fpo-console.js`, `future.html`, `vaani-copilot.js`, shared CSS/locales and service worker. FastAPI serves all three surfaces. |
| HTTP interface | `app/api.py`, Pydantic request/response types in `app/contracts.py`, interactive OpenAPI at `/docs`. Middleware applies rate limiting and security headers. |
| Agronomy | `baseline_engine.py` uses static crop/zone reference values, fertilizer-product arithmetic, crop coefficients and a rain-hold threshold. `ml_residual.py` adjusts nitrogen within a ±15% bound; deterministic fallback on missing/disabled/failed model. |
| Data enrichment | `district_soil_model.py` interpolates district-level baseline estimates, `weather_service.py` selects a forecast or fallback, `satellite_service.py` generates **modeled phenology and regional soil values**, `mandi_service.py` combines provider quotes and benchmarks. |
| Interaction | `voice_asr_service.py` selects available ASR providers; `voice_nlu_service.py`, `voice_agent_service.py` and `khetmitra_tools.py` route requests to platform functions with text fallback. OCR, translation and TTS have separate services. |
| Records | `farmer_auth_service.py`, `fpo_records_service.py`, `pilot_service.py` and `season_analytics_service.py` manage accounts, plots, logs and pilot metrics. `db.py` supports SQLite and configured PostgreSQL. |
| Training | `ml_pipeline/` produces JSON in `artifacts/`; serving does not train on request. Raw panel inputs are not committed. |

## Advisory request

```mermaid
sequenceDiagram
    participant Farmer
    participant API
    participant Weather
    participant Soil
    participant Agronomy
    Farmer->>API: crop, zone, plot area, optional SHC / coordinates
    API->>Weather: forecast when coordinates available
    API->>Soil: supplied values or regional baseline
    API->>Agronomy: baseline N/P/K and bounded residual
    Agronomy-->>API: nutrient targets, product plan, rain hold
    API-->>Farmer: plan, confidence mode, sources, optional context
```

The crop-vigor estimate does not supply observed satellite pixels or independently confirm the calculated dose. A request may use regional default values if plot coordinates or soil readings are absent. `shc_verified` is the name of a response mode, not independent laboratory authentication. Fixed uncertainty percentages are not calibrated confidence probabilities. Farmer-facing advice needs agronomist review before field use.

## Data and operational trust boundaries

- API keys run server-side. A configured provider may receive submitted text, audio, soil-card images or coordinates; disclose those flows and obtain appropriate consent before a live pilot.
- Farmer phone/PIN sessions and protected cluster endpoints exist. Legacy FPO ledger/event read access and tenant isolation need hardening before real records are collected. Do not claim security compliance; audit authorization, data retention and user deletion/export implementation before onboarding real participants.
- SQLite is suitable for local demos. On a cloud runtime, persistence depends on storage configuration. Verify durable database storage, backups and restoration before collecting personal records.
- The service worker provides cache-based resilience, not full offline synchronization guarantees. Do not cache sensitive account data in generic shared caches; assess personalized routes before real use.
- External API failures must remain visible as source/fallback state, not as verified observations.

## Recommended evolution (not yet implemented)

Keep the modular Python monolith and stable endpoints. A migration to microservices, React or a new database is unnecessary for the current prototype.

1. **Before pilot:** enforce role- and tenant-scoped record access, add privacy notices and retention controls, review OCR/voice inputs and FPO exports, and validate durable storage.
2. **Trustworthy inputs:** standardize a machine-readable provenance record (observed, forecast, estimated, benchmark; timestamp, units, source and uncertainty) across adapters; require explicit confirmation of any OCR-imputed value.
3. **Testable boundaries:** retain service modules and contracts; gradually extract route groups from `api.py` behind identical paths with contract snapshots. Add provider/time-out and failure-mode tests before moving code.
4. **Evidence:** document exact dataset licenses and versions; run independent agronomist-reviewed trials and compare prescribed doses, actual inputs, yields and costs. Integrate genuine remote sensing only with data access, cloud masking, freshness and ground validation.
5. **Operational readiness:** reproducible evaluation inputs, realistic low-bandwidth/browser tests, deployment health and rollback checks. Process reachability is available through the side-effect-free `/api/v1/liveness` route; the existing detailed `/api/v1/health` remains an on-demand diagnostic. Separate bounded database readiness and move schema initialization and demo seeding into an explicit migration/setup step; make readiness return a failure status if a dependency is unavailable, and emit only redacted structured error categories. Verify probe timeouts against the hosting platform before rollout.

No broad architecture rewrite is required for the documentation cleanup. Preserve the functioning deployment and use small, reviewed, tested changes. See [operations](RUNBOOK.md) and [field protocol](FIELD-RESEARCH-PROTOCOL.md).

See [Database reliability and migration](DATABASE-RELIABILITY.md) for degraded mode, connection backoff and single-writer migration safeguards.
