# API and integration guide

The running OpenAPI schema is authoritative: [production explorer](https://khetsathi-360.onrender.com/docs) or local `/docs`. The machine-readable specification is `/openapi.json`. All application endpoints use `/api/v1`; the UI is served at `/`, `/fpo` and `/future`.

| Domain | Representative endpoints |
|---|---|
| Health and geography | GET/HEAD `/liveness` (process only), `/health` (on-demand DB/model diagnostic); GET `/district/baseline`, `/location/search`, `/analytics/coverage` |
| Core advisory | POST `/advisory`; GET `/weather`, `/satellite/vegetation`, `/crop/alternative-and-machinery`, `/seed/certified-and-stores`, `/organic/advisory` |
| Soil and economics | POST `/shc/parse`, `/shc/ocr-upload`, `/yield/predict`, `/roi/estimate` |
| Interaction | POST `/voice/transcribe`, `/voice/chat`, `/voice/feedback`, `/translate`; GET `/voice/briefing`, `/tts/synthesize`, `/languages` |
| Accounts | POST `/auth/login-or-register`, `/auth/login`, `/auth/register`, `/auth/logout`; farmer profile/plot/season/advisory/export routes under `/farmers/me` |
| FPO | Public GET `/fpo/mandi-prices` provides indicative benchmarks. Legacy records, events, coordinator and enrollment routes are unavailable in production until tenant access is secured; local synthetic demo only. |

Example using fictional inputs and no personal data:

```bash
curl -s http://127.0.0.1:8000/api/v1/liveness
# Manual detailed diagnostic; may touch database.
curl -s http://127.0.0.1:8000/api/v1/health
curl -s -X POST http://127.0.0.1:8000/api/v1/advisory \
  -H 'Content-Type: application/json' \
  -d '{"zone":"zone4","crop":"wheat","area_ha":1,"sowing_delay_days":5,"irrigation":"tubewell","et0_mm_day":3,"rain_prob_48h_pct":10}'
```

Inspect `serving_mode`, `confidence_mode`, rain-hold flag, product quantities and source context; do not infer measurement or agronomic certification from HTTP 200.

## Upstream services

Integration availability depends on configuration and network. No provider credentials are required to calculate a core advisory.

| Adapter | Service(s) | Fallback / caveat |
|---|---|---|
| `weather_service.py` | WeatherAPI (optional), Open-Meteo, MET Norway, NASA POWER | Seasonal climatology; use source fields. |
| `mandi_service.py` | [data.gov.in](https://data.gov.in/) Agmarknet; optional coordinator quotes | Static benchmarks if no current quote; not a market execution price. |
| `shc_vision_service.py`, `translation_service.py` | Gemini | Regional soil estimates and local/cached text; disclose data transfer, verify inputs. |
| `voice_asr_service.py`, `voice_agent_service.py` | Sarvam, Groq, Gemini | Text intent/rules when applicable; browsers may also provide speech recognition. |
| `tts_service.py` | Edge TTS | Network-backed speech; UI text remains available. |
| Frontend map | Leaflet, OSM and Esri basemap imagery | Basemap availability depends on network and provider terms. |

The modeled `/satellite/vegetation` endpoint keeps its historical route and field names for compatibility; it does not retrieve real remote-sensing data. See [data and evidence](DATA_SOURCES_AND_GLOSSARY.md).
