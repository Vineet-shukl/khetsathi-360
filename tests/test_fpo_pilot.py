"""
tests/test_fpo_pilot.py — TDD Suite for FPO Cluster Pilot & Seasonal Outcome Tracking.

Covers:
  1. FPO coordinator registration secret gate & cluster-scoped RBAC
  2. Unified Plot Locker + FPO Cluster Ledger onboarding & cross-store compensating rollback
  3. Fertilizer bag savings ledger (habitual vs recommended vs actual + INR savings)
  4. Weather-alert compliance tracking & Plot Locker action auto-sync
  5. Harvest ROI across mandi / organic (PKVY) / fpo_pool / local_trader + >=30% decision-change gate
  6. Anonymized CSV (UTF-8 BOM) & JSON cohort exports
  7. Dual-engine SQLite/PostgreSQL DDL translation & frontend contract markers
"""

import json
import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from synthetic_test_data import synthetic_phone, synthetic_pin, synthetic_secret


class TestFPOClusterPilotAndOutcomeTracking(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.farmer_db = Path(self.tmpdir.name) / "test_pilot_farmers.db"
        self.fpo_db = Path(self.tmpdir.name) / "test_pilot_fpo.db"

        self.prev_env = {
            k: os.environ.get(k) for k in ("KHETSATHI_FARMER_DB", "KHETSATHI_FPO_DB", "KHETSATHI_FPO_ONBOARD_SECRET")
        }
        os.environ["KHETSATHI_FARMER_DB"] = str(self.farmer_db)
        os.environ["KHETSATHI_FPO_DB"] = str(self.fpo_db)
        os.environ["KHETSATHI_FPO_ONBOARD_SECRET"] = synthetic_secret("fpo-pilot-invite")

        from app.api import app
        from app.launch_hardening import GLOBAL_RATE_LIMITER

        GLOBAL_RATE_LIMITER.reset()
        self.client = TestClient(app)

    def tearDown(self):
        for k, val in self.prev_env.items():
            if val is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = val
        self.tmpdir.cleanup()

    def _register_coordinator(self, phone: str = synthetic_phone("account-4"), name: str = "Anjali Sakhi") -> dict:
        res = self.client.post(
            "/api/v1/auth/fpo/register",
            json={
                "phone": phone,
                "pin": synthetic_pin("pin-5", 4),
                "full_name": name,
                "village": "Zamania",
                "district": "Ghazipur",
                "zone": "zone4",
                "preferred_language": "hi",
                "invite_code": synthetic_secret("fpo-pilot-invite"),
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def _create_cluster(self, token: str, code: str = "ghazipur-z4-rabi", target_size: int = 10) -> dict:
        res = self.client.post(
            "/api/v1/fpo/clusters",
            headers={"Authorization": f"Bearer {token}"},
            json={
                "cluster_code": code,
                "cluster_name": "Ghazipur Zone 4 Rabi Pilot",
                "district": "Ghazipur",
                "state": "Uttar Pradesh",
                "zone": "zone4",
                "season_name": "Rabi",
                "target_cohort_size": target_size,
                "target_changed_decision_pct": 30.0,
            },
        )
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_fpo_coordinator_registration_and_rbac(self):
        # 1. Invalid invite secret rejected
        bad = self.client.post(
            "/api/v1/auth/fpo/register",
            json={
                "phone": synthetic_phone("account-4"),
                "pin": synthetic_pin("pin-5", 4),
                "full_name": "Bad Actor",
                "district": "Ghazipur",
                "invite_code": synthetic_secret("wrong-invite"),
            },
        )
        self.assertEqual(bad.status_code, 403)

        # 2. Missing server secret fails closed
        with patch.dict(os.environ, {"KHETSATHI_FPO_ONBOARD_SECRET": ""}):
            closed = self.client.post(
                "/api/v1/auth/fpo/register",
                json={
                    "phone": synthetic_phone("account-4"),
                    "pin": synthetic_pin("pin-5", 4),
                    "full_name": "No Secret",
                    "district": "Ghazipur",
                    "invite_code": synthetic_secret("fpo-pilot-invite"),
                },
            )
            self.assertEqual(closed.status_code, 403)

        # 3. Valid coordinator registration
        coord_a = self._register_coordinator(synthetic_phone("account-4"), "Anjali Sakhi")
        self.assertEqual(coord_a["profile"]["role"], "fpo")
        cluster_a = self._create_cluster(coord_a["token"], code="ghazipur-a")

        # 4. Standard farmer token cannot create clusters or read cluster KPIs
        farmer = self.client.post(
            "/api/v1/auth/login",
            json={"phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"], "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        ).json()
        f_headers = {"Authorization": f"Bearer {farmer['token']}"}
        self.assertEqual(
            self.client.post(
                "/api/v1/fpo/clusters",
                headers=f_headers,
                json={
                    "cluster_code": "hack-cluster",
                    "cluster_name": "Hack",
                    "district": "Ghazipur",
                    "state": "UP",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(f"/api/v1/fpo/clusters/{cluster_a['id']}/pilot-kpis", headers=f_headers).status_code,
            403,
        )

        # 5. Another FPO coordinator cannot access Cluster A without assignment
        coord_b = self._register_coordinator(synthetic_phone("account-5"), "Other Coord")
        self.assertEqual(
            self.client.get(
                f"/api/v1/fpo/clusters/{cluster_a['id']}/enrollments",
                headers={"Authorization": f"Bearer {coord_b['token']}"},
            ).status_code,
            403,
        )

    def test_unified_pilot_onboarding_and_cross_store_rollback(self):
        coord = self._register_coordinator()
        headers = {"Authorization": f"Bearer {coord['token']}"}
        cluster = self._create_cluster(coord["token"])
        sowing = (date.today() - timedelta(days=20)).isoformat()

        # Onboard a brand-new farmer into Plot Locker + FPO Ledger
        onboard_res = self.client.post(
            f"/api/v1/fpo/clusters/{cluster['id']}/enrollments",
            headers=headers,
            json={
                "phone": synthetic_phone("account-6"),
                "temporary_pin": synthetic_pin("pin-4", 4),
                "full_name": "Sita Devi",
                "village": "Karanda",
                "district": "Ghazipur",
                "zone": "zone4",
                "preferred_language": "hi",
                "plot_name": "Karanda Gehu Plot",
                "crop": "wheat",
                "area_ha": 1.2,
                "irrigation": "tubewell",
                "sowing_date": sowing,
                "season_name": "Rabi",
                "land_strata": "1_to_2_ha",
                "soil_source": "verified_shc",
                "habitual_urea_bags": 4.0,
                "habitual_dap_bags": 2.0,
                "habitual_mop_bags": 0.5,
                "baseline_source": "dealer",
            },
        )
        self.assertEqual(onboard_res.status_code, 200, onboard_res.text)
        enr = onboard_res.json()
        self.assertTrue(enr["is_new_farmer_account"])
        self.assertEqual(enr["research_code"], "F01")
        self.assertEqual(enr["phone_masked"], "******" + synthetic_phone("account-6")[-4:])
        self.assertNotIn(synthetic_phone("account-6"), json.dumps(enr))
        self.assertIsNotNone(enr["fpo_record_id"])

        # Farmer can immediately log into Plot Locker with temporary PIN
        f_login = self.client.post(
            "/api/v1/auth/login", json={"phone": synthetic_phone("account-6"), "pin": synthetic_pin("pin-4", 4)}
        )
        self.assertEqual(f_login.status_code, 200)
        f_data = f_login.json()
        f_headers = {"Authorization": f"Bearer {f_data['token']}"}
        self.assertEqual(len(f_data["profile"]["plots"]), 1)

        # Plot season report exposes pilot enrollment & initial fertilizer ledger
        with patch("app.weather_service.httpx.get", side_effect=OSError("offline test")):
            season = self.client.get(
                f"/api/v1/farmers/me/plots/{enr['plot_id']}/season-weather?lang=en",
                headers=f_headers,
            )
        self.assertEqual(season.status_code, 200)
        s_json = season.json()
        self.assertIsNotNone(s_json["pilot_enrollment"])
        self.assertEqual(s_json["pilot_enrollment"]["id"], enr["id"])
        self.assertIsNotNone(s_json["fertilizer_ledger"])

        # Onboarding existing demo farmer preserves PIN & creates second pilot enrollment
        existing_res = self.client.post(
            f"/api/v1/fpo/clusters/{cluster['id']}/enrollments",
            headers=headers,
            json={
                "phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"],
                "temporary_pin": synthetic_pin("pin-7", 4),
                "full_name": "Rameshwar Prasad",
                "village": "Zamania",
                "district": "Ghazipur",
                "zone": "zone4",
                "crop": "mustard",
                "area_ha": 0.8,
                "sowing_date": sowing,
                "season_name": "Rabi",
            },
        )
        self.assertEqual(existing_res.status_code, 200, existing_res.text)
        self.assertFalse(existing_res.json()["is_new_farmer_account"])
        self.assertEqual(existing_res.json()["research_code"], "F02")
        # Original demo PIN 1234 still works
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/login",
                json={
                    "phone": os.environ["KHETSATHI_LEGACY_DEMO_PHONE"],
                    "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"],
                },
            ).status_code,
            200,
        )

        # Simulate FPORecordsStore failure -> compensating rollback deletes new farmer account
        from app.api import _get_farmer_store, _get_fpo_store

        with patch.object(_get_fpo_store(), "create_pilot_enrollment", side_effect=RuntimeError("db write error")):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    f"/api/v1/fpo/clusters/{cluster['id']}/enrollments",
                    headers=headers,
                    json={
                        "phone": synthetic_phone("account-11"),
                        "temporary_pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"],
                        "full_name": "Rollback Farmer",
                        "village": "Saidpur",
                        "district": "Ghazipur",
                        "crop": "wheat",
                        "area_ha": 1.0,
                    },
                )
        # Rolled-back phone must NOT remain in FarmerAuthStore
        self.assertIsNone(_get_farmer_store().get_profile_by_phone(synthetic_phone("account-11")))

    def test_fertilizer_bag_ledger_savings_and_overuse(self):
        coord = self._register_coordinator()
        headers = {"Authorization": f"Bearer {coord['token']}"}
        cluster = self._create_cluster(coord["token"])
        enr = self.client.post(
            f"/api/v1/fpo/clusters/{cluster['id']}/enrollments",
            headers=headers,
            json={
                "phone": synthetic_phone("account-12"),
                "full_name": "Kamla Devi",
                "village": "Saidpur",
                "district": "Ghazipur",
                "crop": "wheat",
                "area_ha": 1.0,
            },
        ).json()

        # Savings case: habitual (4 Urea, 2 DAP, 1 MOP) -> actual (2.5 Urea, 1.5 DAP, 0.5 MOP)
        put_res = self.client.put(
            f"/api/v1/fpo/enrollments/{enr['id']}/fertilizer-ledger",
            headers=headers,
            json={
                "habitual_dap_bags": 2.0,
                "habitual_urea_bags": 4.0,
                "habitual_mop_bags": 1.0,
                "actual_dap_bags": 1.5,
                "actual_urea_bags": 2.5,
                "actual_mop_bags": 0.5,
                "baseline_source": "dealer",
                "notes": "Followed STCR split",
            },
        )
        self.assertEqual(put_res.status_code, 200, put_res.text)
        led = put_res.json()
        self.assertGreater(led["recommended_urea_bags"], 0.0)
        self.assertEqual(led["dap_bags_saved"], 0.5)
        self.assertEqual(led["urea_bags_saved"], 1.5)
        self.assertEqual(led["mop_bags_saved"], 0.5)
        self.assertEqual(led["total_bags_saved"], 2.5)
        expected_inr = round(0.5 * 1350.0 + 1.5 * 266.5 + 0.5 * 1700.0, 2)
        self.assertEqual(led["total_inr_saved"], expected_inr)

        # Over-application case preserves negative savings (no silent clamping)
        over_res = self.client.put(
            f"/api/v1/fpo/enrollments/{enr['id']}/fertilizer-ledger",
            headers=headers,
            json={
                "habitual_dap_bags": 1.0,
                "habitual_urea_bags": 2.0,
                "habitual_mop_bags": 0.0,
                "actual_dap_bags": 2.0,
                "actual_urea_bags": 3.0,
                "actual_mop_bags": 0.0,
            },
        )
        self.assertEqual(over_res.status_code, 200)
        self.assertEqual(over_res.json()["total_bags_saved"], -2.0)
        self.assertLess(over_res.json()["total_inr_saved"], 0.0)

    def test_weather_alert_compliance_and_action_sync(self):
        coord = self._register_coordinator()
        headers = {"Authorization": f"Bearer {coord['token']}"}
        cluster = self._create_cluster(coord["token"])
        enr = self.client.post(
            f"/api/v1/fpo/clusters/{cluster['id']}/enrollments",
            headers=headers,
            json={
                "phone": synthetic_phone("account-13"),
                "temporary_pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"],
                "full_name": "Mohan Yadav",
                "village": "Zamania",
                "district": "Ghazipur",
                "crop": "wheat",
                "area_ha": 1.0,
            },
        ).json()

        today_str = date.today().isoformat()
        yesterday_str = (date.today() - timedelta(days=1)).isoformat()

        # Log 1 skipped (later updated to complied), 1 partial, 1 skipped -> weighted 50.0%
        self.client.post(
            f"/api/v1/fpo/enrollments/{enr['id']}/alert-compliance",
            headers=headers,
            json={"alert_code": "urea_rain_hold", "alert_date": today_str, "compliance_status": "skipped"},
        )
        # Upsert same alert_code + alert_date -> updates to complied without duplicate
        self.client.post(
            f"/api/v1/fpo/enrollments/{enr['id']}/alert-compliance",
            headers=headers,
            json={"alert_code": "urea_rain_hold", "alert_date": today_str, "compliance_status": "complied"},
        )
        self.client.post(
            f"/api/v1/fpo/enrollments/{enr['id']}/alert-compliance",
            headers=headers,
            json={"alert_code": "heat_stress_spray", "alert_date": today_str, "compliance_status": "partial"},
        )
        self.client.post(
            f"/api/v1/fpo/enrollments/{enr['id']}/alert-compliance",
            headers=headers,
            json={"alert_code": "frost_protection", "alert_date": yesterday_str, "compliance_status": "skipped"},
        )

        kpis = self.client.get(f"/api/v1/fpo/clusters/{cluster['id']}/pilot-kpis", headers=headers).json()
        self.assertEqual(kpis["alerts_logged_count"], 3)
        self.assertEqual(kpis["alerts_complied_count"], 1)
        self.assertEqual(kpis["alerts_partial_count"], 1)
        self.assertEqual(kpis["alerts_skipped_count"], 1)
        self.assertEqual(kpis["weather_alert_compliance_pct"], 50.0)

        # Farmer action log for 'hold_irrigation_rain' auto-syncs complied compliance record
        f_tok = self.client.post(
            "/api/v1/auth/login",
            json={"phone": synthetic_phone("account-13"), "pin": os.environ["KHETSATHI_LEGACY_DEMO_PIN"]},
        ).json()["token"]
        act_res = self.client.post(
            f"/api/v1/farmers/me/plots/{enr['plot_id']}/actions",
            headers={"Authorization": f"Bearer {f_tok}"},
            json={
                "action_code": "hold_irrigation_rain",
                "action_title": "Hold Irrigation — Recent Rain Sufficient",
                "quantity_text": "0 mm",
                "notes": "Followed rain alert",
            },
        )
        self.assertEqual(act_res.status_code, 200)
        comp_list = self.client.get(
            f"/api/v1/fpo/enrollments/{enr['id']}/alert-compliance",
            headers=headers,
        ).json()
        self.assertTrue(
            any(c["alert_code"] == "hold_irrigation_rain" and c["compliance_status"] == "complied" for c in comp_list)
        )

    def test_harvest_roi_changed_decisions_30pct_gate_and_export(self):
        coord = self._register_coordinator()
        headers = {"Authorization": f"Bearer {coord['token']}"}
        cluster = self._create_cluster(coord["token"], target_size=10)
        harvest_dt = date.today().isoformat()

        enrollments = []
        for idx in range(10):
            enr = self.client.post(
                f"/api/v1/fpo/clusters/{cluster['id']}/enrollments",
                headers=headers,
                json={
                    "phone": synthetic_phone(f"batch-{idx}"),
                    "full_name": f"Pilot Farmer {idx + 1}",
                    "village": "Zamania",
                    "district": "Ghazipur",
                    "crop": "wheat",
                    "area_ha": 1.0,
                    "habitual_urea_bags": 4.0,
                    "habitual_dap_bags": 2.0,
                },
            ).json()
            enrollments.append(enr)

            # 7/10 accurate 2-week dose recall
            self.client.patch(
                f"/api/v1/fpo/enrollments/{enr['id']}/recall",
                headers=headers,
                json={"dose_recall_accurate": idx < 7, "dose_recall_notes": "2-week check"},
            )

            # Channels: organic (with PKVY), mandi, fpo_pool, local_trader, and 0 q crop failure
            if idx == 0:
                channel, yield_q, price, cost, pkvy = "organic", 36.0, 3200.0, 26000.0, 10000.0
            elif idx == 1:
                channel, yield_q, price, cost, pkvy = "fpo_pool", 42.0, 2650.0, 29000.0, 0.0
            elif idx == 9:
                channel, yield_q, price, cost, pkvy = "local_trader", 0.0, 2100.0, 25000.0, 0.0
            else:
                channel, yield_q, price, cost, pkvy = "mandi", 38.0, 2400.0, 30000.0, 0.0

            out_res = self.client.put(
                f"/api/v1/fpo/enrollments/{enr['id']}/outcome",
                headers=headers,
                json={
                    "actual_yield_q": yield_q,
                    "sale_channel": channel,
                    "sale_price_inr_per_q": price,
                    "actual_input_cost_inr": cost,
                    "pkvy_subsidy_inr": pkvy,
                    "changed_input_decision": idx < 2,  # 2/10 = 20% initially
                    "decision_tags": ["reduced_dap", "held_urea_on_rain"] if idx < 2 else [],
                    "harvest_date": harvest_dt,
                },
            )
            self.assertEqual(out_res.status_code, 200, out_res.text)

        kpis_20 = self.client.get(f"/api/v1/fpo/clusters/{cluster['id']}/pilot-kpis", headers=headers).json()
        self.assertEqual(kpis_20["enrolled_farmers_count"], 10)
        self.assertEqual(kpis_20["outcomes_recorded_count"], 10)
        self.assertEqual(kpis_20["changed_input_decision_pct"], 20.0)
        self.assertFalse(kpis_20["target_changed_decision_met"])
        self.assertEqual(kpis_20["dose_recall_accurate_pct"], 70.0)
        self.assertGreaterEqual(len(kpis_20["channel_breakdown"]), 3)

        # Flip 3rd farmer to changed_input_decision=True -> 3/10 = 30.0% -> Target Met!
        self.client.put(
            f"/api/v1/fpo/enrollments/{enrollments[2]['id']}/outcome",
            headers=headers,
            json={
                "actual_yield_q": 40.0,
                "sale_channel": "mandi",
                "sale_price_inr_per_q": 2450.0,
                "actual_input_cost_inr": 28500.0,
                "pkvy_subsidy_inr": 0.0,
                "changed_input_decision": True,
                "decision_tags": ["split_urea_on_time"],
                "harvest_date": harvest_dt,
            },
        )
        kpis_30 = self.client.get(f"/api/v1/fpo/clusters/{cluster['id']}/pilot-kpis", headers=headers).json()
        self.assertEqual(kpis_30["changed_input_decision_pct"], 30.0)
        self.assertTrue(kpis_30["target_changed_decision_met"])

        # Anonymized CSV export strips farmer names and raw phones
        csv_res = self.client.get(
            f"/api/v1/fpo/clusters/{cluster['id']}/pilot-export?format=csv&anonymize=true",
            headers=headers,
        )
        self.assertEqual(csv_res.status_code, 200)
        self.assertTrue(csv_res.text.startswith("\ufeff"))
        self.assertIn("F01", csv_res.text)
        self.assertNotIn("Pilot Farmer 1", csv_res.text)
        for idx in range(10):
            self.assertNotIn(synthetic_phone(f"batch-{idx}"), csv_res.text)

        # JSON export contains KPIs + anonymized records
        json_res = self.client.get(
            f"/api/v1/fpo/clusters/{cluster['id']}/pilot-export?format=json&anonymize=true",
            headers=headers,
        )
        self.assertEqual(json_res.status_code, 200)
        exp_payload = json_res.json()
        self.assertEqual(exp_payload["kpis"]["changed_input_decision_pct"], 30.0)
        self.assertEqual(len(exp_payload["records"]), 10)
        self.assertEqual(exp_payload["records"][0]["farmer_display"], "F01")

    def test_postgres_ddl_and_frontend_pilot_contracts(self):
        from app.db import translate_qmarks_to_pg
        from app.fpo_records_service import _FPORECORDS_SQLITE_DDL, _build_postgres_ddl

        pg_ddl = _build_postgres_ddl(_FPORECORDS_SQLITE_DDL)
        self.assertNotIn("AUTOINCREMENT", pg_ddl)
        self.assertNotIn(" REAL", pg_ddl)
        self.assertIn("BIGSERIAL PRIMARY KEY", pg_ddl)
        self.assertIn("DOUBLE PRECISION", pg_ddl)
        self.assertIn("cluster_id BIGINT", pg_ddl)
        self.assertIn("enrollment_id BIGINT", pg_ddl)
        self.assertEqual(
            translate_qmarks_to_pg("SELECT * FROM pilot_enrollments WHERE cluster_id = ? AND season_name = ?"),
            "SELECT * FROM pilot_enrollments WHERE cluster_id = %s AND season_name = %s",
        )

        root = Path(__file__).resolve().parent.parent
        html = (root / "frontend" / "index.html").read_text(encoding="utf-8")
        fpo_html = (root / "frontend" / "fpo.html").read_text(encoding="utf-8")
        fpo_js = (root / "frontend" / "fpo-console.js").read_text(encoding="utf-8")
        fpo_bundle = fpo_html + "\n" + fpo_js
        for marker in [
            'id="season-baseline-card"',
            'id="season-harvest-card"',
            "khetsathi_offline_sync_queue",
        ]:
            self.assertIn(marker, html, f"Missing farmer pilot marker: {marker}")

        for marker in [
            'id="fpo-pilot-scorecard"',
            'id="pilot-decision-gauge-bar"',
            'id="fpo-cluster-select"',
            'id="btn-fpo-coord-auth"',
            'id="btn-fpo-export-csv"',
            "khetsathi_offline_sync_queue",
            "/api/v1/fpo/clusters/",
        ]:
            self.assertIn(marker, fpo_bundle, f"Missing FPO coordinator marker: {marker}")

        sw_js = (root / "frontend" / "sw.js").read_text(encoding="utf-8")
        self.assertIn("/api/v1/fpo/clusters/", sw_js)
        self.assertIn("/api/v1/fpo/enrollments/", sw_js)
