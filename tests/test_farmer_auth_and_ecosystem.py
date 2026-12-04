"""
tests/test_farmer_auth_and_ecosystem.py — TDD tests for Farmer Login-First Auth,
Personalized Plot Profiles, Saved Advisories & Ecosystem Role Classification.
"""

import os
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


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

    def test_ecosystem_directory_classifies_all_four_personas(self):
        resp = self.client.get("/api/v1/ecosystem/directory")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        role_ids = {p["id"] for p in data["personas"]}
        self.assertEqual(role_ids, {"farmer", "fpo", "agronomist", "investor"})
        self.assertGreaterEqual(len(data["tools"]), 8)
        tool_roles = {t["role"] for t in data["tools"]}
        self.assertTrue({"farmer", "fpo", "agronomist", "investor"}.issubset(tool_roles))

    def test_demo_farmer_seeded_and_login_returns_personalized_plots(self):
        resp = self.client.post(
            "/api/v1/auth/login-or-register",
            json={"phone": "9876543210", "pin": "1234"},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertFalse(data["is_new_farmer"])
        self.assertTrue(len(data["token"]) >= 20)
        profile = data["profile"]
        self.assertEqual(profile["phone_masked"], "******3210")
        self.assertGreaterEqual(len(profile["plots"]), 1)

        # Wrong PIN must fail with 401
        bad = self.client.post(
            "/api/v1/auth/login-or-register",
            json={"phone": "9876543210", "pin": "9999"},
        )
        self.assertEqual(bad.status_code, 401)

    def test_new_farmer_onboarding_plots_and_saved_advisories_isolation(self):
        # Register Farmer A
        reg_a = self.client.post(
            "/api/v1/auth/login-or-register",
            json={
                "phone": "9123456789",
                "pin": "4321",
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
                "phone": "9988776655",
                "pin": "5678",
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
            json={"phone": "123", "pin": "1234"},
        )
        self.assertEqual(bad_phone.status_code, 422)

        unauth = self.client.get("/api/v1/farmers/me")
        self.assertEqual(unauth.status_code, 401)

    def test_frontend_login_first_and_hub_diversion_contracts(self):
        root = Path(__file__).resolve().parent.parent
        index_html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
        for marker in [
            'id="farmer-auth-modal"',
            'id="farmer-personal-bar"',
            'id="ecosystem-hub-router"',
            'id="hub-back-bar"',
            "function setFarmerSubView(",
            "async function initFarmerAuth()",
            "/api/v1/auth/login-or-register",
            "/api/v1/farmers/me/plots",
            "/api/v1/farmers/me/advisories",
        ]:
            self.assertIn(marker, index_html, f"Missing UI contract marker: {marker}")

        future_html = (root / "frontend" / "future.html").read_text(encoding="utf-8")
        portal_html = (root / "frontend" / "portal.html").read_text(encoding="utf-8")
        self.assertIn('href="/"', future_html)
        self.assertIn('href="/"', portal_html)


if __name__ == "__main__":
    unittest.main()
