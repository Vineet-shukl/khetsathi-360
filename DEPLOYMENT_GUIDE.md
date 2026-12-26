# Deployment guide

The public site is https://khetsathi.app/ with https://khetsathi-360.onrender.com as the Render fallback. The checked-in [Render blueprint](render.yaml) describes a Python web service with a process-only health check at `/api/v1/liveness` and automatic deployment on changes to `main`. Hosting account settings may differ; verify in Render.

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

### Optional email verification and PIN recovery (₹0 pilot)

The public pilot retains its existing auth unless the operator explicitly enables email verification. It verifies ownership of an **email inbox**, not the user's mobile number or legal identity. In enabled mode a new farmer must complete email verification before account creation. Existing accounts keep working and can enroll a unique verified recovery email while signed in and providing their current PIN. PIN reset uses only that account's verified email, revokes all sessions, and does not send SMS. Without a previously verified email, a forgotten PIN cannot be recovered. Email replacement is intentionally not self-service in this release; an old/new inbox proof flow requires separate review.

Use the [Resend HTTPS email API](https://resend.com/docs/api-reference/emails/send-email) with the proposed dedicated verified sender subdomain `auth.khetsathi.app` (separate from the public website) and a domain-restricted sending key; Render Free blocks SMTP ports. Confirm the provider plan is free, disable paid overages, and keep the sending allocation dedicated to KhetSathi. At the time of implementation, Resend publishes 100 emails/day and 3,000/month on its free tier. KhetSathi keeps a stricter durable rolling budget of 80 attempted sends/24h and 2,400/31 days, including uncertain failures; per-phone and per-email resend limits apply. Limits can delay new accounts/recovery under abuse or outages, but guest planning and existing sign-in remain usable. There is no uptime or inbox-delivery guarantee.

Configure **private Render environment values**: set the sender address in KHETSATHI_EMAIL_FROM only after its domain is verified, add the dedicated sending key as RESEND_API_KEY, privately generate a fresh 32-byte random secret represented as 64 hexadecimal characters for KHETSATHI_EMAIL_OTP_SECRET, then set KHETSATHI_EMAIL_VERIFICATION_ENABLED=true after staging and test-delivery checks. Never paste credentials in chat, source, or commit history. If the feature is requested but configuration is missing, new registration fails closed; existing login is unaffected. Rotating the OTP secret invalidates outstanding codes. Disable feature explicitly to restore the old unverified-registration mode; this is a security-policy change, not an automatic fallback. No DNS records, provider account, or live delivery are configured by this code.

The eight-digit code is cryptographically random, single-use, valid for ten minutes and protected by keyed HMAC in the private application schema. The challenge stores keyed phone/email digests, not pending plaintext addresses/codes, and its send-attempt metadata is pruned after 31 days. Verified email addresses are stored privately for recovery. The email provider necessarily receives the recipient address and verification code to deliver the message; do not enable open/click tracking for security email. The user-visible warning distinguishes email verification from number ownership. CI/local tests mock delivery and use synthetic identities only.
