# Deployment guide

The live prototype is hosted at https://khetsathi-360.onrender.com. The checked-in [Render blueprint](render.yaml) describes a Python web service with a health check at `/api/v1/health` and automatic deployment on changes to `main`. Hosting account settings may differ; verify in Render.

## Local / pre-release

Use the [README quickstart](README.md#run-locally), [environment guide](docs/ENV.md) and [release checklist](docs/RUNBOOK.md). Use disposable demo data and never point local tests at production.

## Render configuration

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.api:app --host 0.0.0.0 --port $PORT`
- Health: `/api/v1/health`; check JSON model and database flags, not HTTP status alone.
- Configure optional secrets in Render, not GitHub source. Confirm durable storage and backups before any real pilot. Free/ephemeral storage is not a permanent records system.

## Container alternative

```bash
docker build -t khetsathi-360 .
docker run --rm -p 8000:8000 khetsathi-360
```

Verify the farmer, FPO and organic surfaces and their API routes. Roll back using the tested Git revert approach in the [runbook](docs/RUNBOOK.md).
