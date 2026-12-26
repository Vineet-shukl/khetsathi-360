"""
tests/test_farmer_auth_and_ecosystem.py — TDD tests for Farmer Login-First Auth,
Personalized Plot Profiles, Saved Advisories & Ecosystem Role Classification.
"""

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin


class TestFarmerAuthAndEcosystem(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmp_dir.name) / "test_farmers.db"
        os.environ["KHETSATHI_FARMER_DB"] = str(self.db_path)

        from app.api import app

        self.client = TestClient(app)

    def tearDown(self):
        os.environ.pop("KHETSATHI_FARMER_DB", None)
        self.tmp_dir.cleanup()

    def test_ecosystem_directory_classifies_all_three_market_personas(self):
        resp = self.client.get("/api/v1/ecosystem/directory")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        role_ids = {p["id"] for p in data["personas"]}
        self.assertEqual(role_ids, {"farmer", "fpo", "agronomist"})
        self.assertGreaterEqual(len(data["tools"]), 7)
        tool_roles = {t["role"] for t in data["tools"]}
        self.assertTrue({"farmer", "fpo", "agronomist"}.issubset(tool_roles))

    def test_demo_farmer_seeded_and_login_returns_personalized_plots(self):
        resp = self.client.post(
            "/api/v1/auth/login-or-register",
            json={"phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"], "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["is_new_farmer"])
        self.assertTrue(len(data["token"]) >= 20)
        profile = data["profile"]
        self.assertEqual(profile["phone_masked"], "******" + os.environ["KHETSATHI_LEGACY_DEMO_PHONE"][-4:])
        self.assertGreaterEqual(len(profile["plots"]), 1)

        # Wrong PIN must fail with 401
        bad = self.client.post(
            "/api/v1/auth/login-or-register",
            json={"phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"], "pin": synthetic_pin("pin-7", 4)},
        )
        self.assertEqual(bad.status_code, 401)

    def test_new_farmer_onboarding_plots_and_saved_advisories_isolation(self):
        # Register Farmer A
        reg_a = self.client.post(
            "/api/v1/auth/login-or-register",
            json={
                "phone": synthetic_phone("account-3"),
                "pin": synthetic_pin("pin-4", 4),
                "full_name": "Sita Devi",
                "village": "Zamania",
                "district": "Ghazipur",
                "zone": "zone4",
                "preferred_language": "hi",
            },
        )
        self.assertEqual(reg_a.status_code, 200)
        a_data = reg_a.json()
        self.assertTrue(a_data["is_new_farmer"])
        token_a = a_data["token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}

        # Register Farmer B
        reg_b = self.client.post(
            "/api/v1/auth/login-or-register",
            json={
                "phone": synthetic_phone("account-15"),
                "pin": synthetic_pin("pin-6", 4),
                "full_name": "Mohan Lal",
                "district": "Karnal",
                "zone": "zone6",
            },
        )
        self.assertEqual(reg_b.status_code, 200)
        headers_b = {"Authorization": f"Bearer {reg_b.json()['token']}"}

        # Farmer A adds a personalized plot
        plot_resp = self.client.post(
            "/api/v1/farmers/me/plots",
            headers=headers_a,
            json={
                "plot_name": "Nadi Kinare Khet",
                "crop": "mustard",
                "area_ha": 0.75,
                "irrigation": "canal",
                "zone": "zone4",
                "district": "Ghazipur",
                "village": "Zamania",
                "lat": 25.4196,
                "lon": 83.5579,
                "soil": {
                    "n_kg_ha": 195.0,
                    "p_kg_ha": 12.0,
                    "k_kg_ha": 175.0,
                    "oc_pct": 0.42,
                    "ph": 7.4,
                    "zn_ppm": 0.52,
                },
            },
        )
        self.assertEqual(plot_resp.status_code, 200)
        created_plot = plot_resp.json()
        self.assertEqual(created_plot["crop"], "mustard")

        # Farmer A saves an advisory snapshot
        adv_resp = self.client.post(
            "/api/v1/farmers/me/advisories",
            headers=headers_a,
            json={
                "plot_id": created_plot["id"],
                "crop": "mustard",
                "area_ha": 0.75,
                "mode": "conventional",
                "summary": "0.75 ha Mustard plan",
                "dap_bags": 1.5,
                "urea_bags": 2.0,
                "mop_bags": 0.5,
            },
        )
        self.assertEqual(adv_resp.status_code, 200)

        # Farmer A sees their plot and advisory; Farmer B does NOT see Farmer A's plot
        me_a = self.client.get("/api/v1/farmers/me", headers=headers_a).json()
        me_b = self.client.get("/api/v1/farmers/me", headers=headers_b).json()
        self.assertTrue(any(p["plot_name"] == "Nadi Kinare Khet" for p in me_a["plots"]))
        self.assertFalse(any(p["plot_name"] == "Nadi Kinare Khet" for p in me_b["plots"]))

        # Farmer B cannot delete Farmer A's plot
        del_by_b = self.client.delete(f"/api/v1/farmers/me/plots/{created_plot['id']}", headers=headers_b)
        self.assertEqual(del_by_b.status_code, 404)

        # Farmer A deletes their own plot
        del_by_a = self.client.delete(f"/api/v1/farmers/me/plots/{created_plot['id']}", headers=headers_a)
        self.assertEqual(del_by_a.status_code, 200)

        # Logout invalidates token
        out = self.client.post("/api/v1/auth/logout", headers=headers_a)
        self.assertEqual(out.status_code, 200)
        after_out = self.client.get("/api/v1/farmers/me", headers=headers_a)
        self.assertEqual(after_out.status_code, 401)

    def test_invalid_phone_or_unauthenticated_access_rejected(self):
        bad_phone = self.client.post(
            "/api/v1/auth/login-or-register",
            json={"phone": "123", "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        )
        self.assertEqual(bad_phone.status_code, 422)

        unauth = self.client.get("/api/v1/farmers/me")
        self.assertEqual(unauth.status_code, 401)

    def test_explicit_login_and_register_modes_with_regional_language(self):
        # 1. Login on unregistered phone returns 404
        missing_login = self.client.post(
            "/api/v1/auth/login",
            json={"phone": synthetic_phone("account-10"), "pin": synthetic_pin("pin-4", 4)},
        )
        self.assertEqual(missing_login.status_code, 404)

        # 2. Register new account with Marathi preference works cleanly
        reg_resp = self.client.post(
            "/api/v1/auth/register",
            json={
                "phone": synthetic_phone("account-10"),
                "pin": synthetic_pin("pin-4", 4),
                "full_name": "Sunita Devi",
                "village": "Dildarnagar",
                "district": "Ghazipur",
                "preferred_language": "mr",
            },
        )
        self.assertEqual(reg_resp.status_code, 200)
        self.assertTrue(reg_resp.json()["is_new_farmer"])
        self.assertEqual(reg_resp.json()["profile"]["preferred_language"], "mr")

        # 3. Duplicate registration returns 409
        dup_reg = self.client.post(
            "/api/v1/auth/register",
            json={"phone": synthetic_phone("account-10"), "pin": synthetic_pin("pin-4", 4), "full_name": "Sunita Devi"},
        )
        self.assertEqual(dup_reg.status_code, 409)

        # 4. Login with valid credentials returns 200
        ok_login = self.client.post(
            "/api/v1/auth/login",
            json={"phone": synthetic_phone("account-10"), "pin": synthetic_pin("pin-4", 4)},
        )
        self.assertEqual(ok_login.status_code, 200)
        self.assertFalse(ok_login.json()["is_new_farmer"])

    def test_frontend_login_first_and_hub_diversion_contracts(self):
        root = Path(__file__).resolve().parent.parent
        index_html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
        for marker in [
            'id="farmer-auth-modal"',
            'id="auth-guest-panel"',
            'id="auth-logged-in-panel"',
            'id="profile-plots-list"',
            'id="btn-profile-switch-account"',
            'id="btn-profile-logout"',
            'id="auth-tab-login"',
            'id="auth-tab-register"',
            'id="auth-mascot-svg"',
            'id="hero-mascot-svg"',
            "glass-panel",
            'id="farmer-personal-bar"',
            'id="ecosystem-hub-router"',
            'id="hub-back-bar"',
            "function setFarmerSubView(",
            "async function initFarmerAuth()",
            "/api/v1/auth/login",
            "/api/v1/auth/register",
            "/api/v1/farmers/me/plots",
            "/api/v1/farmers/me/advisories",
        ]:
            self.assertIn(marker, index_html, f"Missing UI contract marker: {marker}")

        future_html = (root / "frontend" / "future.html").read_text(encoding="utf-8")
        self.assertIn('href="/"', future_html)
        self.assertNotIn('href="/portal"', future_html)
        self.assertNotIn('href="/portal"', index_html)


if __name__ == "__main__":
    unittest.main()
