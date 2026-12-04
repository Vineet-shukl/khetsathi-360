# KhetSathi 360 — Deployment Guide

KhetSathi 360 uses a **single native-Python web service** on **Render** defined in [`render.yaml`](render.yaml) (`env: python`, `uvicorn app.api:app --host 0.0.0.0 --port $PORT`, `autoDeploy: true`). Legacy Heroku configs and secondary hosting remotes have been removed to keep deployments minimal, fast, and low-overhead.

---

## Live Surfaces

| Surface | Path | Purpose |
|:--------|:-----|:--------|
| **Farmer PWA** | `/` or `/ui` | 3-step farmer advisory, 10 languages, map pointer, voice TTS, Farmer Login & Plot Locker |
| **Amrit Mati Organic Hub** | `/future` or `/organic` | Bio-input schedule, PKVY economics & soil simulator |
| **FPO & Enterprise Portal** | `/portal` or `/login` | Cluster farmer SQLite ledger, live mandi quotes & analytics |
| **React Analytics Client** | `/react` | Secondary React 19 + TypeScript client |
| **API Docs & Health** | `/docs`, `/api/v1/health` | OpenAPI sandbox & liveness/model probe |

---

## Deploy Updates to GitHub & Render

Because [`render.yaml`](render.yaml) sets `autoDeploy: true` on the `main` branch, pushing to GitHub triggers an automatic Render deploy:

```powershell
git add -A
git commit -m "feat: 10-language farmer PWA, Lucide UI, and architecture optimizations"
git push origin main
```

Render will install `requirements.txt`, run `uvicorn app.api:app --host 0.0.0.0 --port $PORT`, and probe `/api/v1/health`.

> **Environment Variables**: Configure `GEMINI_API_KEY` (optional, enables live SHC Vision OCR & regional translation beyond cached packs) and `ENABLE_ML_RESIDUAL=true` in the Render dashboard. Optional SQLite DB overrides are documented in [`.env.example`](.env.example).

---

## Optional Local Tunnel (Quick Share Without Deploying)

```powershell
python -m uvicorn app.api:app --host 127.0.0.1 --port 8000
ssh -R 80:localhost:8000 a.pinggy.io
```
