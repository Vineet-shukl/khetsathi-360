# Operations runbook

## Release checklist

1. Work on a branch and run `python scripts/quality_gate.py` against disposable databases; inspect actual CI results.
2. Exercise `/`, `/fpo`, `/future`, `/docs`, `/api/v1/liveness`, the detailed `/api/v1/health` diagnostic and a synthetic advisory locally.
3. Review provider fallback labels, data access permissions, and service worker/static asset versioning if relevant.
4. Review and merge only when ready to release: the checked-in Render blueprint specifies auto-deploy on main. Verify the deployed revision in Render, not just GitHub.

## Read-only smoke checks

```bash
curl -fsS https://khetsathi-360.onrender.com/api/v1/liveness
curl -fsS https://khetsathi-360.onrender.com/openapi.json
# Optional manual diagnostic only; this can open a database connection.
curl -fsS https://khetsathi-360.onrender.com/api/v1/health
```

Health JSON uses `status` (`ok` or `degraded`), `db_ok`, `db_backend`, model-loaded flags and configured provider lists. HTTP 200 alone is insufficient: a JSON response can report degradation while a platform HTTP probe sees success. It does not establish provider connectivity or model quality. Database health currently uses the lazily initialized farmer store and a SELECT 1 check; initialization can involve schema setup. Avoid repeated manual probing or exposing connection details. The new `/api/v1/liveness` GET/HEAD route checks process reachability only; HTTP 200 with `{"status":"ok"}` does not mean the database is ready. Browser connectivity and new Docker builds use this route, and probe responses are not cached. The checked-in blueprint now points to liveness. Follow [database reliability guidance](DATABASE-RELIABILITY.md) for degraded mode, quota-aware cooldown and provider changes. Future detailed readiness should be fast, bounded, side-effect-free and return a failing status on database failure; separate schema setup and demo seeding. Inspect only redacted error categories and verify hosting timeout constraints before changing the health contract. Do not inspect real FPO/farmer records as a smoke check.

## Recovery and data safety

- A free-tier service may sleep; allow startup, inspect logs and verify health before retrying.
- For a regression, revert the exact bad commit through a tested PR and redeploy. Do not rewrite main history or drop production data.
- For stale frontend content, check the service worker cache identifier and changed asset query versions. Reload/re-register assets when appropriate; avoid unnecessarily clearing local unsynced data.
- Confirm durable database configuration, access controls, encrypted backups, restore testing and consent processes before real participant onboarding. SQLite on ephemeral hosting is not reliable permanent storage.
