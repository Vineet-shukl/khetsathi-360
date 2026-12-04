# Architecture Decision Records (ADRs)

This directory captures the foundational architectural, agronomic, and product engineering decisions shaping **KhetSathi 360**. Following the lightweight Michael Nygard ADR format, each record documents the operational context, alternatives evaluated, trade-offs, and downstream consequences alongside the codebase.

---

## Index

| ADR | Title | Category | Status | Date | Primary Driver |
|:---:|:------|:---------|:------:|:----:|:---------------|
| [0001](0001-hybrid-deterministic-icar-residual-ml.md) | Hybrid Deterministic ICAR Baseline with Bounded Residual ML | ML & Agronomy | Accepted | 2026-11-15 | Agronomic safety & zero-hallucination (`±15%` bound) |
| [0002](0002-spatial-idw-geostatistical-district-imputation.md) | Spatial IDW Geostatistical District Imputation | Geostatistics | Accepted | 2026-11-16 | 695-district GPS & baseline soil coverage |
| [0003](0003-multimodal-gemini-shc-guardrails.md) | Multimodal Vision OCR with Pre-Validation Document Guardrails | AI & Security | Accepted | 2026-11-20 | 3-stage rejection of non-SHC uploads (resumes, bills) |
| [0004](0004-pwa-network-first-offline-resilience.md) | Progressive Web App with Network-First Navigation Caching | Frontend & PWA | Accepted | 2026-11-20 | Rural field offline resilience without stale traps |
| [0005](0005-dual-frontend-strategy.md) | Dual Frontend Architecture for Farmer vs Enterprise Modalities | Architecture | Accepted | 2026-11-20 | Zero-bloat farmer PWA (`/`) + React 19 analytics (`/react`) |
| [0006](0006-farmer-first-endgame-vision-architecture.md) | Farmer-First Endgame Vision Architecture (8 Inviolable Pillars) | Product & UX | Accepted | 2026-11-24 | Class-5 accessible UX, map pointing, subsidized seeds, crop pop-up & organic mode |

---

## Decision-to-Implementation Map

| ADR | Primary Code & Documentation Artifacts |
|:---:|:---------------------------------------|
| **ADR-0001** | [`app/baseline_engine.py`](../../app/baseline_engine.py), [`app/ml_residual.py`](../../app/ml_residual.py), [`ml_pipeline/evaluate.py`](../../ml_pipeline/evaluate.py) |
| **ADR-0002** | [`app/district_soil_model.py`](../../app/district_soil_model.py), [`artifacts/district_soil_bundle.json`](../../artifacts/district_soil_bundle.json) |
| **ADR-0003** | [`app/shc_vision_service.py`](../../app/shc_vision_service.py), [`tests/test_shc_vision.py`](../../tests/test_shc_vision.py) |
| **ADR-0004** | [`frontend/sw.js`](../../frontend/sw.js), [`frontend/manifest.json`](../../frontend/manifest.json) |
| **ADR-0005** | [`frontend/index.html`](../../frontend/index.html), [`frontend/future.html`](../../frontend/future.html), [`frontend/portal.html`](../../frontend/portal.html), [`client/`](../../client/) |
| **ADR-0006** | [`docs/PROJECT_FOUNDATION.md`](../PROJECT_FOUNDATION.md), [`app/crop_machinery_service.py`](../../app/crop_machinery_service.py), [`app/seed_store_service.py`](../../app/seed_store_service.py), [`app/organic_engine.py`](../../app/organic_engine.py) |

---

## ADR Lifecycle

```
proposed ──▶ accepted ──▶ [deprecated | superseded by ADR-NNNN]
```

- **proposed**: Decision is drafted and under review.
- **accepted**: Decision is binding and actively enforced across code and reviews.
- **deprecated**: Decision is no longer applicable (e.g., capability retired).
- **superseded**: Replaced by a newer ADR (must cross-link the replacement record).

---

## Guidelines for New ADRs

1. Copy [`template.md`](template.md) to `NNNN-[short-title].md` using the next sequential number (`0007`, `0008`, ...).
2. Keep the record concise (Context, Decision, Alternatives Considered, and Positive/Negative/Risk Consequences) and verify alignment with [`docs/PROJECT_FOUNDATION.md`](../PROJECT_FOUNDATION.md).
3. Update the **Index** and **Decision-to-Implementation Map** tables in this README once accepted.
