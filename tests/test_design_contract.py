"""Public design contract; no real account, email or DB operation."""

import json
from pathlib import Path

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
    assert 'id="advanced-tools"' in home.text
    assert 'id="btn-scientific-mode"' not in home.text.split("</header>", 1)[0]
    assert 'id="btn-scientific-mode"' in home.text.split('<details id="advanced-tools"', 1)[1].split("</details>", 1)[0]
    assert 'id="btn-feedback-result"' in home.text
    assert 'id="fb-name"' in home.text
    assert "KhetSathi 360 – Fertilizer Calculator, Weather" in home.text
    assert "compare live Mandi vs CACP MSP payout" not in home.text
    assert client.get("/static/field-refresh.css?v=2").status_code == 200
    assert 'rel="canonical" href="https://khetsathi.app/future"' in client.get("/future").text
    fpo = client.get("/fpo")
    assert fpo.status_code == 200
    assert fpo.headers["Cache-Control"] == "no-store"
    assert fpo.headers["X-Robots-Tag"] == "noindex, follow"
    assert "FPO operations temporarily unavailable" in fpo.text
    assert 'href="/?tab=fpo"' in fpo.text
    assert client.get("/api/v1/fpo/records").status_code == 503
    assert "https://khetsathi.app/sitemap.xml" in client.get("/robots.txt").text
    assert "https://khetsathi.app/" in client.get("/sitemap.xml").text
    assert "testserver" not in client.get("/sitemap.xml").text


def test_market_status_labels_have_offline_translations():
    packs = {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in (Path(__file__).resolve().parents[1] / "frontend/locales").glob("*.json")
    }
    assert set(packs) == {"en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml"}
    labels = [
        "Loading mandi rates...",
        "Market source pending. Reference estimates are not confirmed selling prices.",
        "Reference estimates only — live market quotes unavailable",
        "Market data unavailable — displayed values may be stale",
        "Regional Mandi Price Board",
        "Market quotes",
        "Regional Mandis",
        "CACP MSP (₹/q)",
        "Price (₹ / quintal)",
        "FRP (₹/q)",
        "Advanced tools",
        "Help us improve",
        "Tap a crop to compare regional market estimates and government MSP or FRP references.",
        "Enter your expected harvest in quintals (1 q = 100 kg) to compare estimated market revenue and MSP or FRP references.",
        "MSP / FRP reference",
        "Market spread vs reference",
        "Market prices vs government reference (₹/q)",
        "Harvest revenue estimator",
        "Name or nickname (optional)",
        "Sending feedback…",
        "We could not confirm your feedback was saved. Your message is still here; please try again.",
    ]
    for lang, pack in packs.items():
        for label in labels:
            translated = pack["ui:" + label]
            assert translated
            if lang != "en":
                assert translated != label, (lang, label)


def test_original_identity_assets_are_local_and_small():
    import struct
    from xml.etree import ElementTree

    root = Path(__file__).resolve().parents[1] / "frontend"
    assets = ["favicon.svg", "field-landscape.svg", "field-icons.svg"]
    client = TestClient(app)
    for asset in assets:
        p = root / asset
        assert p.stat().st_size < 15000
        doc = ElementTree.parse(p).getroot()
        assert doc.tag.endswith("svg")
        assert all(not e.tag.endswith("script") for e in doc.iter())
        assert client.get("/static/" + asset).status_code == 200
    symbols = ElementTree.parse(root / "field-icons.svg").getroot()
    assert {s.get("id") for s in symbols} == {
        "farm",
        "market",
        "organic",
        "voice",
        "wheat",
        "rice",
        "maize",
        "mustard",
        "gram",
        "sugarcane",
    }
    for px in (192, 512):
        p = root / f"icon-{px}.png"
        header = p.read_bytes()[:24]
        assert header[:8] == b"\x89PNG\r\n\x1a\n"
        assert struct.unpack(">II", header[16:24]) == (px, px)
        assert p.stat().st_size < 25000
