# Architecture decision records

These earlier decision records are historical design context, not proof of implemented capability, performance or field impact. Current behavior is documented in [Architecture](../ARCHITECTURE.md) and [Data and evidence](../DATA_SOURCES_AND_GLOSSARY.md).

| Decision | Current interpretation |
|---|---|
| [0001 — hybrid baseline + residual](0001-hybrid-deterministic-icar-residual-ml.md) | Implemented Ridge residual with bounded adjustment; no independent field efficacy implied. |
| [0002 — district interpolation](0002-spatial-idw-geostatistical-district-imputation.md) | District-level estimates, not field observations. |
| [0003 — multimodal SHC OCR](0003-multimodal-gemini-shc-guardrails.md) | Provider extraction and fallback; confirm every value before applying advice. |
| [0004 — PWA caching](0004-pwa-network-first-offline-resilience.md) | Network-first/caching design; no guarantee all workflows are offline. |
| [0005 — frontend separation](0005-dual-frontend-strategy.md) | Superseded by current no-build farmer, FPO and organic surfaces; no React client is present. |
| [0006 — farmer-first vision](0006-farmer-first-endgame-vision-architecture.md) | Historical product aspirations; current roadmap and limitations take precedence. |

For a new decision, use [template.md](template.md), document actual trade-offs and update this index.
