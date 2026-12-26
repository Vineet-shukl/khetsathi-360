"""Synthetic integration smoke for the disposable GitHub Actions PostgreSQL service.

Deliberately requires a CI guard and hardcoded loopback only. Never use a provider DSN,
production data, production credentials, or a long-lived database.
"""

import os
import secrets

import psycopg
from fastapi.testclient import TestClient


def _identity():
    from app.farmer_auth_service import suitable_new_pin

    while True:
        pin = f"{secrets.randbelow(10**6):06d}"
        if suitable_new_pin(pin):
            return {"phone": f"9{secrets.randbelow(10**9):09d}", "pin": pin}


def main():
    if os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("KHETSATHI_CI_POSTGRES_SMOKE") != "1":
        raise SystemExit("This smoke is restricted to the disposable CI service.")
    if os.getenv("DATABASE_URL"):
        raise SystemExit("Refusing to use any inherited database URL.")
    with psycopg.connect(host="127.0.0.1", port=5432, user="postgres", dbname="khetsathi_ci", autocommit=True) as admin:
        assert admin.execute("SELECT current_database()").fetchone()[0] == "khetsathi_ci"
        assert admin.execute("SHOW server_version_num").fetchone()[0].startswith("17")
        assert (
            admin.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'").fetchone()[0]
            == 0
        )
        admin.execute("CREATE ROLE khetsathi_ci_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT")
        admin.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        admin.execute("GRANT USAGE, CREATE ON SCHEMA public TO khetsathi_ci_app")
    os.environ.update(
        DATABASE_URL="postgresql://khetsathi_ci_app@127.0.0.1:5432/khetsathi_ci?sslmode=disable",
        KHETSATHI_DEPLOYMENT_MODE="production",
        KHETSATHI_ENABLE_SAMPLE_DEMO="false",
        KHETSATHI_ENABLE_LEGACY_FPO="true",
        KHETSATHI_RATE_LIMIT_ENABLED="true",
        ENABLE_KHETMITRA_LLM="false",
    )
    for name in (
        "KHETSATHI_FARMER_DB",
        "KHETSATHI_FPO_DB",
        "KHETSATHI_TRANSLATION_DB",
        "KHETSATHI_RESERVED_DEMO_PHONES",
    ):
        os.environ.pop(name, None)

    from app.api import app
    from app.farmer_auth_service import FarmerAuthStore
    from app.fpo_records_service import FPORecordsStore
    from app.translation_service import TranslationCacheStore
    from app.voice_agent_service import VoiceInteractionStore

    old = FarmerAuthStore()
    assert old.db.target.backend == "postgres"
    with old.db.connect() as connection:
        row = connection.fetchone("SELECT current_user AS role, current_database() AS database")
        assert row == {"role": "khetsathi_ci_app", "database": "khetsathi_ci"}
        assert not connection.fetchone("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")["rolsuper"]
        assert connection.fetchone("SELECT COUNT(*) AS count FROM farmer_profiles")["count"] == 0
    client = TestClient(app, client=("192.0.2.1", 50000))
    assert client.get("/api/v1/liveness").json() == {"status": "ok"}
    health = client.get("/api/v1/health").json()
    assert health["db_backend"] == "postgres" and health["db_ok"] is True

    # Simulate an old unmarked synthetic profile in the disposable database.
    a = _identity()
    ra = client.post("/api/v1/auth/register", json={**a, "full_name": "Synthetic old profile"})
    assert ra.status_code == 200
    profile_a = ra.json()["profile"]
    token_a = {"Authorization": f"Bearer {ra.json()['token']}"}
    with old.db.connect() as connection:
        connection.execute("ALTER TABLE farmer_profiles DROP COLUMN demo_account")
    # Re-initialize through the actual production store; ADD COLUMN must be additive.
    new = FarmerAuthStore()
    with new.db.connect() as connection:
        assert connection.fetchone("SELECT COUNT(*) AS count FROM farmer_profiles")["count"] == 1
        assert (
            connection.fetchone("SELECT demo_account FROM farmer_profiles WHERE id = ?", (profile_a["id"],))[
                "demo_account"
            ]
            == 0
        )
    os.environ["KHETSATHI_RESERVED_DEMO_PHONES"] = a["phone"]
    assert client.post("/api/v1/auth/login", json=a).status_code == 401
    assert client.get("/api/v1/farmers/me", headers=token_a).status_code == 401

    b, c = _identity(), _identity()
    for credentials in (b, c):
        register = client.post("/api/v1/auth/register", json=credentials)
        assert register.status_code == 200
    logged = [client.post("/api/v1/auth/login", json=credentials) for credentials in (b, c)]
    assert all(item.status_code == 200 for item in logged)
    account_b, account_c = (item.json() for item in logged)
    tb, tc = ({"Authorization": f"Bearer {account['token']}"} for account in (account_b, account_c))
    plot_b = account_b["profile"]["active_plot_id"]
    payload = {"plot_id": plot_b, "crop": "wheat", "summary": "Synthetic advisory"}
    assert client.post("/api/v1/farmers/me/advisories", json=payload, headers=tb).status_code == 200
    assert client.post("/api/v1/farmers/me/advisories", json=payload, headers=tc).status_code == 404
    assert client.get("/api/v1/farmers/me/advisories", headers=tc).json() == []
    assert client.get("/api/v1/farmers/me/export", headers=tb).status_code == 200

    fpo = FPORecordsStore()
    assert fpo.db.target.backend == "postgres"
    with fpo.db.connect() as connection:
        assert connection.fetchone("SELECT COUNT(*) AS count FROM farmer_records")["count"] == 0
    assert client.get("/api/v1/fpo/records", headers=tb).status_code == 503
    assert client.get("/api/v1/fpo/mandi-prices?crop=wheat").status_code == 200

    voice = VoiceInteractionStore()
    assert voice.db.target.backend == "postgres"
    owner_b, owner_c = account_b["profile"]["id"], account_c["profile"]["id"]
    turn = voice.save_interaction(
        owner_b,
        "ci-session",
        "Synthetic text",
        "Synthetic text",
        "test",
        "get_fertilizer_plan",
        1.0,
        {},
        "Synthetic reply",
        "en",
        False,
    )
    assert voice.get_session_history("ci-session", owner_b)
    assert voice.get_session_history("ci-session", owner_c) == []
    assert voice.get_session_history("ci-session") == []
    assert client.post("/api/v1/voice/feedback", headers=tc, json={"interaction_id": turn}).status_code == 404
    assert client.post("/api/v1/voice/feedback", headers=tb, json={"interaction_id": turn}).status_code == 200

    translation = TranslationCacheStore()
    assert translation.db.target.backend == "postgres"
    translation.put_many({"ui": "Synthetic public label"}, {"ui": "Synthetic translated label"}, "hi")
    assert translation.get_many({"ui": "Synthetic public label"}, "hi") == {"ui": "Synthetic translated label"}
    assert client.post("/api/v1/auth/logout", headers=tb).status_code == 200
    assert client.get("/api/v1/farmers/me", headers=tb).status_code == 401
    # Exercise the actual PostgreSQL email challenge/consume/reset transaction
    # through the API, with no actual provider traffic or reusable credentials.
    import time
    from unittest.mock import patch

    from app.email_recovery_service import EmailRecoveryService, EmailSettings

    deliveries = []
    settings = EmailSettings(secrets.token_urlsafe(32), "verify@example.test", secrets.token_bytes(32))
    current_time = [time.time()]
    service = EmailRecoveryService(
        new, settings, mailer=lambda delivery: deliveries.append(delivery) is None, clock=lambda: current_time[0]
    )
    os.environ["KHETSATHI_EMAIL_VERIFICATION_ENABLED"] = "true"
    email_identity = {**_identity(), "email": "synthetic-" + secrets.token_hex(6) + "@example.test"}
    with (
        patch("app.api._get_email_recovery_service", return_value=service),
        patch("app.api.configured_email_settings", return_value=settings),
    ):
        assert client.post("/api/v1/auth/register", json=email_identity).status_code == 428
        first = client.post("/api/v1/auth/email/challenge", json={**email_identity, "purpose": "register"})
        assert first.status_code == 200 and len(deliveries) == 1
        proof = {**email_identity, "challenge_id": first.json()["challenge_id"], "code": deliveries[-1].code}
        result = client.post("/api/v1/auth/email/register", json=proof)
        assert result.status_code == 200
        hdr = {"Authorization": "Bearer " + result.json()["token"]}
        assert client.get("/api/v1/auth/email/account", headers=hdr).json() == {"verified": True}
        assert client.post("/api/v1/auth/email/register", json=proof).status_code == 400
        current_time[0] += 61
        request = client.post("/api/v1/auth/email/challenge", json={**email_identity, "purpose": "reset"})
        assert request.status_code == 200 and len(deliveries) == 2
        new_pin = _identity()["pin"]
        reset = client.post(
            "/api/v1/auth/email/reset",
            json={
                **email_identity,
                "challenge_id": request.json()["challenge_id"],
                "code": deliveries[-1].code,
                "new_pin": new_pin,
            },
        )
        assert reset.status_code == 200
        assert client.get("/api/v1/farmers/me", headers=hdr).status_code == 401
        assert client.post("/api/v1/auth/login", json={**email_identity, "pin": new_pin}).status_code == 200
    os.environ.pop("KHETSATHI_EMAIL_VERIFICATION_ENABLED", None)
    print("PostgreSQL verified email and PIN recovery transaction passed (mock provider).")
    print("PostgreSQL 17 restricted role, additive schema, four stores, owner isolation, and auth smoke passed.")


if __name__ == "__main__":
    main()
