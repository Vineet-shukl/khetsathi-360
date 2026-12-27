"""
tests/test_voice_agent.py — TDD Verification Suite for KhetMitra (खेतमित्र) Voice Copilot.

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
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin, synthetic_secret

from app.contracts import SoilTestInput
from app.db import DatabaseUnavailable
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

    def test_cloud_agent_does_not_repeat_tool_workflow_on_database_failure(self) -> None:
        from app.api import app

        client = TestClient(app)
        with (
            patch("app.voice_agent_service._should_use_cloud_llm", return_value=True),
            patch(
                "app.voice_agent_service._run_groq_khetmitra_loop", new=AsyncMock(side_effect=DatabaseUnavailable(900))
            ) as primary,
            patch("app.voice_agent_service._run_gemini_khetmitra_loop", new=AsyncMock()) as fallback,
        ):
            response = client.post(
                "/api/v1/voice/chat",
                json={"transcript": "2 hectare wheat fertilizer advice", "language": "en", "include_audio": False},
            )
        self.assertEqual(response.status_code, 503, response.text)
        self.assertEqual(response.json()["code"], "database_unavailable")
        primary.assert_awaited_once()
        fallback.assert_not_awaited()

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
        # Local bigha has no universally valid hectare conversion.
        self.assertEqual(analyzed["slots"]["area_error"], "local")
        self.assertNotIn("area_ha", analyzed["slots"])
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
                patch.dict(
                    os.environ,
                    {
                        "SARVAM_API_KEY": synthetic_secret("provider-sarvam"),
                        "GROQ_API_KEY": synthetic_secret("provider-groq"),
                    },
                ),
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

        # 2. Voice chat end-to-end (mock TTS + force deterministic sovereign NLU mode)
        with (
            patch.dict(os.environ, {"ENABLE_KHETMITRA_LLM": "false"}),
            patch(
                "app.voice_agent_service.synthesize_neural_speech",
                new=AsyncMock(return_value=b"ID3_FAKE_MP3_BYTES"),
            ),
        ):
            chat_resp = client.post(
                "/api/v1/voice/chat",
                json={
                    "transcript": "mere 2 hectare gehu mein kitni khad dalni chahiye varanasi",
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

        self.assertIsNone(cdata["interaction_id"])
        # 3. Guest feedback accepts an explicit helpfulness rating without conversation text persistence.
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

    def test_khetmitra_authenticated_profile_briefing_tool_calling_and_mutations(self) -> None:
        from unittest.mock import MagicMock

        from app.api import app

        client = TestClient(app)

        # 1. Authenticate Demo Farmer (explicit synthetic local fixture)
        login = client.post(
            "/api/v1/auth/login",
            json={"phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"], "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        )
        self.assertEqual(login.status_code, 200, login.text)
        token = login.json()["token"]
        auth_headers = {"Authorization": f"Bearer {token}"}

        # 2. Personalized KhetMitra Briefing hydrates Farmer name, plot summary, and smart prompts
        brief = client.get("/api/v1/voice/briefing?lang=hi", headers=auth_headers)
        self.assertEqual(brief.status_code, 200, brief.text)
        bdata = brief.json()
        self.assertTrue(bdata["authenticated"])
        self.assertIn("रामेश्वर प्रसाद", bdata["greeting"])
        self.assertIn("खेतमित्र", bdata["greeting"])
        self.assertIn("मुख्य गेहूं खेत", bdata["active_plot_summary"])
        self.assertGreaterEqual(len(bdata["suggested_prompts"]), 3)

        brief_en = client.get("/api/v1/voice/briefing?lang=en", headers=auth_headers)
        self.assertEqual(brief_en.status_code, 200)
        self.assertIn("KhetMitra is online", brief_en.json()["greeting"])

        # 3. Simulate Multi-Step Groq KhetMitra Tool Calling: create plot + calculate/save advisory + log irrigation
        groq_turn_1 = MagicMock(status_code=200)
        groq_turn_1.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "tc_1",
                                "type": "function",
                                "function": {
                                    "name": "create_farm_plot",
                                    "arguments": '{"plot_name": "KhetMitra Varanasi Makka", "crop": "maize", "area_ha": 1.25, "district": "Varanasi"}',
                                },
                            },
                            {
                                "id": "tc_2",
                                "type": "function",
                                "function": {
                                    "name": "calculate_fertilizer_and_advisory",
                                    "arguments": '{"crop": "maize", "area_ha": 1.25, "district": "Varanasi", "save_to_account": true}',
                                },
                            },
                            {
                                "id": "tc_3",
                                "type": "function",
                                "function": {
                                    "name": "log_field_action",
                                    "arguments": '{"action_code": "voice_irrigation", "action_title": "First Irrigation Logged", "quantity_text": "20 mm"}',
                                },
                            },
                        ],
                    }
                }
            ]
        }
        groq_turn_2 = MagicMock(status_code=200)
        groq_turn_2.json.return_value = {
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "रामेश्वर जी, आपका नया 'KhetMitra Varanasi Makka' प्लॉट (1.25 हेक्टेयर) बना दिया गया है, खाद योजना सेव कर दी गई है और सिंचाई दर्ज हो गई है।",
                    }
                }
            ]
        }

        post_mock = AsyncMock(side_effect=[groq_turn_1, groq_turn_2])
        with (
            patch.dict(os.environ, {"ENABLE_KHETMITRA_LLM": "true", "GROQ_API_KEY": synthetic_secret("provider-groq")}),
            patch("app.voice_agent_service.httpx.AsyncClient.post", new=post_mock),
            patch("app.voice_agent_service.synthesize_neural_speech", new=AsyncMock(return_value=b"MP3_OK")),
        ):
            jresp = client.post(
                "/api/v1/voice/chat",
                headers=auth_headers,
                json={
                    "transcript": "Varanasi mein 1.25 hectare makka ka naya plot banao, khad save karo aur sinchai log karo",
                    "session_id": "khetmitra_sid_1",
                    "language": "hi",
                    "include_audio": True,
                },
            )

        self.assertEqual(jresp.status_code, 200, jresp.text)
        jdata = jresp.json()
        self.assertEqual(jdata["agent_mode"], "khetmitra-groq-120b")
        self.assertEqual(jdata["session_id"], "khetmitra_sid_1")
        self.assertNotIn("**", jdata["reply_text"])
        self.assertTrue(all("Save this advisory" not in fp for fp in jdata["follow_up_prompts"]))
        step_tools = {s["tool_name"] for s in jdata["steps"]}
        self.assertIn("profile_memory", step_tools)
        self.assertIn("create_plot", step_tools)
        self.assertIn("fertilizer_engine", step_tools)
        self.assertIn("log_action", step_tools)
        ui_types = {a["action"] for a in jdata["ui_actions"]}
        self.assertIn("refresh_profile", ui_types)
        self.assertIn("set_crop", ui_types)

        # Confirm DB actually mutated with the new active plot and saved advisory!
        me = client.get("/api/v1/farmers/me", headers=auth_headers).json()
        self.assertTrue(any(p["plot_name"] == "KhetMitra Varanasi Makka" for p in me["plots"]))
        advs = client.get("/api/v1/farmers/me/advisories", headers=auth_headers).json()
        self.assertTrue(any(a["crop"] == "maize" and a["area_ha"] == 1.25 for a in advs))

        # 4. Verify Groq 503 fails over cleanly to Gemini KhetMitra + carries session_id history!
        gemini_ok = MagicMock(status_code=200)
        gemini_ok.json.return_value = {
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": "पिछले मक्का प्लॉट (1.25 हेक्टेयर) के लिए अगली कार्रवाई के रूप में खाद विभाजन तैयार है।"}]
                    }
                }
            ]
        }
        failover_mock = AsyncMock(side_effect=[MagicMock(status_code=503, text="Overloaded"), gemini_ok])
        tts_muted_mock = AsyncMock(return_value=b"SHOULD_NOT_BE_CALLED")
        with (
            patch.dict(
                os.environ,
                {
                    "ENABLE_KHETMITRA_LLM": "true",
                    "GROQ_API_KEY": synthetic_secret("provider-groq"),
                    "GEMINI_API_KEY": synthetic_secret("provider-gemini"),
                },
            ),
            patch("app.voice_agent_service.httpx.AsyncClient.post", new=failover_mock),
            patch("app.voice_agent_service.synthesize_neural_speech", new=tts_muted_mock),
        ):
            fresp = client.post(
                "/api/v1/voice/chat",
                headers=auth_headers,
                json={
                    "transcript": "aur uska agla step kya hai?",
                    "session_id": "khetmitra_sid_1",
                    "language": "hi",
                    "include_audio": False,
                },
            )
        self.assertEqual(fresp.status_code, 200, fresp.text)
        fdata = fresp.json()
        self.assertEqual(fdata["agent_mode"], "khetmitra-gemini-3.5")
        self.assertIsNone(fdata["audio_base64"])
        self.assertEqual(tts_muted_mock.await_count, 0)
        # Confirm second call payload included multi-turn session history from khetmitra_sid_1
        gemini_payload = failover_mock.call_args_list[1].kwargs["json"]
        self.assertGreaterEqual(len(gemini_payload["contents"]), 3)

    def test_khetmitra_branding_mute_and_nlu_mode_contracts(self) -> None:
        from app.api import app

        client = TestClient(app)
        with patch.dict(os.environ, {"ENABLE_KHETMITRA_LLM": "false"}):
            resp = client.post(
                "/api/v1/voice/chat",
                json={"transcript": "2 hectare gehu ki khad batao", "language": "hi", "include_audio": False},
            )
        self.assertEqual(resp.status_code, 200, resp.text)
        data = resp.json()
        self.assertEqual(data["agent_mode"], "khetmitra-nlu")
        self.assertIsNone(data["audio_base64"])

        root = Path(__file__).resolve().parent.parent / "frontend"
        copilot_js = (root / "vaani-copilot.js").read_text(encoding="utf-8")
        index_html = (root / "index.html").read_text(encoding="utf-8")
        future_html = (root / "future.html").read_text(encoding="utf-8")
        sprite_svg = (root / "icons-sprite.svg").read_text(encoding="utf-8")
        sw_js = (root / "sw.js").read_text(encoding="utf-8")

        self.assertIn("vaani-mute-btn", copilot_js)
        self.assertIn("ks_mitra_muted", copilot_js)
        self.assertIn("include_audio: !state.isMuted", copilot_js)
        self.assertIn("vaani-guardrail-popout", copilot_js)
        self.assertIn("createLoadingExchangeCard", copilot_js)
        self.assertIn("scrollExchangeToTop", copilot_js)
        self.assertIn("km-shimmer", copilot_js)
        self.assertNotIn("scrollBody.scrollTop = scrollBody.scrollHeight", copilot_js)
        self.assertIn("KhetMitra · खेतमित्र", copilot_js)
        self.assertIn("window.KhetMitra", copilot_js)
        self.assertIn("formatForSpeech", copilot_js)
        self.assertNotIn("jarvis", copilot_js.lower())

        readme_md = (root.parent / "README.md").read_text(encoding="utf-8")
        self.assertIn("KhetMitra", readme_md)
        self.assertNotIn("jarvis", readme_md.lower())

        self.assertIn('id="icon-volume-x"', sprite_svg)
        farmer_modules_js = (root / "farmer-modules.js").read_text(encoding="utf-8")
        self.assertRegex(sw_js, r"const CACHE_NAME = 'khetsathi-v[0-9]+\.[0-9]+-[^']+'")
        asset_version = re.search(r"farmer-modules\.js\?v=[0-9.]+", index_html)
        self.assertIsNotNone(asset_version)
        self.assertIn(asset_version.group(0), sw_js)
        voice_asset = re.search(r"vaani-copilot\.js\?v=[0-9.]+", index_html)
        self.assertIsNotNone(voice_asset)
        self.assertIn(voice_asset.group(0), sw_js)
        self.assertIn("window.KhetMitra?.formatForSpeech", index_html + "\n" + farmer_modules_js)
        self.assertIn("Ask KhetMitra", index_html)
        self.assertNotIn("Ask Vaani", index_html)
        self.assertNotIn("Vaani Voice AI", index_html)
        self.assertIn(voice_asset.group(0), future_html)
        self.assertIn("खेतमित्र से पूछें (KhetMitra)", future_html)

    def test_tts_pronunciation_normalization_en_hi(self) -> None:
        import sys
        from unittest.mock import MagicMock

        from app.api import app
        from app.tts_service import prepare_spoken_text

        en_in = (
            "Your Maharajganj plot has 0.50 ha and needs 120 kg/ha DAP at ₹2,425/q, "
            "2 g/L ZnSO4, 31°C, wind 12.5 km/h, pH 6.8, humidity 65%, KVK 1800-180-1551, 5G."
        )
        en_out = prepare_spoken_text(en_in, lang="en")
        self.assertIn("Maharajganj plot has 0.50 hectare", en_out)
        self.assertIn("120 kilograms per hectare", en_out)
        self.assertIn("D A P", en_out)
        self.assertIn("2425 rupees per quintal", en_out)
        self.assertIn("2 grams per liter", en_out)
        self.assertIn("Zinc Sulphate", en_out)
        self.assertIn("31 degrees Celsius", en_out)
        self.assertIn("12.5 kilometers per hour", en_out)
        self.assertIn("p H", en_out)
        self.assertIn("65 percent", en_out)
        self.assertIn("K V K", en_out)
        self.assertIn("1800, 180, 1551", en_out)
        self.assertIn("5G", en_out)
        self.assertEqual(
            prepare_spoken_text("Plot is 1.0 ha. Next 4 t/ha yield.", "en"),
            "Plot is 1.0 hectare. Next 4 tonnes per hectare yield.",
        )
        self.assertEqual(prepare_spoken_text("Area is 2.5 ha.", "en"), "Area is 2.5 hectares.")
        self.assertEqual(prepare_spoken_text(en_out, "en"), en_out)

        hi_in = (
            "गाजीपुर प्लॉट (0.50 ha) में 120 kg/ha NPK व 50 kg DAP डालें, "
            "भाव ₹2,425/q, मात्रा 2 g/L, हवा 10 km/h, तापमान 28°C, वर्षा 40%, 2-3 सप्ताह, KhetMitra और KVK।"
        )
        hi_out = prepare_spoken_text(hi_in, lang="hi")
        self.assertIn("0.50 हेक्टेयर", hi_out)
        self.assertIn("120 किलोग्राम प्रति हेक्टेयर", hi_out)
        self.assertIn("एन पी के", hi_out)
        self.assertIn("50 किलोग्राम", hi_out)
        self.assertIn("डी ए पी", hi_out)
        self.assertIn("2425 रुपये प्रति क्विंटल", hi_out)
        self.assertIn("2 ग्राम प्रति लीटर", hi_out)
        self.assertIn("10 किलोमीटर प्रति घंटा", hi_out)
        self.assertIn("28 डिग्री सेल्सियस", hi_out)
        self.assertIn("40 प्रतिशत", hi_out)
        self.assertIn("2 से 3", hi_out)
        self.assertIn("खेतमित्र", hi_out)
        self.assertIn("के वी के", hi_out)
        self.assertNotIn("/q", hi_out)

        # Verify /api/v1/tts/synthesize sends spoken-normalized text to edge_tts.Communicate
        captured: dict[str, str] = {}

        class _FakeCommunicate:
            def __init__(self, text: str, voice: str, rate: str = "+0%", volume: str = "+0%") -> None:
                captured["text"] = text
                captured["voice"] = voice

            async def stream(self):
                yield {"type": "audio", "data": b"FAKE_MP3_BYTES"}

        fake_edge_mod = MagicMock(Communicate=_FakeCommunicate)
        client = TestClient(app)
        with patch.dict(sys.modules, {"edge_tts": fake_edge_mod}):
            tts_resp = client.get("/api/v1/tts/synthesize", params={"text": "0.50 ha DAP", "lang": "hi"})
        self.assertEqual(tts_resp.status_code, 200)
        self.assertEqual(captured.get("text"), "0.50 हेक्टेयर डी ए पी")

    def test_compare_organic_roi_and_all_tools_smoke(self) -> None:
        import app.api as api_mod
        from app.contracts import FarmerProfile, VoiceContextSnapshot
        from app.khetmitra_tools import execute_khetmitra_tool, hydrate_farmer_context
        from app.voice_nlu_service import VoiceNLUService

        client = TestClient(api_mod.app)
        # Reproduces the live organic profit voice chat query with audio enabled
        with (
            patch.dict(os.environ, {"ENABLE_KHETMITRA_LLM": "false"}),
            patch("app.voice_agent_service.synthesize_neural_speech", new=AsyncMock(return_value=b"ORG_MP3")),
        ):
            org_resp = client.post(
                "/api/v1/voice/chat",
                json={
                    "transcript": "Compare organic profit for 0.50 ha wheat",
                    "language": "en",
                    "include_audio": True,
                },
            )
        self.assertEqual(org_resp.status_code, 200, org_resp.text)
        odata = org_resp.json()
        self.assertIn("PKVY", odata["reply_text"])
        self.assertIn("hectares", odata["reply_text"])
        self.assertTrue(odata["audio_base64"])

        # Smoke-test every tool branch against real models & demo farmer state
        farmer_store = api_mod._get_farmer_store()
        fpo_store = api_mod._get_fpo_store()
        nlu = api_mod._VOICE_NLU or VoiceNLUService()
        dm = api_mod._DISTRICT_MODEL
        ym = api_mod._YIELD_MODEL
        ml = api_mod._MODEL
        tok = client.post(
            "/api/v1/auth/login",
            json={"phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"], "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        ).json()["token"]
        demo = api_mod._optional_farmer_profile(f"Bearer {tok}")
        self.assertIsNotNone(demo)
        assert isinstance(demo, FarmerProfile)
        ctx = hydrate_farmer_context(demo, VoiceContextSnapshot(), farmer_store, nlu, dm)
        for tool_name, args in [
            ("get_farmer_profile_and_plots", {}),
            ("get_plot_season_tasks", {}),
            ("get_live_weather_and_spray_check", {"crop": "wheat", "district": "Ghazipur"}),
            ("get_mandi_prices_and_fpo_ledger", {"crop": "wheat"}),
            ("diagnose_crop_symptom", {"symptoms_text": "yellow lower leaves in wheat", "crop": "wheat"}),
            (
                "compare_crops_and_organic_roi",
                {"crop": "wheat", "area_ha": 0.5, "compare_with_crop": "mustard", "include_seeds": True},
            ),
            ("execute_ui_command", {"command": "open_organic_hub"}),
        ]:
            res = execute_khetmitra_tool(
                tool_name,
                args,
                ctx=ctx,
                profile=demo,
                lang="en",
                nlu=nlu,
                farmer_store=farmer_store,
                fpo_store=fpo_store,
                district_model=dm,
                ml_model=ml,
                yield_model=ym,
            )
            self.assertEqual(res["step"].status, "done", f"{tool_name} failed: {res}")
            if tool_name == "compare_crops_and_organic_roi":
                self.assertGreater(res["result"]["primary_crop"]["conventional_net_profit_inr"], 0)
                self.assertIn("compared_crop", res["result"])
                self.assertIn("top_varieties", res["result"])

    def test_early_farming_domain_guardrail_blocks_off_topic(self) -> None:
        from app.api import app
        from app.voice_agent_service import evaluate_farming_domain_guardrail
        from app.voice_nlu_service import VoiceNLUService

        nlu = VoiceNLUService()
        client = TestClient(app)
        llm_post_spy = AsyncMock()
        sid = "guardrail_isolation_sid_1"

        # 1. Explicit & subtle non-farming questions MUST block BEFORE cloud LLM or tools run
        off_topic_queries = [
            ("Who won yesterday's IPL cricket match?", "en"),
            ("What is the price of iPhone 16?", "en"),
            ("Write Python code for binary search", "en"),
            ("Who invented the light bulb?", "en"),
            ("बिरयानी की रेसिपी बताओ", "hi"),
            ("Tell me a joke about school", "en"),
        ]
        with (
            patch.dict(
                os.environ,
                {
                    "ENABLE_KHETMITRA_LLM": "true",
                    "GROQ_API_KEY": synthetic_secret("provider-groq"),
                    "GEMINI_API_KEY": synthetic_secret("provider-gemini"),
                },
            ),
            patch("app.voice_agent_service.httpx.AsyncClient.post", new=llm_post_spy),
        ):
            for q, lang in off_topic_queries:
                resp = client.post(
                    "/api/v1/voice/chat",
                    json={"transcript": q, "session_id": sid, "language": lang, "include_audio": False},
                )
                self.assertEqual(resp.status_code, 200, resp.text)
                body = resp.json()
                self.assertTrue(body["guardrail_blocked"], f"Expected block for: {q}")
                self.assertEqual(body["agent_mode"], "khetmitra-guardrail")
                self.assertEqual(body["intent"], "off_topic_blocked")
                self.assertGreaterEqual(len(body["follow_up_prompts"]), 2)

        # Verify zero external LLM HTTP calls happened for any blocked off-topic question
        self.assertEqual(llm_post_spy.await_count, 0)

        # 2. Genuine farm queries, govt farmer schemes, greetings, regional scripts & contextual follow-ups stay allowed
        allowed_cases = [
            ("How much urea for 2 bigha wheat?", False),
            ("PM-KISAN सब्सिडी योजना कैसे मिलती है?", False),
            ("Hello", False),
            ("நெல் உரம் அளவு", False),
            ("aur uska agla step kya hai?", True),
        ]
        for q, has_hist in allowed_cases:
            analyzed = nlu.analyze(q)
            allowed, reason = evaluate_farming_domain_guardrail(q, analyzed, has_session_turns=has_hist)
            self.assertTrue(allowed, f"Expected allowed for '{q}' (reason={reason})")

    def test_voice_language_switch_guardrail_and_persistence(self) -> None:
        from app.api import app

        client = TestClient(app)
        login = client.post(
            "/api/v1/auth/login",
            json={"phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"], "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        )
        self.assertEqual(login.status_code, 200, login.text)
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        with patch.dict(os.environ, {"ENABLE_KHETMITRA_LLM": "false", "GEMINI_API_KEY": ""}):
            r_mr = client.post(
                "/api/v1/voice/chat",
                headers=headers,
                json={"transcript": "Switch language to Marathi", "language": "en", "include_audio": False},
            )
            self.assertEqual(r_mr.status_code, 200, r_mr.text)
            d_mr = r_mr.json()
            self.assertFalse(d_mr["guardrail_blocked"])
            self.assertEqual(d_mr["reply_language"], "mr")
            self.assertIn({"action": "set_language", "payload": {"language": "mr"}}, d_mr["ui_actions"])
            me_mr = client.get("/api/v1/farmers/me", headers=headers).json()
            self.assertEqual(me_mr["preferred_language"], "mr")

            r_hi = client.post(
                "/api/v1/voice/chat",
                headers=headers,
                json={"transcript": "भाषा हिंदी कर दो", "language": "mr", "include_audio": False},
            )
            self.assertEqual(r_hi.status_code, 200, r_hi.text)
            d_hi = r_hi.json()
            self.assertFalse(d_hi["guardrail_blocked"])
            self.assertEqual(d_hi["reply_language"], "hi")
            self.assertIn({"action": "set_language", "payload": {"language": "hi"}}, d_hi["ui_actions"])
            me_hi = client.get("/api/v1/farmers/me", headers=headers).json()
            self.assertEqual(me_hi["preferred_language"], "hi")

    def test_multi_user_preferred_language_isolation_and_coordinator_access(self) -> None:
        from app.api import app

        client = TestClient(app)
        reg_a = client.post(
            "/api/v1/auth/register",
            json={
                "phone": synthetic_phone("account-7"),
                "pin": synthetic_pin("pin-0", 4),
                "full_name": "Marathi Farmer A",
                "district": "Nashik",
                "zone": "zone9",
                "preferred_language": "mr",
            },
        )
        self.assertEqual(reg_a.status_code, 200, reg_a.text)
        hdr_a = {"Authorization": f"Bearer {reg_a.json()['token']}"}

        reg_b = client.post(
            "/api/v1/auth/register",
            json={
                "phone": synthetic_phone("account-8"),
                "pin": synthetic_pin("pin-1", 4),
                "full_name": "Tamil Farmer B",
                "district": "Madurai",
                "zone": "zone10",
                "preferred_language": "ta",
            },
        )
        self.assertEqual(reg_b.status_code, 200, reg_b.text)
        hdr_b = {"Authorization": f"Bearer {reg_b.json()['token']}"}

        with patch.dict(
            os.environ,
            {
                "ENABLE_KHETMITRA_LLM": "false",
                "GEMINI_API_KEY": "",
                "KHETSATHI_FPO_ONBOARD_SECRET": synthetic_secret("voice-invite"),
            },
        ):
            brief_a = client.get("/api/v1/voice/briefing", headers=hdr_a).json()
            brief_b = client.get("/api/v1/voice/briefing", headers=hdr_b).json()
            self.assertEqual(brief_a["preferred_language"], "mr")
            self.assertEqual(brief_a["briefing_language"], "mr")
            self.assertEqual(brief_b["preferred_language"], "ta")
            self.assertEqual(brief_b["briefing_language"], "ta")

            chat_a = client.post(
                "/api/v1/voice/chat",
                headers=hdr_a,
                json={"transcript": "2 bigha wheat fertilizer dose", "include_audio": False},
            ).json()
            chat_b = client.post(
                "/api/v1/voice/chat",
                headers=hdr_b,
                json={"transcript": "2 bigha wheat fertilizer dose", "include_audio": False},
            ).json()
            self.assertEqual(chat_a["reply_language"], "mr")
            self.assertEqual(chat_b["reply_language"], "ta")

            # Coordinator registration + cluster creation + KhetMitra awareness
            reg_c = client.post(
                "/api/v1/auth/fpo/register",
                json={
                    "phone": synthetic_phone("account-9"),
                    "pin": synthetic_pin("pin-3", 4),
                    "full_name": "Gujarati Coordinator",
                    "district": "Rajkot",
                    "zone": "zone13",
                    "preferred_language": "gu",
                    "invite_code": synthetic_secret("voice-invite"),
                },
            )
            self.assertEqual(reg_c.status_code, 200, reg_c.text)
            hdr_c = {"Authorization": f"Bearer {reg_c.json()['token']}"}
            cl_res = client.post(
                "/api/v1/fpo/clusters",
                headers=hdr_c,
                json={
                    "cluster_code": "GUJ-RJK-01",
                    "cluster_name": "Rajkot Sardar FPO",
                    "district": "Rajkot",
                    "state": "Gujarat",
                    "zone": "zone13",
                    "season_name": "Rabi",
                },
            )
            self.assertEqual(cl_res.status_code, 200, cl_res.text)

            brief_c = client.get("/api/v1/voice/briefing", headers=hdr_c).json()
            self.assertEqual(brief_c["preferred_language"], "gu")
            self.assertEqual(brief_c["briefing_language"], "gu")
            self.assertIn("Rajkot Sardar FPO", brief_c["active_plot_summary"])

            nav_c = client.post(
                "/api/v1/voice/chat",
                headers=hdr_c,
                json={"transcript": "Open FPO Console", "language": "en", "include_audio": False},
            ).json()
            self.assertFalse(nav_c["guardrail_blocked"])
            self.assertIn({"action": "open_future_page", "payload": {"url": "/fpo"}}, nav_c["ui_actions"])

    def test_multipage_agent_and_10_language_frontend_contracts(self) -> None:
        import re

        root = Path(__file__).resolve().parent.parent / "frontend"
        expected_langs = {"en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml"}

        copilot_js = (root / "vaani-copilot.js").read_text(encoding="utf-8")
        self.assertIn("SPEECH_LOCALE_MAP", copilot_js)
        self.assertIn("onAuthChanged", copilot_js)
        self.assertIn("syncLanguage", copilot_js)
        for loc in ("en-IN", "hi-IN", "mr-IN", "pa-IN", "bn-IN", "gu-IN", "kn-IN", "ta-IN", "te-IN", "ml-IN"):
            self.assertIn(loc, copilot_js)

        for html_name in ("index.html", "fpo.html", "future.html"):
            html_txt = (root / html_name).read_text(encoding="utf-8")
            sel_m = re.search(r'<select[^>]*id="lang-select"[^>]*>(.*?)</select>', html_txt, re.S)
            self.assertIsNotNone(sel_m, f"Missing #lang-select in {html_name}")
            opts = set(re.findall(r'<option\s+value="([^"]+)"', sel_m.group(1)))
            self.assertEqual(opts, expected_langs, f"Unexpected languages in {html_name}: {opts}")
            voice_asset = re.search(r"vaani-copilot\.js\?v=[0-9.]+", html_txt)
            self.assertIsNotNone(voice_asset)
            self.assertIn(voice_asset.group(0), (root / "sw.js").read_text(encoding="utf-8"))

        index_html = (root / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="auth-pref-lang"', index_html)
        self.assertIn("window.KhetMitra?.onAuthChanged?.()", index_html)
        self.assertIn("window.KhetMitra?.syncLanguage?.()", index_html)

        fpo_html = (root / "fpo.html").read_text(encoding="utf-8")
        fpo_js = (root / "fpo-console.js").read_text(encoding="utf-8")
        self.assertNotIn("zone11", fpo_html + fpo_js)
        self.assertNotIn("pending_harvest", fpo_html + fpo_js)
        self.assertNotIn("ready_for_lot", fpo_html + fpo_js)
        self.assertIn("ready_to_sell", fpo_html)
        self.assertIn("dispatched", fpo_html)
        self.assertIn("zone10", fpo_html)
        self.assertIn("zone13", fpo_html)
        self.assertIn("window.KhetSathiVaaniHost", fpo_js)
        self.assertIn("getToken:", fpo_js)
        self.assertIn("applyActions:", fpo_js)
        self.assertIn("initCoordProfile", fpo_js)

        future_html = (root / "future.html").read_text(encoding="utf-8")
        self.assertIn("window.KhetSathiVaaniHost", future_html)
        self.assertIn("getToken:", future_html)
        self.assertIn("applyActions:", future_html)
        self.assertIn("khetsathi_lang", future_html)
        self.assertIn("expected_organic_price_per_q_inr", future_html)
        self.assertIn("organic_net_profit_inr", future_html)
        self.assertIn("net_profit_increase_inr", future_html)


if __name__ == "__main__":
    unittest.main()
