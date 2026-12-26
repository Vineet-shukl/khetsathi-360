# Deployment guide

The live prototype is hosted at https://khetsathi-360.onrender.com. The checked-in [Render blueprint](render.yaml) describes a Python web service with a process-only health check at `/api/v1/liveness` and automatic deployment on changes to `main`. Hosting account settings may differ; verify in Render.

## Local / pre-release

Use the [README quickstart](README.md#run-locally), [environment guide](docs/ENV.md) and [release checklist](docs/RUNBOOK.md). Use disposable demo data and never point local tests at production.

## Render configuration

- Build: `pip install -r requirements.txt`
- Start: `uvicorn app.api:app --host 0.0.0.0 --port $PORT`
- Health: the blueprint uses `/api/v1/liveness` for process reachability. Detailed `/api/v1/health` is for manual diagnosis, not frequent polling. A green process probe does not establish DB availability.
- Configure optional secrets in Render, not GitHub source. Confirm durable storage and backups before any real pilot. Free/ephemeral storage is not a permanent records system. Production safety defaults disable synthetic seeds and legacy FPO operations; enable only one known synthetic read-only sample with explicit `KHETSATHI_ENABLE_SAMPLE_DEMO=true` and privately supplied `KHETSATHI_SAMPLE_DEMO_PHONE` / `KHETSATHI_SAMPLE_DEMO_PIN` (never commit or auto-fill credentials). Before deploying against a database seeded by older versions, privately set `KHETSATHI_RESERVED_DEMO_PHONES` to all historical synthetic phones; do not expose their credentials or reuse old records as a new sample. Never use legacy FPO mode on a public host.

## Supabase PostgreSQL TLS (optional)

The repository includes the [public Supabase Root 2021 CA](certs/supabase-ca.crt) from [Supabase's official certificate guidance](https://supabase.com/docs/guides/integrations/build-a-supabase-oauth-integration/database-token-access-for-trusted-partners). For Supabase connections, set the database connection string privately in the hosting environment with query parameters `sslmode=verify-full&sslrootcert=certs/supabase-ca.crt` (append using the appropriate URL query separator). The relative certificate path assumes the repository root as working directory; the container copies the file to `/app/certs`. Use the provider's official connection hostname, not an IP address, for hostname verification. No DSN, password, or private key belongs in the repository. Do not downgrade TLS verification to work around a certificate error.

Certificate SHA-256 fingerprint: `80:70:25:AD:50:D4:ED:21:9D:2C:9C:7D:29:9C:00:4F:82:4E:B0:0C:F7:F6:5A:FE:F6:07:D0:7B:72:E6:CA:FA`. Expiration: 26 April 2031 UTC. Before expiry or a provider-announced CA rotation, obtain the replacement from the [official public certificate download](https://supabase-downloads.s3-ap-southeast-1.amazonaws.com/prod/ssl/prod-ca-2021.crt), verify its authenticity, subject, fingerprint and dates using trusted provider guidance, and test TLS in staging before deploy. Inspect the checked-in certificate with `openssl x509 -in certs/supabase-ca.crt -noout -subject -issuer -dates -fingerprint -sha256`.

## Staged probe migration (for older revisions or new environments)

1. **Ship the route first:** deploy this version without changing the current Render health check path. Wait for the new revision to become available.
2. **Verify the new process probe:** request `GET https://khetsathi-360.onrender.com/api/v1/liveness`. Expect HTTP 200, the body `{"status":"ok"}`, and `Cache-Control: no-store`. HEAD should return 200. Also verify public pages and a stateless API route.
3. **Switch the host setting only after verification:** in Render, update the web service Health Check Path to `/api/v1/liveness`. Confirm successful platform probes and monitor logs. Then update the checked-in blueprint in a separate follow-up change so configuration cannot drift. If the path is inaccessible or the release must be rolled back to an older version without it, restore the previous health path first.
4. **Verify database recovery separately:** liveness deliberately never touches PostgreSQL, so it can remain green while account/record workflows are degraded. Review redacted database health and provider status on demand; do not repeatedly poll detailed health or use a disposable database as a silent production fallback.

This rollout does not change or restore the database by itself. It stops routine health checks from repeatedly opening DB connections once the host switches. A database outage or exhausted quota still needs recovery through the database provider.

## Container alternative

```bash
docker build -t khetsathi-360 .
docker run --rm -p 8000:8000 khetsathi-360
```

Verify the farmer, FPO and organic surfaces and their API routes. Roll back using the tested Git revert approach in the [runbook](docs/RUNBOOK.md).

For a managed PostgreSQL move, follow the [single-writer migration and reliability checklist](docs/DATABASE-RELIABILITY.md).
