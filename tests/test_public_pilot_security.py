"""Public-pilot auth abuse and record isolation regressions."""

from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin

from app.api import app
from app.farmer_auth_service import FarmerAuthStore
from app.launch_hardening import GLOBAL_RATE_LIMITER, SlidingWindowRateLimiter
from app.voice_agent_service import VoiceInteractionStore


def configure(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("KHETSATHI_ENABLE_SAMPLE_DEMO", "false")
    monkeypatch.setenv("KHETSATHI_RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("KHETSATHI_FARMER_DB", str(tmp_path / "farmer.sqlite3"))
    monkeypatch.setenv("ENABLE_KHETMITRA_LLM", "false")
    GLOBAL_RATE_LIMITER.reset()
    return TestClient(app, client=("192.0.2.1", 50000))


def identity(label: str):
    return {"phone": synthetic_phone(label), "pin": synthetic_pin(label)}


def create_account(client, label):
    r = client.post("/api/v1/auth/register", json=identity(label))
    assert r.status_code == 200, r.text
    return r.json()


def auth(account):
    return {"Authorization": f"Bearer {account['token']}"}


def test_per_identity_across_ips_and_aliases_before_database(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    credentials = identity("identity-throttle")
    for index in range(6):
        caller = TestClient(app, client=(f"192.0.2.{index + 1}", 50000))
        assert caller.post("/api/v1/auth/login", json=credentials).status_code == 404
    # Misconfigured opt-out cannot disable production auth budgets.
    monkeypatch.setenv("KHETSATHI_RATE_LIMIT_ENABLED", "false")
    with patch("app.api._get_farmer_store", side_effect=AssertionError("throttle must precede DB")):
        for route in ("login", "register", "login-or-register"):
            r = client.post(f"/api/v1/auth/{route}", json=credentials)
            assert r.status_code == 429
            assert int(r.headers["Retry-After"]) > 0
    assert client.post("/api/v1/auth/register", json=identity("another-identity")).status_code == 200
    retained = repr(GLOBAL_RATE_LIMITER._buckets)
    assert credentials["phone"] not in retained
    assert "192.0.2.1" not in retained


def test_ip_budget_ignores_untrusted_forwarded_header_and_rejects_invalid_peer(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    # Each distinct identity has its own budget, but one ASGI peer cannot spoof a new IP.
    for index in range(45):
        r = client.post(
            "/api/v1/auth/login",
            json=identity(f"ip-budget-{index}"),
            headers={"X-Forwarded-For": f"198.51.100.{index + 1}"},
        )
        assert r.status_code == 404
    with patch("app.api._get_farmer_store", side_effect=AssertionError("throttle must precede DB")):
        assert client.post("/api/v1/auth/login", json=identity("over-ip-budget")).status_code == 429
        malformed = TestClient(app, client=("invalid-peer", 50000))
        assert malformed.post("/api/v1/auth/login", json=identity("invalid-client")).status_code == 429


def test_limiter_stays_bounded_and_preserves_long_identity_windows():
    limiter = SlidingWindowRateLimiter(max_buckets=2)
    with patch("app.launch_hardening.time.monotonic", return_value=0):
        assert limiter.check(("first", "auth_identity"), 1, 600)[0]
        assert limiter.check(("second", "short"), 1, 60)[0]
        assert not limiter.check(("overflow", "short"), 1, 60)[0]
        assert len(limiter._buckets) == 2
    with patch("app.launch_hardening.time.monotonic", return_value=61):
        assert limiter.check(("third", "short"), 1, 60)[0]
        assert not limiter.check(("first", "auth_identity"), 1, 600)[0]
        assert len(limiter._buckets) == 2


def test_saved_advisory_requires_owned_plot(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    a = create_account(client, "advisory-owner")
    b = create_account(client, "advisory-other")
    plot_a = a["profile"]["active_plot_id"]
    payload = {"plot_id": plot_a, "crop": "wheat", "summary": "Synthetic preview"}
    assert client.post("/api/v1/farmers/me/advisories", headers=auth(a), json=payload).status_code == 200
    assert client.post("/api/v1/farmers/me/advisories", headers=auth(b), json=payload).status_code == 404
    assert client.get("/api/v1/farmers/me/advisories", headers=auth(b)).json() == []
    assert len(client.get("/api/v1/farmers/me/advisories", headers=auth(a)).json()) == 1


def test_voice_session_collision_and_feedback_owner(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    a = create_account(client, "voice-owner")
    b = create_account(client, "voice-other")
    aid, bid = a["profile"]["id"], b["profile"]["id"]
    store = VoiceInteractionStore(tmp_path / "farmer.sqlite3")

    def turn(owner, marker, session="same-session"):
        return store.save_interaction(
            owner, session, marker, marker, "test", "get_fertilizer_plan", 1.0, {}, marker, "en", False
        )

    row_a = turn(aid, "Alice synthetic text")
    assert store.has_active_session_turns("same-session", aid)
    assert not store.has_active_session_turns("same-session", bid)
    assert not store.has_active_session_turns("same-session", None)
    assert store.get_session_history("same-session", bid) == []
    assert store.get_session_history("same-session", None) == []
    turn(bid, "Bob synthetic text")
    turn(aid, "Different session", "other-session")
    assert {m["content"] for m in store.get_session_history("same-session", aid)} == {"Alice synthetic text"}
    assert {m["content"] for m in store.get_session_history("same-session", bid)} == {"Bob synthetic text"}
    assert turn(None, "Guest synthetic private text") is None

    payload = {"interaction_id": row_a, "transcript": "Correction", "helpful": True}
    assert client.post("/api/v1/voice/feedback", headers=auth(b), json=payload).status_code == 404
    assert client.post("/api/v1/voice/feedback", json=payload).status_code == 404
    assert client.post("/api/v1/voice/feedback", headers=auth(a), json=payload).status_code == 200
    assert (
        client.post(
            "/api/v1/voice/feedback", json={"transcript": "Guest private content", "helpful": False}
        ).status_code
        == 200
    )
    with store.db.connect() as conn:
        assert conn.fetchone("SELECT COUNT(*) AS c FROM voice_interactions")["c"] == 3
        guest = conn.fetchone("SELECT transcript, corrected_text, notes FROM voice_feedback WHERE farmer_id IS NULL")
        assert guest == {"transcript": "", "corrected_text": "", "notes": ""}

    # Guest voice endpoint works without initializing or reading the conversation store.
    with (
        patch("app.api._get_voice_store", side_effect=AssertionError("guest conversation storage forbidden")),
        patch("app.voice_agent_service.synthesize_neural_speech", new=AsyncMock(return_value=b"")),
    ):
        r = client.post("/api/v1/voice/chat", json={"transcript": "wheat fertilizer", "include_audio": False})
    assert r.status_code == 200
    assert r.json()["interaction_id"] is None


def test_session_revoked_on_logout(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    a = create_account(client, "logout-owner")
    store = FarmerAuthStore(tmp_path / "farmer.sqlite3")
    with store.db.connect() as conn:
        token = conn.fetchone("SELECT token_hash FROM farmer_sessions")["token_hash"]
        assert token != a["token"]
        assert len(token) == 64
    assert client.get("/api/v1/farmers/me", headers=auth(a)).status_code == 200
    assert client.post("/api/v1/auth/logout", headers=auth(a)).status_code == 200
    assert client.get("/api/v1/farmers/me", headers=auth(a)).status_code == 401


def test_new_production_pin_policy_preserves_existing_short_pin_login(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    weak = {"phone": synthetic_phone("weak-new"), "pin": "7" * 6}
    assert client.post("/api/v1/auth/register", json=weak).status_code == 422
    sequence = {"phone": synthetic_phone("sequence-new"), "pin": "".join(str(i) for i in range(1, 7))}
    assert client.post("/api/v1/auth/login-or-register", json=sequence).status_code == 422
    short = {"phone": synthetic_phone("short-new"), "pin": synthetic_pin("short-new", 4)}
    assert client.post("/api/v1/auth/register", json=short).status_code == 422
    # Simulate an existing local-test account created by the old four-digit policy.
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "local_demo")
    assert client.post("/api/v1/auth/register", json=short).status_code == 200
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "production")
    assert client.post("/api/v1/auth/login", json=short).status_code == 200


def test_legacy_offline_queue_is_inert_across_account_switch_and_reconnect():
    root = Path(__file__).resolve().parent.parent
    main = (root / "frontend/index.html").read_text()
    fpo = (root / "frontend/fpo-console.js").read_text()
    for source in (main, fpo):
        # Preserve old stored entries: mention the key only in a quarantine comment, and never access storage.
        assert source.count("khetsathi_offline_sync_queue") == 1
        marker = next(line for line in source.splitlines() if "khetsathi_offline_sync_queue" in line)
        assert marker.lstrip().startswith("//")
        assert "flushOfflinePilotQueue" not in source
        assert "flushSyncQueue" not in source
        assert "enqueueOfflineAction" not in source
        assert "pushOfflinePilotQueue" not in source
        assert "Offline record sync is paused" in source
    # The sign-in, sign-out and reconnect paths no longer trigger queue replay;
    # the only legacy pilot request helper refuses offline writes and does not report false saves.
    helper = main.split("async function enqueueOrSyncPilotEvent", 1)[1].split(
        "function updateHarvestSavingsPreview", 1
    )[0]
    assert "if (!navigator.onLine)" in helper
    assert "throw new Error" in helper
    assert "localStorage" not in helper
    assert "queued: true" not in helper


def test_private_responses_never_cache(monkeypatch, tmp_path):
    client = configure(monkeypatch, tmp_path)
    registration = client.post("/api/v1/auth/register", json=identity("private-no-store"))
    assert registration.status_code == 200
    assert registration.headers["Cache-Control"] == "no-store"
    headers = auth(registration.json())
    for path in ("/api/v1/farmers/me", "/api/v1/farmers/me/advisories", "/api/v1/farmers/me/export"):
        response = client.get(path, headers=headers)
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
    denied = client.get("/api/v1/farmers/me")
    assert denied.status_code == 401 and denied.headers["Cache-Control"] == "no-store"
    # Public liveness retains its separate process-only no-store contract.
    assert client.get("/api/v1/liveness").headers["Cache-Control"] == "no-store"
