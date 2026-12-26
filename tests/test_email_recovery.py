"""Synthetic-only tests; provider adapter is mocked and never sends email."""

import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin

from app.api import app
from app.email_recovery_service import (
    EmailRecoveryError,
    EmailRecoveryService,
    EmailSettings,
    PublicChallengeRequest,
    ResendMailer,
    VerifiedRegistrationRequest,
)
from app.farmer_auth_service import FarmerAuthStore
from app.launch_hardening import GLOBAL_RATE_LIMITER


def identity(label):
    return {
        "phone": synthetic_phone(label),
        "pin": synthetic_pin(label),
        "email": label + "@example.test",
        "preferred_language": "hi",
    }


def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("KHETSATHI_ENABLE_SAMPLE_DEMO", "false")
    monkeypatch.setenv("KHETSATHI_FARMER_DB", str(tmp_path / "farmer.sqlite3"))
    monkeypatch.setenv("KHETSATHI_EMAIL_VERIFICATION_ENABLED", "true")
    GLOBAL_RATE_LIMITER.reset()
    deliveries = []
    settings = EmailSettings(secrets.token_urlsafe(24), "verify@example.test", secrets.token_bytes(32))
    clock = [2_000_000_000]
    svc = EmailRecoveryService(
        FarmerAuthStore(tmp_path / "farmer.sqlite3"),
        settings,
        mailer=lambda d: deliveries.append(d) is None,
        clock=lambda: clock[0],
    )
    monkeypatch.setattr("app.api.configured_email_settings", lambda: settings)
    monkeypatch.setattr("app.api._get_email_recovery_service", lambda: svc)
    return TestClient(app, client=("192.0.2.7", 50000)), svc, deliveries, clock


def request(client, data, purpose="register"):
    r = client.post("/api/v1/auth/email/challenge", json={**data, "purpose": purpose})
    assert r.status_code == 200, r.text
    assert r.headers["Cache-Control"] == "no-store"
    assert "challenge_id" in r.json() and data["email"] not in r.text
    return r.json()["challenge_id"]


def register(client, data, deliveries):
    cid = request(client, data)
    code = deliveries[-1].code
    r = client.post("/api/v1/auth/email/register", json={**data, "challenge_id": cid, "code": code})
    assert r.status_code == 200, r.text
    assert "email" not in r.json()["profile"]
    return r.json(), cid, code


def headers(response):
    return {"Authorization": "Bearer " + response["token"]}


def test_register_verified_then_reset_revokes_all_sessions(monkeypatch, tmp_path):
    c, svc, deliveries, clock = setup(monkeypatch, tmp_path)
    data = identity("verified-test")
    assert c.get("/api/v1/auth/email/status").json() == {"enabled": True, "required": True}
    assert c.post("/api/v1/auth/register", json=data).status_code == 428
    response, cid, code = register(c, data, deliveries)
    assert c.get("/api/v1/auth/email/account", headers=headers(response)).json() == {"verified": True}
    assert c.post("/api/v1/auth/email/register", json={**data, "challenge_id": cid, "code": code}).status_code == 400
    with svc.store.db.connect() as conn:
        row = conn.fetchone("SELECT * FROM farmer_email_challenges")
        assert row["id"] != cid and row["code_hash"] != code
        assert data["email"] not in repr(row) and data["phone"] not in repr(row)
    second_session = c.post("/api/v1/auth/login", json=data).json()
    # Wrong email for the same number gets the generic request response and no send.
    clock[0] += 61
    amount = len(deliveries)
    request(c, {**data, "email": identity("wrong-email")["email"]}, "reset")
    assert len(deliveries) == amount
    rid = request(c, data, "reset")
    reset_code = deliveries[-1].code
    new_pin = synthetic_pin("new-verified-test")
    reset = {**data, "challenge_id": rid, "code": reset_code, "new_pin": new_pin}
    assert c.post("/api/v1/auth/email/reset", json=reset).status_code == 200
    assert c.post("/api/v1/auth/email/reset", json=reset).status_code == 400
    for session in (response, second_session):
        assert c.get("/api/v1/farmers/me", headers=headers(session)).status_code == 401
    assert c.post("/api/v1/auth/login", json=data).status_code == 401
    assert c.post("/api/v1/auth/login", json={**data, "pin": new_pin}).status_code == 200


def test_wrong_codes_expiry_purpose_and_resend(monkeypatch, tmp_path):
    c, svc, deliveries, clock = setup(monkeypatch, tmp_path)
    data = identity("wrong-codes")
    cid = request(c, data)
    code = deliveries[-1].code
    fake = f"{(int(code) + 1) % 100_000_000:08d}"
    for _ in range(5):
        assert (
            c.post("/api/v1/auth/email/register", json={**data, "challenge_id": cid, "code": fake}).status_code == 400
        )
    assert c.post("/api/v1/auth/email/register", json={**data, "challenge_id": cid, "code": code}).status_code == 400
    clock[0] += 61
    rid = request(c, data)
    old_code = deliveries[-1].code
    clock[0] += 61
    new_id = request(c, data)
    new_code = deliveries[-1].code
    assert (
        c.post("/api/v1/auth/email/register", json={**data, "challenge_id": rid, "code": old_code}).status_code == 400
    )
    assert (
        c.post(
            "/api/v1/auth/email/reset", json={**data, "challenge_id": new_id, "new_pin": data["pin"], "code": new_code}
        ).status_code
        == 400
    )
    other = identity("other-account")
    assert (
        c.post("/api/v1/auth/email/register", json={**other, "challenge_id": new_id, "code": new_code}).status_code
        == 400
    )
    clock[0] += 600
    assert (
        c.post("/api/v1/auth/email/register", json={**data, "challenge_id": new_id, "code": new_code}).status_code
        == 400
    )
    assert svc.store.get_profile_by_phone(data["phone"]) is None


def test_existing_account_enrollment_requires_pin_and_cannot_replace(monkeypatch, tmp_path):
    c, _svc, deliveries, clock = setup(monkeypatch, tmp_path)
    data = identity("legacy-existing")
    monkeypatch.setenv("KHETSATHI_EMAIL_VERIFICATION_ENABLED", "false")
    r = c.post("/api/v1/auth/register", json=data)
    assert r.status_code == 200
    session = r.json()
    monkeypatch.setenv("KHETSATHI_EMAIL_VERIFICATION_ENABLED", "true")
    assert c.post("/api/v1/auth/login", json=data).status_code == 200
    assert c.get("/api/v1/auth/email/account", headers=headers(session)).json() == {"verified": False}
    request(c, data, "reset")
    assert not deliveries
    endpoint = "/api/v1/auth/email/enroll/challenge"
    r = c.post(endpoint, headers=headers(session), json={**data, "current_pin": synthetic_pin("other-pin")})
    assert r.status_code == 200 and not deliveries
    r = c.post(endpoint, headers=headers(session), json={**data, "current_pin": data["pin"]})
    assert r.status_code == 200 and len(deliveries) == 1
    proof = {**data, "current_pin": data["pin"], "challenge_id": r.json()["challenge_id"], "code": deliveries[-1].code}
    assert c.post("/api/v1/auth/email/enroll/confirm", json=proof).status_code == 401
    assert c.post("/api/v1/auth/email/enroll/confirm", headers=headers(session), json=proof).status_code == 200
    clock[0] += 61
    assert (
        c.post(
            endpoint,
            headers=headers(session),
            json={**data, "email": identity("replacement")["email"], "current_pin": data["pin"]},
        ).status_code
        == 200
    )
    assert len(deliveries) == 1
    assert c.get("/api/v1/auth/email/account", headers=headers(session)).json() == {"verified": True}


def test_durable_budget_and_concurrent_replay(monkeypatch, tmp_path):
    _c, svc, _deliveries, _clock = setup(monkeypatch, tmp_path)
    # Lower cap only for synthetic test; reconstruct service to prove SQL budget
    # survives an app restart, credential-free across clients/threads.
    with patch("app.email_recovery_service._MAX_DAY_SENDS", 2):
        first_data = identity("race-first")
        first = PublicChallengeRequest(**first_data, purpose="register")
        second_data = identity("race-second")
        second = PublicChallengeRequest(**second_data, purpose="register")
        third = PublicChallengeRequest(**identity("race-third"), purpose="register")

        def reserve(req):
            return svc.request_public(req)

        with ThreadPoolExecutor(max_workers=3) as pool:
            result = list(pool.map(reserve, (first, second, third)))
        assert sum(delivery is not None for _, delivery in result) == 2
        restart = EmailRecoveryService(svc.store, svc.settings, svc.mailer, svc.clock)
        assert restart.request_public(PublicChallengeRequest(**identity("restart"), purpose="register"))[1] is None
        index = next(i for i, (_, delivery) in enumerate(result) if delivery is not None)
        response, delivery = result[index]
        svc.deliver(delivery)
        data = (first_data, second_data, identity("race-third"))[index]
        proof = VerifiedRegistrationRequest(**data, challenge_id=response.challenge_id, code=delivery.code)
        barrier = threading.Barrier(2)

        def finish(_):
            barrier.wait()
            try:
                svc.complete_registration(proof)
                return True
            except EmailRecoveryError:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(finish, range(2))) == [False, True]


def test_provider_failure_and_validation_are_safe(monkeypatch, tmp_path):
    c, svc, _deliveries, _clock = setup(monkeypatch, tmp_path)
    data = identity("delivery-failure")
    req = PublicChallengeRequest(**data, purpose="register")
    result, delivery = svc.request_public(req)
    svc.mailer = lambda _: False
    svc.deliver(delivery)
    proof = VerifiedRegistrationRequest(**data, challenge_id=result.challenge_id, code=delivery.code)
    try:
        svc.complete_registration(proof)
        raise AssertionError("Unconfirmed delivery authorized registration.")
    except EmailRecoveryError:
        pass
    bad = "private-secret-" + secrets.token_hex(6)
    r = c.post(
        "/api/v1/auth/email/reset",
        json={**data, "challenge_id": result.challenge_id, "code": bad, "new_pin": data["pin"]},
    )
    assert r.status_code == 422 and bad not in r.text and data["email"] not in r.text
    with svc.store.db.connect() as conn:
        assert conn.fetchone("SELECT sent FROM farmer_email_challenges")["sent"] == 0
    assert svc.store.get_profile_by_phone(data["phone"]) is None


def test_http_adapter_uses_one_fixed_https_request_without_retry(monkeypatch, tmp_path):
    _c, svc, _deliveries, _clock = setup(monkeypatch, tmp_path)
    data = identity("mail-adapter")
    _response, delivery = svc.request_public(PublicChallengeRequest(**data, purpose="register"))
    import httpx

    captured = []

    def fake_post(url, **kwargs):
        captured.append((url, kwargs))
        return httpx.Response(202)

    monkeypatch.setattr("httpx.post", fake_post)
    assert ResendMailer(svc.settings)(delivery)
    assert len(captured) == 1
    url, payload = captured[0]
    assert url == "https://api.resend.com/emails"
    assert payload["headers"]["Authorization"] == "Bearer " + svc.settings.api_key
    assert payload["follow_redirects"] is False and payload["timeout"] <= 8
    assert payload["json"]["to"] == [data["email"]]
    assert delivery.code in payload["json"]["text"] and data["phone"] not in repr(payload["json"])
    assert delivery.code not in payload["json"]["subject"]


def test_misconfigured_requested_feature_fails_new_signup_closed_preserves_login(monkeypatch, tmp_path):
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("KHETSATHI_ENABLE_SAMPLE_DEMO", "false")
    monkeypatch.setenv("KHETSATHI_FARMER_DB", str(tmp_path / "farmer.sqlite3"))
    c = TestClient(app, client=("192.0.2.8", 50000))
    data = identity("before-config")
    assert c.get("/api/v1/auth/email/status").json() == {"enabled": False, "required": False}
    assert c.post("/api/v1/auth/register", json=data).status_code == 200
    monkeypatch.setenv("KHETSATHI_EMAIL_VERIFICATION_ENABLED", "true")
    assert c.get("/api/v1/auth/email/status").json() == {"enabled": False, "required": True}
    assert c.post("/api/v1/auth/register", json=identity("blocked-config")).status_code == 428
    assert c.post("/api/v1/auth/login", json=data).status_code == 200
    assert c.post("/api/v1/auth/email/challenge", json={**data, "purpose": "reset"}).status_code == 503
