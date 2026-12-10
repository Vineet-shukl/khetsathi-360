"""
app/pilot_service.py — Cross-Store Orchestration for FPO Cluster Pilot & Seasonal Outcome Tracking.

Coordinates:
  1. Coordinator-assisted onboarding across FarmerAuthStore (Plot Locker) and FPORecordsStore
     with compensating rollback on cross-store write failures.
  2. Fertilizer bag savings ledger against ICAR STCR recommended bags and subsidized MRPs.
  3. Weather-alert compliance tracking and Plot Locker action auto-sync.
  4. Harvest/Mandi/Organic ROI computation, changed-input-decision tracking (>= 30% target),
     2-week dose recall auditing (>= 60% target), and anonymized cohort CSV/JSON exports.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any

from app.baseline_engine import ZONES, compute_baseline_npk_ha, convert_to_bags, resolve_soil
from app.contracts import (
    AdvisoryRequest,
    ChannelROIBreakdown,
    ClusterPilotKPIResponse,
    FarmerPlotCreate,
    FarmerProfile,
    FertilizerBagLedgerRecord,
    FertilizerBagLedgerUpsert,
    PilotEnrollmentRecord,
    PilotFarmerOnboardRequest,
    SeasonOutcomeRecord,
    SeasonOutcomeUpsert,
    WeatherAlertComplianceCreate,
    WeatherAlertComplianceRecord,
)
from app.farmer_auth_service import FarmerAuthStore
from app.fpo_records_service import FPORecordsStore
from app.yield_model import TYPICAL_YIELDS, YieldModel

# Official subsidized Indian MRP per bag (₹)
DAP_MRP_INR = 1350.0  # 50 kg bag
UREA_MRP_INR = 266.5  # 45 kg bag
MOP_MRP_INR = 1700.0  # 50 kg bag

ALERT_ACTION_CODES = {
    "hold_irrigation_rain",
    "urea_split_1",
    "urea_split_2",
    "urea_rain_hold",
    "heat_stress_spray",
    "frost_protection",
    "humidity_fungal_scout",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _resolve_soil_dict(zone: str, soil_input: Any) -> dict[str, float]:
    base = ZONES.get(zone, ZONES["zone4"])["baseline_soil"]
    if soil_input is None:
        return dict(base)
    return {
        "n": float(soil_input.n_kg_ha) if soil_input.n_kg_ha is not None else float(base["n"]),
        "p": float(soil_input.p_kg_ha) if soil_input.p_kg_ha is not None else float(base["p"]),
        "k": float(soil_input.k_kg_ha) if soil_input.k_kg_ha is not None else float(base["k"]),
        "oc": float(soil_input.oc_pct) if soil_input.oc_pct is not None else float(base["oc"]),
        "ph": float(soil_input.ph) if soil_input.ph is not None else float(base["ph"]),
        "zn": float(soil_input.zn_ppm) if soil_input.zn_ppm is not None else float(base["zn"]),
    }


class PilotService:
    """Stateless per-request orchestrator across FarmerAuthStore and FPORecordsStore."""

    def __init__(self, farmer_store: FarmerAuthStore, fpo_store: FPORecordsStore):
        self.farmer_store = farmer_store
        self.fpo_store = fpo_store

    def onboard_pilot_farmer(
        self,
        cluster_id: int,
        coordinator: FarmerProfile,
        req: PilotFarmerOnboardRequest,
    ) -> PilotEnrollmentRecord:
        cluster = self.fpo_store.get_cluster(cluster_id)
        if cluster is None:
            raise LookupError("FPO cluster not found.")

        plot_req = FarmerPlotCreate(
            plot_name=req.plot_name,
            crop=req.crop,
            area_ha=req.area_ha,
            irrigation=req.irrigation,
            zone=req.zone,
            district=req.district,
            village=req.village,
            lat=req.lat,
            lon=req.lon,
            soil=req.soil,
            sowing_date=req.sowing_date,
            season_name=req.season_name,
        )
        farmer, plot, created_farmer, created_plot_id = self.farmer_store.ensure_farmer_and_plot(
            phone=req.phone,
            temporary_pin=req.temporary_pin,
            full_name=req.full_name,
            village=req.village,
            district=req.district,
            zone=req.zone,
            preferred_language=req.preferred_language,
            plot_req=plot_req,
            primary_cluster_id=cluster_id,
        )

        try:
            soil_dict = _resolve_soil_dict(req.zone, req.soil)
            fpo_record_id = self.fpo_store.create_linked_farmer_record(
                cluster_id=cluster_id,
                farmer_id=farmer.id,
                plot_id=plot.id,
                farmer_name=req.full_name,
                phone_masked=farmer.phone_masked,
                village=req.village,
                district=req.district,
                zone=req.zone,
                crop=req.crop,
                area_ha=req.area_ha,
                season_name=req.season_name,
                soil_vals=soil_dict,
                soil_source=req.soil_source,
            )
            enrollment = self.fpo_store.create_pilot_enrollment(
                cluster_id=cluster_id,
                farmer_id=farmer.id,
                plot_id=plot.id,
                fpo_record_id=fpo_record_id,
                season_name=req.season_name,
                farmer_name=req.full_name,
                phone_masked=farmer.phone_masked,
                village=req.village,
                district=req.district,
                zone=req.zone,
                crop=req.crop,
                area_ha=req.area_ha,
                land_strata=req.land_strata,
                sowing_date=req.sowing_date,
                onboarded_by_farmer_id=coordinator.id,
                is_new_account=created_farmer,
            )
            if (
                req.habitual_dap_bags is not None
                or req.habitual_urea_bags is not None
                or req.habitual_mop_bags is not None
            ):
                rec_dap, rec_urea, rec_mop, _ = self._compute_recommended_bags(enrollment)
                self.upsert_fertilizer_ledger(
                    enrollment.id,
                    coordinator.id,
                    FertilizerBagLedgerUpsert(
                        habitual_dap_bags=req.habitual_dap_bags if req.habitual_dap_bags is not None else rec_dap,
                        habitual_urea_bags=req.habitual_urea_bags if req.habitual_urea_bags is not None else rec_urea,
                        habitual_mop_bags=req.habitual_mop_bags if req.habitual_mop_bags is not None else rec_mop,
                        actual_dap_bags=rec_dap,
                        actual_urea_bags=rec_urea,
                        actual_mop_bags=rec_mop,
                        recommended_dap_bags=rec_dap,
                        recommended_urea_bags=rec_urea,
                        recommended_mop_bags=rec_mop,
                        baseline_source=req.baseline_source,
                        notes="Initial onboarding baseline",
                    ),
                )
            return enrollment
        except Exception:
            # Compensating rollback on FarmerAuthStore if FPORecordsStore failed
            if created_farmer:
                self.farmer_store.delete_farmer_by_id(farmer.id)
            elif created_plot_id is not None:
                self.farmer_store.delete_plot(farmer.id, created_plot_id)
            raise

    def _compute_recommended_bags(self, enrollment: PilotEnrollmentRecord) -> tuple[float, float, float, str]:
        advisories = self.farmer_store.list_advisories(enrollment.farmer_id, limit=20)
        matched = next((a for a in advisories if a.plot_id == enrollment.plot_id), None)
        if matched is not None:
            return (
                round(matched.dap_bags, 2),
                round(matched.urea_bags, 2),
                round(matched.mop_bags, 2),
                "saved_advisory",
            )

        plot = self.farmer_store.get_plot(enrollment.farmer_id, enrollment.plot_id)
        adv_req = AdvisoryRequest(
            zone=enrollment.zone,
            crop=enrollment.crop,
            area_ha=max(0.1, min(100.0, float(enrollment.area_ha))),
            irrigation=plot.irrigation if plot else "tubewell",
            soil=plot.soil if plot else None,
            language="en",
        )
        resolved_soil, _ = resolve_soil(adv_req)
        n_ha, p_ha, k_ha = compute_baseline_npk_ha(adv_req, resolved_soil)
        plan = convert_to_bags(n_ha * adv_req.area_ha, p_ha * adv_req.area_ha, k_ha * adv_req.area_ha)
        return (
            round(plan.dap_bags_50kg, 2),
            round(plan.urea_bags_45kg, 2),
            round(plan.mop_bags_50kg, 2),
            "baseline_stcr",
        )

    def upsert_fertilizer_ledger(
        self,
        enrollment_id: int,
        actor_id: int,
        req: FertilizerBagLedgerUpsert,
    ) -> FertilizerBagLedgerRecord:
        enrollment = self.fpo_store.get_enrollment(enrollment_id)
        if enrollment is None:
            raise LookupError("Pilot enrollment not found.")

        auto_dap, auto_urea, auto_mop, rec_source = self._compute_recommended_bags(enrollment)
        rec_dap = round(req.recommended_dap_bags, 2) if req.recommended_dap_bags is not None else auto_dap
        rec_urea = round(req.recommended_urea_bags, 2) if req.recommended_urea_bags is not None else auto_urea
        rec_mop = round(req.recommended_mop_bags, 2) if req.recommended_mop_bags is not None else auto_mop

        dap_saved = round(req.habitual_dap_bags - req.actual_dap_bags, 2)
        urea_saved = round(req.habitual_urea_bags - req.actual_urea_bags, 2)
        mop_saved = round(req.habitual_mop_bags - req.actual_mop_bags, 2)
        total_saved = round(dap_saved + urea_saved + mop_saved, 2)
        inr_saved = round(dap_saved * DAP_MRP_INR + urea_saved * UREA_MRP_INR + mop_saved * MOP_MRP_INR, 2)

        return self.fpo_store.upsert_bag_ledger(
            enrollment_id=enrollment_id,
            cluster_id=enrollment.cluster_id,
            area_ha=enrollment.area_ha,
            baseline_source=req.baseline_source,
            habitual_dap_bags=round(req.habitual_dap_bags, 2),
            habitual_urea_bags=round(req.habitual_urea_bags, 2),
            habitual_mop_bags=round(req.habitual_mop_bags, 2),
            recommended_dap_bags=rec_dap,
            recommended_urea_bags=rec_urea,
            recommended_mop_bags=rec_mop,
            actual_dap_bags=round(req.actual_dap_bags, 2),
            actual_urea_bags=round(req.actual_urea_bags, 2),
            actual_mop_bags=round(req.actual_mop_bags, 2),
            dap_bags_saved=dap_saved,
            urea_bags_saved=urea_saved,
            mop_bags_saved=mop_saved,
            total_bags_saved=total_saved,
            total_inr_saved=inr_saved,
            recommendation_source=rec_source,
            notes=req.notes,
            recorded_by_farmer_id=actor_id,
        )

    def record_alert_compliance(
        self,
        enrollment_id: int,
        actor_id: int,
        req: WeatherAlertComplianceCreate,
    ) -> WeatherAlertComplianceRecord:
        enrollment = self.fpo_store.get_enrollment(enrollment_id)
        if enrollment is None:
            raise LookupError("Pilot enrollment not found.")
        return self.fpo_store.upsert_alert_compliance(
            enrollment_id=enrollment_id,
            cluster_id=enrollment.cluster_id,
            plot_id=enrollment.plot_id,
            alert_code=req.alert_code,
            alert_date=req.alert_date,
            trigger_source=req.trigger_source,
            compliance_status=req.compliance_status,
            farmer_action_note=req.farmer_action_note,
            logged_by_farmer_id=actor_id,
        )

    def sync_plot_action_to_alert_compliance(
        self,
        *,
        farmer_id: int,
        plot_id: int,
        action_code: str,
        action_date: str,
        notes: str,
    ) -> None:
        """Auto-sync matching Plot Locker actions to active pilot weather-alert compliance."""
        if action_code not in ALERT_ACTION_CODES:
            return
        enrollment = self.fpo_store.get_active_enrollment_for_plot(farmer_id, plot_id)
        if enrollment is None:
            return
        self.fpo_store.upsert_alert_compliance(
            enrollment_id=enrollment.id,
            cluster_id=enrollment.cluster_id,
            plot_id=plot_id,
            alert_code=action_code,
            alert_date=action_date,
            trigger_source="season_analytics",
            compliance_status="complied",
            farmer_action_note=notes,
            logged_by_farmer_id=farmer_id,
        )

    def upsert_season_outcome(
        self,
        enrollment_id: int,
        actor_id: int,
        req: SeasonOutcomeUpsert,
    ) -> SeasonOutcomeRecord:
        enrollment = self.fpo_store.get_enrollment(enrollment_id)
        if enrollment is None:
            raise LookupError("Pilot enrollment not found.")

        area = max(0.05, float(enrollment.area_ha))
        actual_yield_t_ha = round((req.actual_yield_q / 10.0) / area, 2)
        gross_revenue_inr = round(req.actual_yield_q * req.sale_price_inr_per_q, 2)
        net_profit_inr = round(gross_revenue_inr - req.actual_input_cost_inr + req.pkvy_subsidy_inr, 2)
        roi_pct = round((net_profit_inr / max(1.0, req.actual_input_cost_inr)) * 100.0, 1)

        baseline_roi = YieldModel().calculate_roi(
            crop=enrollment.crop,
            area_ha=area,
            yield_t_ha=TYPICAL_YIELDS.get(enrollment.crop, 3.0),
            district=enrollment.district,
        )
        net_roi_delta_inr = round(net_profit_inr - baseline_roi.net_profit_inr, 2)

        return self.fpo_store.upsert_season_outcome(
            enrollment_id=enrollment_id,
            cluster_id=enrollment.cluster_id,
            crop=enrollment.crop,
            area_ha=area,
            actual_yield_q=round(req.actual_yield_q, 2),
            actual_yield_t_ha=actual_yield_t_ha,
            sale_channel=req.sale_channel,
            sale_price_inr_per_q=round(req.sale_price_inr_per_q, 1),
            gross_revenue_inr=gross_revenue_inr,
            actual_input_cost_inr=round(req.actual_input_cost_inr, 2),
            pkvy_subsidy_inr=round(req.pkvy_subsidy_inr, 2),
            net_profit_inr=net_profit_inr,
            baseline_profit_inr=baseline_roi.net_profit_inr,
            roi_pct=roi_pct,
            net_roi_delta_inr=net_roi_delta_inr,
            changed_input_decision=req.changed_input_decision,
            decision_tags=list(req.decision_tags),
            harvest_date=req.harvest_date,
            recorded_by_farmer_id=actor_id,
            fpo_record_id=enrollment.fpo_record_id,
        )

    def compute_cluster_kpis(self, cluster_id: int, season: str | None = None) -> ClusterPilotKPIResponse:
        cluster = self.fpo_store.get_cluster(cluster_id)
        if cluster is None:
            raise LookupError("FPO cluster not found.")

        bundle = self.fpo_store.load_cluster_pilot_bundle(cluster_id, season=season)
        enrollments: list[PilotEnrollmentRecord] = bundle["enrollments"]
        ledgers: list[FertilizerBagLedgerRecord] = bundle["ledgers"]
        compliance: list[dict[str, Any]] = bundle["compliance"]
        outcomes: list[SeasonOutcomeRecord] = bundle["outcomes"]

        enrolled_count = len(enrollments)
        cohort_progress = round((enrolled_count / max(1, cluster.target_cohort_size)) * 100.0, 1)

        total_dap_saved = round(sum(ledger.dap_bags_saved for ledger in ledgers), 2)
        total_urea_saved = round(sum(ledger.urea_bags_saved for ledger in ledgers), 2)
        total_mop_saved = round(sum(ledger.mop_bags_saved for ledger in ledgers), 2)
        total_bags_saved = round(sum(ledger.total_bags_saved for ledger in ledgers), 2)
        total_inr_saved = round(sum(ledger.total_inr_saved for ledger in ledgers), 2)
        avg_bags = round(total_bags_saved / max(1, len(ledgers)), 2) if ledgers else 0.0

        complied = sum(1 for c in compliance if c["compliance_status"] == "complied")
        partial = sum(1 for c in compliance if c["compliance_status"] == "partial")
        skipped = sum(1 for c in compliance if c["compliance_status"] == "skipped")
        alerts_total = len(compliance)
        compliance_pct = round(((complied + 0.5 * partial) / alerts_total) * 100.0, 1) if alerts_total > 0 else 0.0

        outcomes_count = len(outcomes)
        changed_count = sum(1 for o in outcomes if o.changed_input_decision)
        changed_pct = round((changed_count / outcomes_count) * 100.0, 1) if outcomes_count > 0 else 0.0
        target_met = outcomes_count > 0 and changed_pct >= cluster.target_changed_decision_pct

        recall_checked = [e for e in enrollments if e.dose_recall_accurate is not None]
        recall_accurate = sum(1 for e in recall_checked if e.dose_recall_accurate)
        recall_pct = round((recall_accurate / len(recall_checked)) * 100.0, 1) if recall_checked else 0.0

        avg_roi_pct = round(sum(o.roi_pct for o in outcomes) / outcomes_count, 1) if outcomes_count > 0 else 0.0
        total_roi_delta = round(sum(o.net_roi_delta_inr for o in outcomes), 2)

        by_channel: dict[str, list[SeasonOutcomeRecord]] = {}
        for o in outcomes:
            by_channel.setdefault(o.sale_channel, []).append(o)

        channel_breakdown = [
            ChannelROIBreakdown(
                channel=ch,
                lots_count=len(items),
                total_yield_q=round(sum(x.actual_yield_q for x in items), 2),
                avg_sale_price_inr_per_q=round(sum(x.sale_price_inr_per_q for x in items) / len(items), 1),
                total_net_profit_inr=round(sum(x.net_profit_inr for x in items), 2),
                avg_roi_pct=round(sum(x.roi_pct for x in items) / len(items), 1),
            )
            for ch, items in sorted(by_channel.items())
        ]

        return ClusterPilotKPIResponse(
            cluster=cluster,
            enrolled_farmers_count=enrolled_count,
            cohort_progress_pct=cohort_progress,
            ledgers_recorded_count=len(ledgers),
            total_dap_bags_saved=total_dap_saved,
            total_urea_bags_saved=total_urea_saved,
            total_mop_bags_saved=total_mop_saved,
            total_bags_saved=total_bags_saved,
            total_fertilizer_inr_saved=total_inr_saved,
            avg_bags_saved_per_farmer=avg_bags,
            alerts_logged_count=alerts_total,
            alerts_complied_count=complied,
            alerts_partial_count=partial,
            alerts_skipped_count=skipped,
            weather_alert_compliance_pct=compliance_pct,
            outcomes_recorded_count=outcomes_count,
            changed_input_decision_count=changed_count,
            changed_input_decision_pct=changed_pct,
            target_changed_decision_met=target_met,
            dose_recall_checked_count=len(recall_checked),
            dose_recall_accurate_pct=recall_pct,
            avg_realized_roi_pct=avg_roi_pct,
            total_net_roi_delta_inr=total_roi_delta,
            channel_breakdown=channel_breakdown,
            computed_at_iso=_utc_now_iso(),
        )

    def build_pilot_export(
        self,
        cluster_id: int,
        anonymize: bool = True,
        season: str | None = None,
    ) -> tuple[ClusterPilotKPIResponse, list[dict[str, Any]]]:
        kpis = self.compute_cluster_kpis(cluster_id, season=season)
        bundle = self.fpo_store.load_cluster_pilot_bundle(cluster_id, season=season)
        ledgers_by_enr = {ledger.enrollment_id: ledger for ledger in bundle["ledgers"]}
        outcomes_by_enr = {o.enrollment_id: o for o in bundle["outcomes"]}
        comp_by_enr: dict[int, list[dict[str, Any]]] = {}
        for c in bundle["compliance"]:
            comp_by_enr.setdefault(int(c["enrollment_id"]), []).append(c)

        rows: list[dict[str, Any]] = []
        for e in bundle["enrollments"]:
            led = ledgers_by_enr.get(e.id)
            out = outcomes_by_enr.get(e.id)
            comps = comp_by_enr.get(e.id, [])
            complied_cnt = sum(1 for c in comps if c["compliance_status"] == "complied")
            rows.append(
                {
                    "research_code": e.research_code,
                    "farmer_display": e.research_code if anonymize else e.farmer_name,
                    "village_display": "Anonymized" if anonymize else e.village,
                    "district": e.district,
                    "crop": e.crop,
                    "area_ha": e.area_ha,
                    "land_strata": e.land_strata,
                    "season_name": e.season_name,
                    "sowing_date": e.sowing_date or "",
                    "enrollment_status": e.enrollment_status,
                    "dose_recall_accurate": e.dose_recall_accurate,
                    "habitual_total_bags": (
                        round(led.habitual_dap_bags + led.habitual_urea_bags + led.habitual_mop_bags, 2)
                        if led
                        else None
                    ),
                    "actual_total_bags": (
                        round(led.actual_dap_bags + led.actual_urea_bags + led.actual_mop_bags, 2) if led else None
                    ),
                    "total_bags_saved": led.total_bags_saved if led else None,
                    "total_inr_saved": led.total_inr_saved if led else None,
                    "alerts_logged": len(comps),
                    "alerts_complied": complied_cnt,
                    "actual_yield_q": out.actual_yield_q if out else None,
                    "sale_channel": out.sale_channel if out else "",
                    "sale_price_inr_per_q": out.sale_price_inr_per_q if out else None,
                    "net_profit_inr": out.net_profit_inr if out else None,
                    "roi_pct": out.roi_pct if out else None,
                    "changed_input_decision": out.changed_input_decision if out else None,
                    "decision_tags": ",".join(out.decision_tags) if out else "",
                }
            )
        return kpis, rows

    @staticmethod
    def rows_to_csv_text(rows: list[dict[str, Any]]) -> str:
        buf = io.StringIO()
        fieldnames = [
            "research_code",
            "farmer_display",
            "village_display",
            "district",
            "crop",
            "area_ha",
            "land_strata",
            "season_name",
            "sowing_date",
            "enrollment_status",
            "dose_recall_accurate",
            "habitual_total_bags",
            "actual_total_bags",
            "total_bags_saved",
            "total_inr_saved",
            "alerts_logged",
            "alerts_complied",
            "actual_yield_q",
            "sale_channel",
            "sale_price_inr_per_q",
            "net_profit_inr",
            "roi_pct",
            "changed_input_decision",
            "decision_tags",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return "\ufeff" + buf.getvalue()
