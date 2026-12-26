# Performance review: weather request coalescing

## Architecture and bottlenecks

KhetSathi serves a no-build HTML/JS frontend and FastAPI endpoints from one Python process. Agronomy uses compact local JSON/NumPy artifacts (approximately 1.3 MB), so core model computation is not the dominant latency for weather-enabled workflows. Public map or advisory calls can trigger external forecasts; forecasts, geocoding, ASR/OCR and translations are network-dependent.

Before this change, the forecast cache was keyed by a rounded coordinate pair **and language**. Concurrent cold requests for the same cell were not coalesced. A weather fetch during a plot change, an advisory request and an English/Hindi switch could each call the same upstream provider. A cache hit could also include the exact coordinates of the first requester within that cell; the same two-decimal cache granularity approximates an area, not precise field observations.

## Implemented

- Forecast cache remains bounded to 512 process-local cells at existing two-decimal coordinate granularity. Numeric forecast/guardrail values and bilingual irregularity text are shared across languages; only the existing weather-condition label is selected for the requested language. The reply has the current caller's requested coordinates and an independent response object.
- At most one in-progress forecast lookup per cell is shared by concurrent weather/advisory calls. Different cells remain concurrent and no global lock is held during network I/O. A waiting request has a bounded timeout and returns a clearly marked seasonal fallback rather than starting another upstream request or silently calling a stale forecast live.
- Preserve existing provider priority, live forecast TTL (15 minutes) and seasonal fallback TTL (3 minutes). Do not bypass a provider's 429 cooldown merely because a caller forces cache refresh.
- Geocoding cache includes result count, stores upstream results rather than caller's merged district list, and re-evaluates local district fallback per call. Upstream successes retain 30-minute TTL; provider failures retry after 3 minutes rather than holding a location search fallback for 30 minutes.
- No new hosting, external providers, paid resources, database queries, UI locale changes, or agronomic formula changes.

## Controlled baseline and result

Local cloud checkout, actual FastAPI HTTP routes via TestClient, mocked forecast provider with consistent 80 ms service time and two concurrent upstream slots. Use this as a reproducible load scenario, not a production SLA or proof of real upstream speed.

| Scenario | Before | After |
|---|---:|---:|
| 12 concurrent same-cell weather GETs, alternating English/Hindi | 12 provider requests | 1 provider request |
| Batch wall time | 516.9 ms | 121.2 ms |
| Median request latency in batch | 307.9 ms | 113.7 ms |
| Sequential cold English → Hindi switch | 83.1 ms → 83.3 ms | 82.3 ms → 1.6 ms |
| Local stateless advisory without coordinates (30 requests, median) | 1.73 ms | 1.85 ms |

The largest effect is reduced duplicate provider work (~92% fewer calls in this deliberate same-cell burst), not faster upstream forecasts. Measurements vary by runtime, location, provider, number of callers and network. The existing two-decimal cell is an approximation; no exact farmland-level weather measurement is implied.

Tests cover mixed weather/advisory API requests, correct language and coordinates, independent cells, response-copy isolation, live/fallback expiry, force refresh/cooldown, bounded follower timeout and geocoder correctness.

## Further improvements (not included)

- Frontend advisory input debounce, stale request cancellation/sequence guards, parallel independent district and weather fetches, and lazy loading supplementary organic/machinery panels. Test through the actual browser before changing user interaction behavior.
- Profile production cold starts and provider latency separately; use coarse anonymous timings, not farm coordinates or personal inputs in logs. Do not keep free instances or databases awake with artificial traffic.
- If the API gains multiple workers/instances, the present in-memory caches are per process, not shared across machines. Evaluate external cache only if workload justifies it and within approved cost constraints.
