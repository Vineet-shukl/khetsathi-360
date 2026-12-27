"""Regression coverage for manual/voice agreement without local-unit guessing."""

import subprocess
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from app.land_area import POLICY, normalize_area
from app.voice_nlu_service import VoiceNLUService

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "quantity,unit,expected",
    [
        (2, "hectare", (2.0, None)),
        (1.25, "acre", (0.5058575, None)),
        (0.101, "ha", (0.101, None)),
        (0.1, "ha", (0.1, None)),
        (100, "ha", (100.0, None)),
        (0.062, "ha", (None, "range")),
        (0, "ha", (None, "range")),
        (-1, "ha", (None, "range")),
        ("", "ha", (None, "range")),
        (101, "ha", (None, "range")),
        (float("nan"), "ha", (None, "range")),
        (2, "bigha", (None, "local")),
        (2, "bigha_kaccha", (None, "local")),
        (2, "bigha_pucca", (None, "local")),
    ],
)
def test_shared_normalization(quantity, unit, expected):
    assert normalize_area(quantity, unit) == expected


@pytest.mark.parametrize(
    "phrase,error",
    [
        ("गाजीपुर गेहूं 2 कच्चा बीघा", "local"),
        ("गाजीपुर गेहूं 2 पक्का बीघा", "local"),
        ("गाजीपुर गेहूं 2 बीघा", "local"),
        ("Ghazipur wheat 2 kaccha bigha", "local"),
        ("2 pucca bigha wheat", "local"),
        ("दो बीघा गेहूं", "local"),
        ("wheat fertilizer per bigha", "local"),
        ("0.062 ha wheat", "range"),
        ("0 ha wheat", "range"),
        ("-2 ha wheat", "range"),
        ("101 ha wheat", "range"),
    ],
)
def test_voice_slots_do_not_guess(phrase, error):
    slots = VoiceNLUService().analyze(phrase)["slots"]
    assert slots["area_error"] == error
    assert "area_ha" not in slots


def test_voice_and_manual_supported_area_precision():
    nlu = VoiceNLUService()
    for phrase, qty, unit in [
        ("गाजीपुर गेहूं 2 हेक्टेयर", 2, "hectare"),
        ("Ghazipur wheat 1.25 acre", 1.25, "acre"),
        ("0.101 ha wheat", 0.101, "hectare"),
    ]:
        slots = nlu.analyze(phrase)["slots"]
        assert slots["area_ha"] == normalize_area(qty, unit)[0]
    assert nlu.analyze("2 बीघा गेहूं")["slots"]["area_unit"] == "bigha_unspecified"


def test_invalid_voice_area_stops_before_tools_or_llm():
    from app.api import app

    client = TestClient(app)
    with (
        patch("app.voice_agent_service._should_use_cloud_llm", return_value=True),
        patch("app.voice_agent_service._run_groq_khetmitra_loop", new=AsyncMock()) as llm,
        patch("app.voice_agent_service.execute_khetmitra_tool") as tool,
    ):
        for query, context in [
            ("2 kaccha bigha wheat fertilizer", {"crop": "wheat", "area_ha": 1}),
            ("0.062 hectare wheat fertilizer", {"crop": "wheat", "area_ha": 1}),
            ("wheat fertilizer plan", {"crop": "wheat", "area_confirmation_required": True}),
        ]:
            res = client.post(
                "/api/v1/voice/chat",
                json={"transcript": query, "language": "en", "context": context, "include_audio": False},
            )
            assert res.status_code == 200, res.text
            result = res.json()
            assert result["agent_mode"] == "khetmitra-area-confirmation"
            assert result["ui_actions"] == []
            assert result["citations"] == []
        llm.assert_not_called()
        tool.assert_not_called()


def test_browser_policy_matches_authoritative_json():
    # The checked-in JS is generated for offline use, and parity is enforced.
    file = ROOT / "frontend" / "land-area-policy.js"
    original = file.read_bytes()
    subprocess.run(["python", str(ROOT / "scripts" / "build_land_area_policy.py"), "--check"], check=True)
    assert file.read_bytes() == original
    assert set(POLICY["messages"]) == {"en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml"}


def test_voice_valid_precise_area_is_not_rounded_or_replaced():
    from app.api import app

    with patch.dict("os.environ", {"ENABLE_KHETMITRA_LLM": "false"}):
        res = TestClient(app).post(
            "/api/v1/voice/chat",
            json={
                "transcript": "Ghazipur wheat 0.101 hectare fertilizer plan",
                "language": "en",
                "include_audio": False,
                "context": {"crop": "wheat", "area_confirmation_required": True},
            },
        )
    assert res.status_code == 200, res.text
    result = res.json()
    assert result["slots"]["area_ha"] == 0.101
    actions = [a for a in result["ui_actions"] if a["action"] == "set_area"]
    assert actions and actions[0]["payload"]["area_ha"] == 0.101
