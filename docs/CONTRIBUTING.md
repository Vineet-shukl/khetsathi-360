# Contributing

Use an isolated branch and disposable local database. Never test using production credentials, a real Soil Health Card without consent, or real farmer records.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt pytest ruff
python scripts/quality_gate.py
python scripts/verify_bilingual_completeness.py
uvicorn app.api:app --host 127.0.0.1 --port 8000
```

- Use stable route paths and Pydantic contracts. Preserve data and fallback behavior.
- Add regression coverage when changing calculations, source labels, role permissions or PWA caching.
- Bump the service worker cache and corresponding changed static asset versions for frontend releases.
- Distinguish current behavior, model-derived estimates, future plans and measured field outcomes. Document inputs, units and limitations.
- Full ML evaluation requires separately obtained raw datasets; see [Data and evidence](DATA_SOURCES_AND_GLOSSARY.md).
- Submit a pull request, review CI, and follow the [operations runbook](RUNBOOK.md). Do not force-push main or use secrets in test fixtures.
