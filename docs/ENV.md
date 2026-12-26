# Environment configuration

Start with [`.env.example`](../.env.example). All provider keys are optional for the core advisory; never commit secrets or production records. Deploy-specific values belong in the hosting environment.

| Variable | Purpose / default |
|---|---|
| `HOST`, `PORT` | Bind values for server commands; Render supplies PORT. |
| `ENABLE_ML_RESIDUAL` | true; optional Ridge residual adjusted within bound. |
| `DATABASE_URL` | PostgreSQL URI; otherwise local SQLite. |
| `KHETSATHI_FARMER_DB`, `KHETSATHI_FPO_DB`, `KHETSATHI_TRANSLATION_DB` | Optional SQLite path overrides; useful for isolated local tests. |
| `GEMINI_API_KEY`, `GEMINI_VISION_MODEL`, `GEMINI_TRANSLATION_MODEL`, `GEMINI_AGENT_MODEL` | Optional Gemini provider/model selection. |
| `WEATHERAPI_KEY`, `DATA_GOV_IN_API_KEY` | Optional weather and mandi provider access. |
| `SARVAM_API_KEY`, `GROQ_API_KEY`, `ENABLE_KHETMITRA_LLM` | Optional voice/agent provider access; LLM enabled by default when key configured. |
| `KHETSATHI_FPO_ONBOARD_SECRET` | Invite secret to register a coordinator; configure privately. |
| `KHETSATHI_FPO_WRITE_AUTH_REQUIRED` | true; leave enabled outside isolated tests. |
| `ALLOWED_ORIGINS` | CORS allowlist; source default wildcard, set explicit trusted production origins. |
| `KHETSATHI_RATE_LIMIT_ENABLED` | true; leave enabled outside isolated tests. |
| `PYTHON_VERSION` | Runtime setting in Render blueprint. |

Local storage paths take precedence over configured database URL where implemented. Check runtime configuration, never publish logs containing credentials, and treat unverified cloud storage as disposable.
