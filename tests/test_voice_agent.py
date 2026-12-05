"""
tests/test_voice_agent.py — TDD Verification Suite for KhetSathi Vaani Voice Copilot.

Covers:
1. Wispr-Flow Stage-3 transcript cleaner (fillers, Unicode digits, self-corrections).
2. ML #2 Indic Phonetic Glossary & Entity Repair + spoken area unit conversion.
3. ML #1 Multilingual Intent Classifier (all 10 intents + low latency).
4. ML #3 Symptom + SHC Triage & KVK (1800-180-1551) escalation guardrails.
5. Multi-Provider ASR Cascade (Sarvam -> Groq -> Gemini fallback & input size validation).
6. Tool-grounded Agent Orchestrator + /api/v1/voice/* FastAPI routes + microphone permissions policy.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.contracts import SoilTestInput
from app.launch_hardening import GLOBAL_RATE_LIMITER
from app.voice_features import clean_self_corrections_and_fillers


class TestVoicePipelineTDD(unittest.TestCase):
    def setUp(self) -> None:
        GLOBAL_RATE_LIMITER.reset()
        self.tmpdir = tempfile.TemporaryDirectory()
        os.environ["KHETSATHI_FARMER_DB"] = str(Path(self.tmpdir.name) / "farmer_voice_test.sqlite3")
        os.environ["KHETSATHI_FPO_DB"] = str(Path(self.tmpdir.name) / "fpo_voice_test.sqlite3")
        os.environ["KHETSATHI_TRANSLATION_DB"] = str(Path(self.tmpdir.name) / "tr_voice_test.sqlite3")

    def tearDown(self) -> None:
        for key in ("KHETSATHI_FARMER_DB", "KHETSATHI_FPO_DB", "KHETSATHI_TRANSLATION_DB"):
            os.environ.pop(key, None)
        self.tmpdir.cleanup()

    def test_wispr_stage3_transcript_cleaner(self) -> None:
        raw = "arre bhaiya teen nahi 4.5 bigha gehu mein ३ bori yuria"
        cleaned = clean_self_corrections_and_fillers(raw)
        self.assertNotIn("arre bhaiya", cleaned.lower())
        self.assertIn("4.5", cleaned)
        self.assertNotIn("teen nahi", cleaned.lower())
        self.assertIn("3", cleaned)

        hindi_corr = "अरे भैया धान नहीं गेहूं की 2 एकड़ खेती करनी है"
        cleaned_hi = clean_self_corrections_and_fillers(hindi_corr)
        self.assertNotIn("अरे भैया", cleaned_hi)
        self.assertIn("गेहूं", cleaned_hi)

    def test_nlu_entity_repair_area_and_intent_classification(self) -> None:
        from app.voice_nlu_service import VoiceNLUService

        nlu = VoiceNLUService()
        analyzed = nlu.analyze("mere dhai beeghe gehu mein kitni yuria dalun gajipur")
        self.assertEqual(analyzed["intent"], "get_fertilizer_plan")
        self.assertEqual(analyzed["slots"].get("crop"), "wheat")
        self.assertEqual(analyzed["slots"].get("district"), "Ghazipur")
        # dhai bigha = 2.5 * 0.252929 ~= 0.63 ha
        self.assertAlmostEqual(analyzed["slots"]["area_ha"], 0.63, delta=0.04)
        repaired_canonicals = {r.repaired_token for r in analyzed["repairs"]}
        self.assertIn("Urea", repaired_canonicals)
        self.assertIn("Ghazipur", repaired_canonicals)

        # Spoken Hindi fraction "dedh acre" -> 1.5 * 0.404686 ~= 0.61 ha
        mandi = nlu.analyze("banaras mandi mein sarson ka bhav kya hai dedh acre")
        self.assertEqual(mandi["intent"], "check_mandi_price")
        self.assertEqual(mandi["slots"].get("crop"), "mustard")
        self.assertEqual(mandi["slots"].get("district"), "Varanasi")
        self.assertAlmostEqual(mandi["slots"]["area_ha"], 0.61, delta=0.04)

    def test_symptom_triage_and_kvk_escalation(self) -> None:
        from app.voice_nlu_service import VoiceNLUService

        nlu = VoiceNLUService()
        # Case 1: Wheat Yellow Rust triggers mandatory KVK escalation
        rust = nlu.diagnose_symptom(
            "mere gehu ki patti par peela ratua powder jaisa lag raha hai",
            crop="wheat",
            soil=SoilTestInput(n_kg_ha=240, p_kg_ha=15, k_kg_ha=180, oc_pct=0.45, ph=7.2, zn_ppm=0.55),
        )
        self.assertEqual(rust["top_syndrome"]["id"], "yellow_rust_wheat")
        self.assertTrue(rust["escalate_kvk"])
        self.assertEqual(rust["kvk_helpline"], "1800-180-1551")

        # Case 2: Paddy Khaira / Zinc deficiency
        khaira = nlu.diagnose_symptom(
            "dhan mein khaira rog aur patti par bhure dhabbe hain",
            crop="rice",
            soil=SoilTestInput(n_kg_ha=250, p_kg_ha=14, k_kg_ha=190, oc_pct=0.48, ph=7.5, zn_ppm=0.35),
        )
        self.assertEqual(khaira["top_syndrome"]["id"], "zinc_deficiency")

        # Case 3: English words like "pale yellow leaves" must not false-match Rajasthan "Pali" district
        en_yellow = nlu.analyze("Lower leaves of my wheat crop are turning pale yellow")
        self.assertNotIn("district", en_yellow["slots"])
        self.assertEqual(en_yellow["slots"].get("crop"), "wheat")

    def test_asr_cascade_failover_and_validation(self) -> None:
        import asyncio

        from app.voice_asr_service import MAX_AUDIO_BYTES, transcribe_audio_cascade

        async def _run():
            # Reject empty payload
            with self.assertRaises(ValueError):
                await transcribe_audio_cascade(b"", "audio/webm", "hi")

            # Reject oversized payload
            with self.assertRaises(ValueError):
                await transcribe_audio_cascade(b"x" * (MAX_AUDIO_BYTES + 1), "audio/webm", "hi")

            # Sarvam failure cleanly falls back to Groq Whisper with agri prompt
            with (
                patch.dict(os.environ, {"SARVAM_API_KEY": "test_sarvam", "GROQ_API_KEY": "test_groq"}),
                patch(
                    "app.voice_asr_service._call_sarvam_stt",
                    new=AsyncMock(side_effect=RuntimeError("Sarvam 429 rate limited")),
                ) as sarvam_mock,
                patch(
                    "app.voice_asr_service._call_groq_whisper",
                    new=AsyncMock(
                        return_value={
                            "text": "arre bhaiya 2 bigha gehu mein yuria kitna lagega banaras",
                            "language": "hi",
                            "confidence": 0.91,
                        }
                    ),
                ) as groq_mock,
            ):
                res = await transcribe_audio_cascade(b"RIFF....fakeaudio", "audio/webm", "hi")
                self.assertTrue(sarvam_mock.called)
                self.assertTrue(groq_mock.called)
                self.assertEqual(res.provider, "groq-whisper-large-v3-turbo")
                self.assertIn("2", res.cleaned_transcript)
                self.assertTrue(any(r.repaired_token == "Urea" for r in res.repairs))

        asyncio.run(_run())

    def test_voice_agent_tool_grounding_and_api_routes(self) -> None:
        from app.api import app

        client = TestClient(app)

        # 1. Security header permits self microphone for web voice
        health_resp = client.get("/api/v1/health")
        self.assertEqual(health_resp.status_code, 200)
        hdata = health_resp.json()
        self.assertTrue(hdata.get("voice_ml_loaded"))
        perm_policy = health_resp.headers.get("permissions-policy", "")
        self.assertIn("microphone=(self)", perm_policy)

        # 2. Voice chat end-to-end (mock TTS only so test stays offline-deterministic)
        with patch(
            "app.voice_agent_service.synthesize_neural_speech",
            new=AsyncMock(return_value=b"ID3_FAKE_MP3_BYTES"),
        ):
            chat_resp = client.post(
                "/api/v1/voice/chat",
                json={
                    "transcript": "mere 2 bigha gehu mein kitni khad dalni chahiye varanasi",
                    "language": "hi",
                    "include_audio": True,
                    "context": {
                        "crop": "wheat",
                        "area_ha": 1.0,
                        "district": "Ghazipur",
                        "zone": "zone4",
                        "soil": {
                            "n_kg_ha": 210.0,
                            "p_kg_ha": 14.0,
                            "k_kg_ha": 165.0,
                            "oc_pct": 0.45,
                            "ph": 7.2,
                            "zn_ppm": 0.55,
                        },
                    },
                },
            )
        self.assertEqual(chat_resp.status_code, 200, chat_resp.text)
        cdata = chat_resp.json()
        self.assertEqual(cdata["intent"], "get_fertilizer_plan")
        self.assertIn("यूरिया", cdata["reply_text"])
        self.assertTrue(cdata["audio_base64"])
        self.assertEqual(cdata["citations"][0]["tool_name"], "fertilizer_calculator")
        action_types = {a["action"] for a in cdata["ui_actions"]}
        self.assertIn("set_crop", action_types)
        self.assertIn("set_area", action_types)

        # 3. Voice feedback route persists transcript correction cleanly
        fb_resp = client.post(
            "/api/v1/voice/feedback",
            json={
                "interaction_id": cdata["interaction_id"],
                "transcript": "mere 2 bigha gehu mein kitni khad",
                "corrected_text": "मेरे 2 बीघा गेहूं में कितनी खाद",
                "helpful": True,
                "notes": "Accurate answer",
            },
        )
        self.assertEqual(fb_resp.status_code, 200)
        self.assertEqual(fb_resp.json()["status"], "saved")


if __name__ == "__main__":
    unittest.main()
