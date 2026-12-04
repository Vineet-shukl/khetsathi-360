"""
tests/test_translation_and_icons.py — TDD tests for English-canonical 2-tier
dynamic translation service, glossary/placeholder guardrails, multi-lang TTS,
and unified SVG icon sprite contracts.
"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent


class TestTranslationAndIcons(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_translations.db"
        os.environ["KHETSATHI_TRANSLATION_DB"] = str(self.db_path)

        from app.api import app

        self.client = TestClient(app)

    def tearDown(self):
        os.environ.pop("KHETSATHI_TRANSLATION_DB", None)
        self.tmp_dir.cleanup()

    def test_languages_directory_lists_indian_languages_and_tts_voices(self):
        resp = self.client.get("/api/v1/languages")
        self.assertEqual(resp.status_code, 200)
        langs = resp.json()
        codes = {item["code"] for item in langs}
        self.assertTrue({"en", "hi", "mr", "bn", "gu", "kn", "ta", "te"}.issubset(codes))
        for item in langs:
            self.assertIn("native_name", item)
            self.assertIn("tts_voice", item)
            self.assertTrue(item["tts_voice"].endswith("Neural"))

    def test_translate_identity_english_and_cached_regional_flow(self):
        # 1. Identity English returns source text immediately
        en_resp = self.client.post(
            "/api/v1/translate",
            json={
                "target_lang": "en",
                "texts": {"greeting": "Apply 2.5 bags DAP at sowing"},
            },
        )
        self.assertEqual(en_resp.status_code, 200)
        en_data = en_resp.json()
        self.assertEqual(en_data["provider"], "identity")
        self.assertEqual(en_data["translations"]["greeting"], "Apply 2.5 bags DAP at sowing")

        # 2. Pre-warm / translate into Hindi with protected placeholders (deterministic mock for CI)
        mocked_tr = AsyncMock(
            return_value={
                "bags": "बुवाई पर {count} बोरी डीएपी डालें",
                "rain": "बारिश की संभावना (80%): यूरिया अभी न डालें।",
            }
        )
        with patch("app.translation_service._call_gemini_colloquial_translate", mocked_tr):
            hi_resp = self.client.post(
                "/api/v1/translate",
                json={
                    "target_lang": "hi",
                    "texts": {
                        "bags": "Apply {count} bags DAP at sowing",
                        "rain": "Rain expected (80%): hold Urea top-dressing.",
                    },
                },
            )
        self.assertEqual(hi_resp.status_code, 200)
        hi_data = hi_resp.json()
        self.assertEqual(hi_data["provider"], "gemini_colloquial")
        self.assertIn("bags", hi_data["translations"])
        self.assertIn("{count}", hi_data["translations"]["bags"])
        self.assertIn("80%", hi_data["translations"]["rain"])

        # 3. Second call with same texts hits SQLite cache without calling Gemini again
        hi_cached = self.client.post(
            "/api/v1/translate",
            json={
                "target_lang": "hi",
                "texts": {
                    "bags": "Apply {count} bags DAP at sowing",
                },
            },
        )
        self.assertEqual(hi_cached.status_code, 200)
        self.assertEqual(hi_cached.json()["provider"], "sqlite_cache")
        self.assertEqual(hi_cached.json()["cached_count"], 1)

        # 4. Offline key miss gracefully falls back to source English
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            offline_resp = self.client.post(
                "/api/v1/translate",
                json={"target_lang": "mr", "texts": {"fresh": "Irrigate wheat at 21 days."}},
            )
        self.assertEqual(offline_resp.status_code, 200)
        self.assertEqual(offline_resp.json()["provider"], "offline_fallback")
        self.assertEqual(offline_resp.json()["translations"]["fresh"], "Irrigate wheat at 21 days.")

    def test_translate_rejects_unsupported_language(self):
        resp = self.client.post(
            "/api/v1/translate",
            json={"target_lang": "xx", "texts": {"a": "Hello"}},
        )
        self.assertEqual(resp.status_code, 422)

    def test_tts_voice_map_covers_all_supported_indian_languages(self):
        from app.tts_service import VOICE_MAP

        for code in ["en", "hi", "mr", "bn", "gu", "kn", "ml", "ta", "te", "pa"]:
            self.assertIn(code, VOICE_MAP)
            self.assertIn("Neural", VOICE_MAP[code])

    def test_icons_sprite_and_static_serving(self):
        sprite_path = ROOT / "frontend" / "icons-sprite.svg"
        self.assertTrue(sprite_path.exists(), "icons-sprite.svg must exist")
        sprite_text = sprite_path.read_text(encoding="utf-8")
        for sym in [
            "icon-wheat",
            "icon-flask-conical",
            "icon-sprout",
            "icon-tractor",
            "icon-leaf",
            "icon-satellite",
            "icon-building",
        ]:
            self.assertIn(f'id="{sym}"', sprite_text)

        resp = self.client.get("/static/icons-sprite.svg")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("icon-wheat", resp.text)

    def test_locale_packs_and_english_canonical_html(self):
        for lang_code in ["en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml"]:
            loc_file = ROOT / "frontend" / "locales" / f"{lang_code}.json"
            self.assertTrue(loc_file.exists(), f"Missing locale file: {loc_file}")
            data = json.loads(loc_file.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(data), 100, f"Locale {lang_code} too sparse")
            self.assertIn("hubSoilTitle", data)
            self.assertIn("hubFpoTitle", data)

        mr_resp = self.client.get("/static/locales/mr.json")
        self.assertEqual(mr_resp.status_code, 200)
        self.assertIn("hubSoilTitle", mr_resp.json())

        html = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
        self.assertIn('<html lang="en">', html)
        self.assertIn('id="lang-select"', html)
        self.assertIn("/static/icons-sprite.svg", html)
        self.assertIn("translateDynamicBlocks", html)
        self.assertIn("getApiLang", html)


if __name__ == "__main__":
    unittest.main()
