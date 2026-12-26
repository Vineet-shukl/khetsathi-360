"""Public design contract; no real account, email or DB operation."""

from fastapi.testclient import TestClient

from app.api import app


def test_canonical_public_routes_and_restricted_fpo(monkeypatch):
    monkeypatch.setenv("KHETSATHI_DEPLOYMENT_MODE", "production")
    monkeypatch.setenv("KHETSATHI_ENABLE_LEGACY_FPO", "false")
    client = TestClient(app)
    home = client.get("/")
    assert home.status_code == 200
    assert 'rel="canonical" href="https://khetsathi.app/"' in home.text
    assert 'id="btn-hero-primary" href="#step-1-container"' in home.text
    assert 'id="mandi-chart-status"' in home.text
    assert 'id="auth-email-code"' in home.text
    assert 'id="btn-continue-as-guest"' in home.text
    assert client.get("/static/field-refresh.css?v=1").status_code == 200
    assert 'rel="canonical" href="https://khetsathi.app/future"' in client.get("/future").text
    fpo = client.get("/fpo")
    assert fpo.status_code == 200
    assert fpo.headers["Cache-Control"] == "no-store"
    assert "FPO operations temporarily unavailable" in fpo.text
    assert 'href="/?tab=fpo"' in fpo.text
    assert client.get("/api/v1/fpo/records").status_code == 503
    assert "https://khetsathi.app/sitemap.xml" in client.get("/robots.txt").text
    assert "https://khetsathi.app/" in client.get("/sitemap.xml").text
    assert "testserver" not in client.get("/sitemap.xml").text
