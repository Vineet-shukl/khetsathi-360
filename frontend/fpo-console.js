/* KhetSathi 360 — Dedicated FPO & Krishi Sakhi Operations Console (v5.7) */
(function () {
  "use strict";

  const FPO_TOKEN_KEY = "khetsathi_fpo_token";
  const SYNC_QUEUE_KEY = "khetsathi_offline_sync_queue";

  const ZONE_DEFAULT_COORDS = {
    zone4: { lat: 25.58, lon: 83.57, district: "Ghazipur", n: 220, p: 15, k: 175 },
    zone6: { lat: 30.90, lon: 75.85, district: "Ludhiana", n: 245, p: 20, k: 195 },
    zone8: { lat: 23.25, lon: 77.41, district: "Sehore", n: 195, p: 14, k: 165 },
    zone9: { lat: 20.00, lon: 73.78, district: "Nashik", n: 205, p: 16, k: 185 },
    zone11: { lat: 16.30, lon: 80.43, district: "Guntur", n: 215, p: 18, k: 180 },
  };

  const FPO_I18N = {
    en: {
      "lbl-back-farmer": "Farmer App",
      "lbl-fpo-badge": "FPO Operations",
      "lbl-fpo-subtitle": "Krishi Sakhi & Cluster Coordinator Workspace",
      "lbl-ask-khetmitra": "Ask KhetMitra",
      "lbl-tab-pilot": "1. Cluster & Impact Tracker",
      "lbl-tab-ledger": "2. Farmer Ledger & Lots",
      "lbl-tab-market": "3. Mandi Quotes & Field Alerts",
      "lbl-guest-banner": "Read-only operations view. Sign in as an FPO Coordinator to onboard farmers, update lot status, publish mandi quotes, or manage clusters.",
      "lbl-auth-title": "FPO Coordinator Sign In / Register",
      "lbl-auth-desc": "Isolated coordinator session — separate from farmer personal accounts.",
      "lbl-ops-farmers": "Active Ledger Farmers",
      "lbl-ops-area": "Total Tracked Area",
      "lbl-ops-ready": "Ready for Lot",
      "lbl-ops-sold": "Aggregated / Sold",
      "lbl-pilot-heading": "FPO Cluster Operations & Impact Scorecard",
      "lbl-pilot-subheading": "Track cohort size, DAP savings, dose recall, and changed input decisions.",
      "lbl-export-csv": "Export CSV",
      "lbl-kpi-cohort": "Enrolled Cohort",
      "lbl-kpi-changed": "Changed Decision %",
      "lbl-kpi-dap": "DAP Bags Saved",
      "lbl-kpi-profit": "Avg Net Gain / Ha",
      "lbl-enrollments-title": "Cluster Cohort Enrollments",
      "lbl-chart-title": "Mandi Price & FPO Aggregation Benchmark",
      "lbl-onboard-title": "Onboard Farmer Record (Lot / Cluster Cohort)",
      "lbl-onboard-desc": "Zone change auto-fills regional DAC&FW SHC baseline NPK defaults.",
      "lbl-ledger-title": "FPO Farmer Ledger",
      "lbl-quote-title": "Publish Live Spot Mandi Quote",
      "lbl-event-title": "Log Field Assimilation Alert",
      "lbl-live-mandi-title": "Live Mandi Prices",
      "lbl-events-feed-title": "Recent Field Alerts",
      "lbl-dock-pilot": "Clusters",
      "lbl-dock-ledger": "Ledger",
      "lbl-dock-market": "Mandi",
      "lbl-dock-home": "Farmer",
    },
    hi: {
      "lbl-back-farmer": "किसान ऐप",
      "lbl-fpo-badge": "FPO संचालन",
      "lbl-fpo-subtitle": "कृषि सखी एवं क्लस्टर समन्वयक कार्यक्षेत्र",
      "lbl-ask-khetmitra": "खेतमित्र से पूछें",
      "lbl-tab-pilot": "1. क्लस्टर व प्रभाव ट्रैकर",
      "lbl-tab-ledger": "2. किसान बहीखाता व लॉट",
      "lbl-tab-market": "3. मंडी भाव व फील्ड अलर्ट",
      "lbl-guest-banner": "केवल देखने का मोड। किसान जोड़ने, लॉट स्थिति बदलने, मंडी भाव प्रकाशित करने या क्लस्टर प्रबंधन के लिए FPO समन्वयक लॉगिन करें।",
      "lbl-auth-title": "FPO समन्वयक लॉगिन / पंजीकरण",
      "lbl-auth-desc": "किसान खातों से अलग सुरक्षित समन्वयक सत्र।",
      "lbl-ops-farmers": "सक्रिय बहीखाता किसान",
      "lbl-ops-area": "कुल ट्रैक रकबा",
      "lbl-ops-ready": "लॉट हेतु तैयार",
      "lbl-ops-sold": "एकत्रित / बिका हुआ",
      "lbl-pilot-heading": "FPO क्लस्टर संचालन व प्रभाव स्कोरकार्ड",
      "lbl-pilot-subheading": "समूह आकार, DAP बचत, खुराक याददाश्त और बदले गए निर्णय ट्रैक करें।",
      "lbl-export-csv": "CSV निर्यात",
      "lbl-kpi-cohort": "नामांकित किसान",
      "lbl-kpi-changed": "निर्णय बदलाव %",
      "lbl-kpi-dap": "DAP बैग बचत",
      "lbl-kpi-profit": "औसत शुद्ध लाभ / हे.",
      "lbl-enrollments-title": "क्लस्टर समूह नामांकन",
      "lbl-chart-title": "मंडी मूल्य और FPO एकत्रीकरण तुलना",
      "lbl-onboard-title": "किसान रिकॉर्ड जोड़ें (लॉट / क्लस्टर समूह)",
      "lbl-onboard-desc": "ज़ोन बदलने पर क्षेत्रीय DAC&FW SHC मानक NPK स्वतः भरते हैं।",
      "lbl-ledger-title": "FPO किसान बहीखाता",
      "lbl-quote-title": "ताज़ा स्पॉट मंडी भाव प्रकाशित करें",
      "lbl-event-title": "फील्ड अलर्ट दर्ज करें",
      "lbl-live-mandi-title": "ताज़ा मंडी भाव",
      "lbl-events-feed-title": "हालिया फील्ड अलर्ट",
      "lbl-dock-pilot": "क्लस्टर",
      "lbl-dock-ledger": "बहीखाता",
      "lbl-dock-market": "मंडी",
      "lbl-dock-home": "किसान",
    },
  };

  let currentLang = localStorage.getItem("khetsathi_lang") || "en";
  let fpoEntryMode = "lot"; // "lot" | "pilot"
  let activeAssistedEnrollmentId = null;
  let fpoChartInstance = null;
  let cachedLedgerRows = [];

  function getEl(id) {
    return document.getElementById(id);
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getFpoToken() {
    return localStorage.getItem(FPO_TOKEN_KEY) || "";
  }

  function getApiLang() {
    return currentLang || "en";
  }

  function showToast(msg, tone = "emerald") {
    const el = getEl("fpo-toast");
    if (!el) return;
    el.textContent = msg;
    el.className = "fixed top-20 right-4 z-50 px-4 py-3 rounded-xl shadow-lg text-xs font-bold text-white transition";
    if (tone === "red") el.classList.add("bg-rose-700");
    else if (tone === "amber") el.classList.add("bg-amber-600");
    else el.classList.add("bg-emerald-900");
    el.classList.remove("hidden");
    setTimeout(() => el.classList.add("hidden"), 3200);
  }

  async function applyLanguage(lang) {
    currentLang = lang;
    localStorage.setItem("khetsathi_lang", lang);
    const baseDict = lang === "hi" ? FPO_I18N.hi : FPO_I18N.en;
    Object.entries(baseDict).forEach(([id, txt]) => {
      const node = getEl(id);
      if (node) node.textContent = txt;
    });

    if (lang !== "en" && lang !== "hi") {
      try {
        const res = await fetch("/api/v1/translate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ texts: FPO_I18N.en, target_lang: lang }),
        });
        if (res.ok) {
          const data = await res.json();
          Object.entries(data.translations || {}).forEach(([id, txt]) => {
            const node = getEl(id);
            if (node && txt) node.textContent = txt;
          });
        }
      } catch (_) {}
    }
  }

  function switchFpoTab(tabName) {
    ["pilot", "ledger", "market"].forEach((t) => {
      const view = getEl(`fpo-view-${t}`);
      if (view) view.classList.toggle("hidden", t !== tabName);
    });
    document.querySelectorAll(".fpo-tab-btn").forEach((btn) => {
      const active = btn.getAttribute("data-fpo-tab") === tabName;
      btn.className = active
        ? "fpo-tab-btn px-4 py-2 min-h-[44px] rounded-xl text-xs font-bold bg-emerald-900 text-white shadow-sm transition"
        : "fpo-tab-btn px-4 py-2 min-h-[44px] rounded-xl text-xs font-bold bg-slate-100 text-slate-700 hover:bg-slate-200 transition";
    });
    document.querySelectorAll(".fpo-dock-btn").forEach((btn) => {
      const active = btn.getAttribute("data-fpo-tab") === tabName;
      btn.classList.toggle("text-emerald-800", active);
      btn.classList.toggle("text-slate-600", !active);
    });
    if (tabName === "ledger") refreshFpoLedger();
    if (tabName === "market") {
      refreshMandiPrices(getEl("market-crop-filter")?.value || "wheat");
      refreshFpoEvents();
    }
  }

  // Offline Sync Queue
  function getSyncQueue() {
    try {
      return JSON.parse(localStorage.getItem(SYNC_QUEUE_KEY) || "[]");
    } catch (_) {
      return [];
    }
  }

  function setSyncQueue(q) {
    localStorage.setItem(SYNC_QUEUE_KEY, JSON.stringify(q));
    updateSyncQueueBadge();
  }

  function updateSyncQueueBadge() {
    const q = getSyncQueue();
    const btn = getEl("btn-fpo-sync-now");
    const lbl = getEl("lbl-sync-queue-count");
    if (!btn || !lbl) return;
    if (q.length > 0) {
      lbl.textContent = `${q.length} queued`;
      btn.classList.remove("hidden");
    } else {
      btn.classList.add("hidden");
    }
  }

  function enqueueOfflineAction(action) {
    const q = getSyncQueue();
    q.push({ ...action, queued_at: new Date().toISOString() });
    setSyncQueue(q);
    showToast("Saved offline to sync queue", "amber");
  }

  async function flushSyncQueue() {
    const q = getSyncQueue();
    const tok = getFpoToken();
    if (!q.length || !tok) return;
    const remaining = [];
    for (const item of q) {
      try {
        const res = await fetch(item.url, {
          method: item.method || "POST",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
          body: JSON.stringify(item.body),
        });
        if (!res.ok) remaining.push(item);
      } catch (_) {
        remaining.push(item);
      }
    }
    setSyncQueue(remaining);
    if (remaining.length === 0) {
      showToast("Offline sync queue flushed successfully");
      refreshFpoLedger();
      refreshFpoPilotPanel();
    } else {
      showToast(`${remaining.length} items still pending sync`, "amber");
    }
  }

  // Coordinator Auth
  function updateAuthUI() {
    const tok = getFpoToken();
    const btn = getEl("lbl-coord-auth-btn");
    const logoutBtn = getEl("btn-coord-logout");
    const guestBanner = getEl("fpo-guest-banner");
    if (btn) btn.textContent = tok ? "Coordinator Active" : "Coordinator Sign In";
    if (logoutBtn) logoutBtn.classList.toggle("hidden", !tok);
    if (guestBanner) guestBanner.classList.toggle("hidden", Boolean(tok));
  }

  async function handleCoordAuth(isRegister) {
    const phone = (getEl("coord-phone")?.value || "").trim();
    const pin = (getEl("coord-pin")?.value || "").trim();
    const full_name = (getEl("coord-name")?.value || "").trim() || "Krishi Sakhi";
    const district = (getEl("coord-district")?.value || "").trim() || "Ghazipur";
    const invite_code = (getEl("coord-invite-code")?.value || "").trim();

    if (!phone || !pin) {
      showToast("Enter phone and 4-digit PIN", "amber");
      return;
    }

    const endpoint = isRegister ? "/api/v1/auth/fpo/register" : "/api/v1/auth/fpo/login";
    const payload = isRegister
      ? { phone, pin, full_name, district, zone: "zone4", preferred_language: getApiLang(), invite_code }
      : { phone, pin };

    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showToast(data.detail || "Coordinator auth failed", "red");
        return;
      }
      if (data.token) {
        localStorage.setItem(FPO_TOKEN_KEY, data.token);
        updateAuthUI();
        getEl("fpo-auth-panel")?.classList.add("hidden");
        showToast("Coordinator signed in");
        await refreshFpoPilotPanel();
        await flushSyncQueue();
      }
    } catch (_) {
      showToast("Network error during coordinator sign-in", "red");
    }
  }

  // Pilot Clusters & Enrollments
  window.resetFpoPilotScorecard = function () {
    if (getEl("pilot-kpi-cohort")) getEl("pilot-kpi-cohort").textContent = "0 / 30";
    if (getEl("pilot-kpi-changed")) getEl("pilot-kpi-changed").textContent = "0%";
    if (getEl("pilot-decision-gauge-bar")) getEl("pilot-decision-gauge-bar").style.width = "0%";
    if (getEl("pilot-kpi-dap")) getEl("pilot-kpi-dap").textContent = "0.0";
    if (getEl("pilot-kpi-profit")) getEl("pilot-kpi-profit").textContent = "₹0";
  };

  window.refreshFpoPilotPanel = async function (preferredClusterId) {
    const tok = getFpoToken();
    const sel = getEl("fpo-cluster-select");
    if (!tok || !sel) {
      window.resetFpoPilotScorecard();
      return;
    }
    try {
      const cRes = await fetch("/api/v1/fpo/clusters", { headers: { Authorization: `Bearer ${tok}` } });
      if (!cRes.ok) {
        window.resetFpoPilotScorecard();
        return;
      }
      getEl("fpo-create-cluster-row")?.classList.remove("hidden");
      const clusters = await cRes.json();
      const prevVal = preferredClusterId || sel.value;
      if (!Array.isArray(clusters) || !clusters.length) {
        sel.innerHTML = '<option value="">-- Create your first cluster --</option>';
        window.resetFpoPilotScorecard();
        return;
      }
      sel.innerHTML = clusters
        .map((c) => `<option value="${c.id}">${escapeHtml(c.cluster_code)} — ${escapeHtml(c.cluster_name)}</option>`)
        .join("");
      if (prevVal && clusters.some((c) => String(c.id) === String(prevVal))) {
        sel.value = String(prevVal);
      }
      const activeId = sel.value;
      if (!activeId) return;

      const [kpiRes, enrRes] = await Promise.all([
        fetch(`/api/v1/fpo/clusters/${activeId}/pilot-kpis`, { headers: { Authorization: `Bearer ${tok}` } }),
        fetch(`/api/v1/fpo/clusters/${activeId}/enrollments`, { headers: { Authorization: `Bearer ${tok}` } }),
      ]);

      if (kpiRes.ok) {
        const k = await kpiRes.json();
        if (getEl("pilot-kpi-cohort")) getEl("pilot-kpi-cohort").textContent = `${k.enrolled_farmers_count} / ${k.cluster.target_cohort_size}`;
        const pct = Math.round(k.changed_input_decision_pct || 0);
        if (getEl("pilot-kpi-changed")) getEl("pilot-kpi-changed").textContent = `${pct}%`;
        if (getEl("pilot-decision-gauge-bar")) getEl("pilot-decision-gauge-bar").style.width = `${Math.min(100, pct)}%`;
        if (getEl("pilot-kpi-dap")) getEl("pilot-kpi-dap").textContent = Number(k.total_dap_bags_saved || 0).toFixed(1);
        if (getEl("pilot-kpi-profit")) getEl("pilot-kpi-profit").textContent = `₹${Math.round(k.avg_net_profit_gain_inr_per_ha || 0).toLocaleString("en-IN")}`;
      }

      if (enrRes.ok) {
        const enrollments = await enrRes.json();
        if (getEl("pilot-enrollments-count")) getEl("pilot-enrollments-count").textContent = `${enrollments.length} farmers`;
        const tbody = getEl("fpo-enrollments-tbody");
        if (tbody) {
          if (!enrollments.length) {
            tbody.innerHTML = '<tr><td colspan="5" class="py-6 text-center text-slate-400">No enrollments in this cluster yet.</td></tr>';
          } else {
            tbody.innerHTML = enrollments
              .map((e) => {
                const recallLabel = e.dose_recall_accurate ? "Accurate" : "Needs Review";
                const recallClass = e.dose_recall_accurate ? "bg-emerald-100 text-emerald-900" : "bg-amber-100 text-amber-900";
                const decLabel = e.changed_input_decision ? "Changed" : "Baseline";
                return `
                  <tr class="border-b border-slate-100">
                    <td class="py-2.5 pr-3 font-bold text-slate-900">${escapeHtml(e.farmer_name)}<div class="text-[11px] font-normal text-slate-500">${escapeHtml(e.village || "")}</div></td>
                    <td class="py-2.5 pr-3">${escapeHtml(e.crop)} (${Number(e.area_ha || 1).toFixed(1)} ha)</td>
                    <td class="py-2.5 pr-3">
                      <button type="button" data-recall-enr="${e.id}" data-recall-next="${!e.dose_recall_accurate}" class="btn-fpo-recall px-2.5 py-1.5 min-h-[44px] rounded-lg text-[11px] font-bold ${recallClass}">${recallLabel}</button>
                    </td>
                    <td class="py-2.5 pr-3 text-xs font-semibold">${decLabel}</td>
                    <td class="py-2.5 pr-3">
                      <button type="button" data-assist-enr="${e.id}" data-assist-name="${escapeHtml(e.farmer_name)}" class="btn-fpo-assist-outcome px-3 py-1.5 min-h-[44px] rounded-lg bg-emerald-800 text-white text-[11px] font-bold">Assist Outcome</button>
                    </td>
                  </tr>
                `;
              })
              .join("");

            tbody.querySelectorAll(".btn-fpo-recall").forEach((btn) => {
              btn.addEventListener("click", async () => {
                const enrId = btn.getAttribute("data-recall-enr");
                const nextVal = btn.getAttribute("data-recall-next") === "true";
                await fetch(`/api/v1/fpo/enrollments/${enrId}/recall`, {
                  method: "PATCH",
                  headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
                  body: JSON.stringify({ dose_recall_accurate: nextVal, dose_recall_notes: "Field audit toggle" }),
                });
                window.refreshFpoPilotPanel(activeId);
              });
            });

            tbody.querySelectorAll(".btn-fpo-assist-outcome").forEach((btn) => {
              btn.addEventListener("click", () => {
                activeAssistedEnrollmentId = btn.getAttribute("data-assist-enr");
                const fname = btn.getAttribute("data-assist-name") || "Farmer";
                if (getEl("assist-farmer-title")) getEl("assist-farmer-title").textContent = `Assisted Outcome — ${fname}`;
                getEl("pilot-assisted-entry-drawer")?.classList.remove("hidden");
              });
            });
          }
        }
      }
    } catch (_) {}
  };

  // Farmer Ledger + Operational KPIs + Search/Filter + CSV Export
  window.deleteFpoRecord = async function (recordId) {
    if (!window.confirm("Delete this FPO farmer record permanently? This cannot be undone.")) return;
    const tok = getFpoToken();
    if (!tok) {
      showToast("Coordinator sign-in required to delete records", "amber");
      return;
    }
    try {
      const res = await fetch(`/api/v1/fpo/records/${recordId}`, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${tok}` },
      });
      if (!res.ok) {
        showToast("Unable to delete record", "red");
        return;
      }
      showToast("Farmer record deleted");
      refreshFpoLedger();
    } catch (_) {
      showToast("Network error deleting record", "red");
    }
  };

  async function cycleLotStatus(recordId, currentStatus) {
    const tok = getFpoToken();
    if (!tok) {
      showToast("Coordinator sign-in required", "amber");
      return;
    }
    const order = ["pending_harvest", "ready_for_lot", "aggregated", "sold"];
    const nextStatus = order[(order.indexOf(currentStatus) + 1) % order.length];
    try {
      const res = await fetch(`/api/v1/fpo/records/${recordId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({ lot_status: nextStatus }),
      });
      if (!res.ok) {
        showToast("Status update failed", "red");
        return;
      }
      refreshFpoLedger();
    } catch (_) {}
  }

  function updateOpsSummary(rows) {
    const total = rows.length;
    const totalArea = rows.reduce((acc, r) => acc + (Number(r.area_ha) || 0), 0);
    const ready = rows.filter((r) => r.lot_status === "ready_for_lot").length;
    const sold = rows.filter((r) => r.lot_status === "aggregated" || r.lot_status === "sold").length;
    if (getEl("ops-kpi-farmers")) getEl("ops-kpi-farmers").textContent = String(total);
    if (getEl("ops-kpi-area")) getEl("ops-kpi-area").textContent = `${totalArea.toFixed(1)} ha`;
    if (getEl("ops-kpi-ready")) getEl("ops-kpi-ready").textContent = String(ready);
    if (getEl("ops-kpi-sold")) getEl("ops-kpi-sold").textContent = String(sold);
  }

  const CROP_LOT_BENCHMARK = {
    wheat: { msp: 2585, yield_q_ha: 40 },
    rice: { msp: 2369, yield_q_ha: 45 },
    maize: { msp: 2400, yield_q_ha: 38 },
    mustard: { msp: 6200, yield_q_ha: 16 },
    gram: { msp: 5875, yield_q_ha: 15 },
    sugarcane: { msp: 340, yield_q_ha: 700 },
  };

  const LOT_STATUS_META = {
    pending_harvest: { label: "Pending Harvest", cls: "bg-slate-100 text-slate-800 border-slate-300" },
    ready_for_lot: { label: "Ready for Lot", cls: "bg-amber-100 text-amber-950 border-amber-300" },
    aggregated: { label: "Aggregated", cls: "bg-sky-100 text-sky-950 border-sky-300" },
    sold: { label: "Sold ✓", cls: "bg-emerald-100 text-emerald-950 border-emerald-300" },
  };

  function renderFilteredLedger() {
    const tbody = getEl("fpo-ledger-tbody");
    if (!tbody) return;
    const q = (getEl("ledger-search")?.value || "").trim().toLowerCase();
    const cropF = getEl("ledger-crop-filter")?.value || "all";
    const statusF = getEl("ledger-status-filter")?.value || "all";

    const hasFilter = Boolean(q) || cropF !== "all" || statusF !== "all";
    getEl("btn-reset-ledger-filters")?.classList.toggle("hidden", !hasFilter);

    const filtered = cachedLedgerRows.filter((r) => {
      if (cropF !== "all" && r.crop !== cropF) return false;
      if (statusF === "sold_or_agg") {
        if (r.lot_status !== "sold" && r.lot_status !== "aggregated") return false;
      } else if (statusF !== "all" && r.lot_status !== statusF) {
        return false;
      }
      if (q) {
        const hay = `${r.farmer_name || ""} ${r.village || ""} ${r.district || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="5" class="py-6 text-center text-slate-400">No matching farmer records found.</td></tr>';
      return;
    }

    tbody.innerHTML = filtered
      .map((r) => {
        const cleanPhone = (r.phone || "").replace(/\D/g, "");
        const waBtn = cleanPhone.length >= 10
          ? `<a href="https://wa.me/91${cleanPhone.slice(-10)}" target="_blank" rel="noopener" class="px-2.5 py-1.5 min-h-[44px] inline-flex items-center rounded-lg bg-emerald-100 text-emerald-900 text-[11px] font-bold">WhatsApp</a>`
          : "";
        const area = Number(r.area_ha || 1);
        const bench = CROP_LOT_BENCHMARK[r.crop] || CROP_LOT_BENCHMARK.wheat;
        const estInr = Math.round(area * bench.yield_q_ha * bench.msp);
        const st = LOT_STATUS_META[r.lot_status] || { label: r.lot_status, cls: "bg-emerald-50 text-emerald-900 border-emerald-200" };
        return `
        <tr class="border-b border-slate-100 hover:bg-emerald-50/40 transition-colors">
          <td class="py-2.5 pr-3 font-bold text-slate-900">${escapeHtml(r.farmer_name)}<div class="text-[11px] font-normal text-slate-500">${escapeHtml(r.village)}, ${escapeHtml(r.district)}</div></td>
          <td class="py-2.5 pr-3 font-semibold">${escapeHtml(r.crop)} (${area.toFixed(1)} ha)<div class="text-[11px] font-mono text-emerald-800">Est. ₹${estInr.toLocaleString("en-IN")} · ${escapeHtml(r.zone)}</div></td>
          <td class="py-2.5 pr-3 font-mono">${Math.round(r.n_kg_ha)}-${Math.round(r.p_kg_ha)}-${Math.round(r.k_kg_ha)}</td>
          <td class="py-2.5 pr-3">
            <button type="button" title="Tap to advance lot status" data-cycle-id="${r.id}" data-cycle-status="${escapeHtml(r.lot_status)}" class="btn-cycle-lot px-2.5 py-1.5 min-h-[44px] rounded-lg border text-[11px] font-bold transition ${st.cls}">${escapeHtml(st.label)}</button>
          </td>
          <td class="py-2.5 pr-3 flex flex-wrap gap-1.5">
            <button type="button" data-load-rec='${escapeHtml(JSON.stringify(r))}' class="btn-load-farmer px-2.5 py-1.5 min-h-[44px] rounded-lg bg-amber-100 hover:bg-amber-200 text-amber-950 text-[11px] font-bold transition">Open Calc</button>
            ${waBtn}
            <button type="button" onclick="window.deleteFpoRecord(${r.id})" class="px-2.5 py-1.5 min-h-[44px] rounded-lg bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-200 text-[11px] font-bold transition">Delete</button>
          </td>
        </tr>`;
      })
      .join("");

    tbody.querySelectorAll(".btn-cycle-lot").forEach((btn) => {
      btn.addEventListener("click", () => cycleLotStatus(btn.getAttribute("data-cycle-id"), btn.getAttribute("data-cycle-status")));
    });
    tbody.querySelectorAll(".btn-load-farmer").forEach((btn) => {
      btn.addEventListener("click", () => {
        sessionStorage.setItem("ks_fpo_loaded_record", btn.getAttribute("data-load-rec") || "{}");
        window.location.href = "/";
      });
    });
  }

  async function refreshFpoLedger() {
    try {
      const res = await fetch("/api/v1/fpo/records?limit=100");
      if (!res.ok) return;
      const rows = await res.json();
      cachedLedgerRows = Array.isArray(rows) ? rows : [];
      updateOpsSummary(cachedLedgerRows);
      renderFilteredLedger();
    } catch (_) {}
  }

  function exportLedgerCsv() {
    if (!cachedLedgerRows.length) {
      showToast("No ledger records to export", "amber");
      return;
    }
    const headers = ["id", "farmer_name", "village", "district", "zone", "crop", "area_ha", "n_kg_ha", "p_kg_ha", "k_kg_ha", "lot_status", "phone"];
    const lines = [
      headers.join(","),
      ...cachedLedgerRows.map((r) => headers.map((h) => `"${String(r[h] ?? "").replace(/"/g, '""')}"`).join(",")),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `khetsathi_fpo_ledger_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  // Mandi Prices & Chart.js (in-place update, parses real /api/v1/fpo/mandi-prices payload)
  async function refreshMandiPrices(crop = "wheat") {
    try {
      const res = await fetch(`/api/v1/fpo/mandi-prices?crop=${encodeURIComponent(crop)}`);
      if (!res.ok) return;
      const data = await res.json();
      const zones = Array.isArray(data.zones) ? data.zones : [];
      const msp = Number(data.cacp_msp_inr_per_q || 0);

      const tbody = getEl("fpo-mandi-tbody");
      if (tbody) {
        if (!zones.length) {
          tbody.innerHTML = '<tr><td colspan="3" class="py-6 text-center text-slate-400">No mandi quotes available.</td></tr>';
        } else {
          tbody.innerHTML = zones
            .map(
              (z) => `
            <tr class="border-b border-slate-100">
              <td class="py-2 pr-3 font-bold">${escapeHtml(z.market_hub || z.zone_label)}<div class="text-[11px] font-normal text-slate-500">${escapeHtml(z.zone_label || z.zone)}</div></td>
              <td class="py-2 pr-3 font-extrabold text-emerald-900">₹${Math.round(z.modal_price_inr_per_q)}</td>
              <td class="py-2 pr-3 text-slate-600">₹${Math.round(msp)}</td>
            </tr>
          `
            )
            .join("");
        }
      }

      if (window.Chart && getEl("fpoCompareChart") && zones.length) {
        const labels = zones.map((z) => z.zone_label || z.zone);
        const modalData = zones.map((z) => Number(z.modal_price_inr_per_q || 0));
        const mspData = zones.map(() => msp);

        if (fpoChartInstance) {
          fpoChartInstance.data.labels = labels;
          fpoChartInstance.data.datasets[0].data = modalData;
          fpoChartInstance.data.datasets[1].data = mspData;
          fpoChartInstance.update();
        } else {
          fpoChartInstance = new window.Chart(getEl("fpoCompareChart"), {
            type: "bar",
            data: {
              labels,
              datasets: [
                { label: "Mandi Modal ₹/q", data: modalData, backgroundColor: "#146c3c", borderRadius: 6 },
                { label: "CACP MSP ₹/q", data: mspData, backgroundColor: "#f59e0b", borderRadius: 6 },
              ],
            },
            options: { responsive: true, maintainAspectRatio: false },
          });
        }
      }
    } catch (_) {}
  }

  async function refreshFpoEvents() {
    const feed = getEl("fpo-events-feed");
    if (!feed) return;
    try {
      const res = await fetch("/api/v1/fpo/events?limit=8");
      if (!res.ok) return;
      const events = await res.json();
      if (!Array.isArray(events) || !events.length) {
        feed.innerHTML = '<p class="text-slate-400">No field alerts logged yet.</p>';
        return;
      }
      feed.innerHTML = events
        .map(
          (ev) => `
        <div class="p-3 rounded-xl bg-slate-50 border border-slate-200">
          <div class="flex items-center justify-between font-bold text-emerald-950">
            <span>${escapeHtml(ev.event_type)} — ${escapeHtml(ev.district)}</span>
            <span class="text-[10px] text-slate-500">${escapeHtml((ev.created_at || "").slice(0, 10))}</span>
          </div>
          <p class="text-slate-700 mt-1">${escapeHtml(ev.note || "")}</p>
        </div>
      `
        )
        .join("");
    } catch (_) {}
  }

  // Initialization & Event Wiring
  document.addEventListener("DOMContentLoaded", () => {
    updateAuthUI();
    updateSyncQueueBadge();

    const langSel = getEl("lang-select");
    if (langSel) {
      langSel.value = currentLang;
      langSel.addEventListener("change", (e) => applyLanguage(e.target.value));
    }
    applyLanguage(currentLang);

    document.querySelectorAll("[data-fpo-tab]").forEach((btn) => {
      btn.addEventListener("click", () => switchFpoTab(btn.getAttribute("data-fpo-tab")));
    });

    getEl("btn-fpo-coord-auth")?.addEventListener("click", () => getEl("fpo-auth-panel")?.classList.toggle("hidden"));
    getEl("btn-banner-signin")?.addEventListener("click", () => getEl("fpo-auth-panel")?.classList.remove("hidden"));
    getEl("btn-close-auth")?.addEventListener("click", () => getEl("fpo-auth-panel")?.classList.add("hidden"));
    getEl("btn-coord-login")?.addEventListener("click", () => handleCoordAuth(false));
    getEl("btn-coord-register")?.addEventListener("click", () => handleCoordAuth(true));
    getEl("btn-coord-logout")?.addEventListener("click", () => {
      localStorage.removeItem(FPO_TOKEN_KEY);
      updateAuthUI();
      window.resetFpoPilotScorecard();
      showToast("Coordinator signed out");
    });

    getEl("btn-fpo-sync-now")?.addEventListener("click", flushSyncQueue);
    window.addEventListener("online", flushSyncQueue);

    getEl("fpo-cluster-select")?.addEventListener("change", (e) => window.refreshFpoPilotPanel(e.target.value));
    getEl("chart-crop-select")?.addEventListener("change", (e) => {
      if (getEl("market-crop-filter")) getEl("market-crop-filter").value = e.target.value;
      refreshMandiPrices(e.target.value);
    });
    getEl("market-crop-filter")?.addEventListener("change", (e) => {
      if (getEl("chart-crop-select")) getEl("chart-crop-select").value = e.target.value;
      refreshMandiPrices(e.target.value);
    });

    getEl("ledger-search")?.addEventListener("input", renderFilteredLedger);
    getEl("ledger-crop-filter")?.addEventListener("change", renderFilteredLedger);
    getEl("ledger-status-filter")?.addEventListener("change", renderFilteredLedger);
    getEl("btn-reset-ledger-filters")?.addEventListener("click", () => {
      if (getEl("ledger-search")) getEl("ledger-search").value = "";
      if (getEl("ledger-crop-filter")) getEl("ledger-crop-filter").value = "all";
      if (getEl("ledger-status-filter")) getEl("ledger-status-filter").value = "all";
      renderFilteredLedger();
    });
    document.querySelectorAll("[data-ops-filter]").forEach((card) => {
      card.addEventListener("click", () => {
        const targetStatus = card.getAttribute("data-ops-filter") || "all";
        if (getEl("ledger-status-filter")) getEl("ledger-status-filter").value = targetStatus;
        switchFpoTab("ledger");
        renderFilteredLedger();
      });
    });
    const syncQuoteDefaults = () => {
      const c = getEl("quote-crop")?.value || "wheat";
      const z = getEl("quote-zone")?.value || "zone4";
      const bench = CROP_LOT_BENCHMARK[c] || CROP_LOT_BENCHMARK.wheat;
      const zInfo = ZONE_DEFAULT_COORDS[z] || ZONE_DEFAULT_COORDS.zone4;
      if (getEl("quote-modal")) getEl("quote-modal").value = String(Math.round(bench.msp * 1.02));
      if (getEl("quote-hub")) getEl("quote-hub").value = `${zInfo.district} Mandi`;
    };
    getEl("quote-crop")?.addEventListener("change", syncQuoteDefaults);
    getEl("quote-zone")?.addEventListener("change", syncQuoteDefaults);
    getEl("btn-export-ledger-csv")?.addEventListener("click", exportLedgerCsv);

    getEl("btn-create-cluster")?.addEventListener("click", async () => {
      const tok = getFpoToken();
      const code = (getEl("new-cluster-code")?.value || "").trim();
      const name = (getEl("new-cluster-name")?.value || "").trim();
      const target = parseInt(getEl("new-cluster-target")?.value || "30", 10);
      if (!tok || !code || !name) {
        showToast("Enter cluster code and name", "amber");
        return;
      }
      const res = await fetch("/api/v1/fpo/clusters", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          cluster_code: code,
          cluster_name: name,
          district: getEl("coord-district")?.value.trim() || "Ghazipur",
          state: "Uttar Pradesh",
          zone: "zone4",
          season_name: "Rabi",
          target_cohort_size: target,
          target_changed_decision_pct: 30.0,
        }),
      });
      if (res.ok) {
        const created = await res.json();
        showToast("Cluster created");
        window.refreshFpoPilotPanel(created.id);
      } else {
        showToast("Unable to create cluster", "red");
      }
    });

    getEl("btn-fpo-export-csv")?.addEventListener("click", async () => {
      const tok = getFpoToken();
      const clusterId = getEl("fpo-cluster-select")?.value;
      if (!tok || !clusterId) {
        showToast("Sign in as FPO coordinator and select a cluster first", "amber");
        return;
      }
      const res = await fetch(`/api/v1/fpo/clusters/${clusterId}/pilot-export?format=csv&anonymize=false`, {
        headers: { Authorization: `Bearer ${tok}` },
      });
      if (!res.ok) {
        showToast("Unable to export cluster report", "red");
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `khetsathi_cluster_${clusterId}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    });

    getEl("btn-close-assist")?.addEventListener("click", () => getEl("pilot-assisted-entry-drawer")?.classList.add("hidden"));

    getEl("btn-save-assist-outcome")?.addEventListener("click", async () => {
      const tok = getFpoToken();
      if (!tok || !activeAssistedEnrollmentId) return;
      const actUrea = parseFloat(getEl("assist-urea-bags")?.value || "0");
      const actDap = parseFloat(getEl("assist-dap-bags")?.value || "0");
      const yieldQ = parseFloat(getEl("assist-yield-q")?.value || "0");
      const price = parseFloat(getEl("assist-sale-price")?.value || "2585");
      const inputCost = parseFloat(getEl("assist-input-cost")?.value || "28000");
      const rawTags = (getEl("assist-decision-tags")?.value || "").split(",").map((s) => s.trim()).filter(Boolean);
      const channel = getEl("assist-channel")?.value || "mandi";
      const changed = Boolean(getEl("assist-changed-decision")?.checked);

      await fetch(`/api/v1/fpo/enrollments/${activeAssistedEnrollmentId}/fertilizer-ledger`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          habitual_urea_bags: 4.0,
          habitual_dap_bags: 2.0,
          habitual_mop_bags: 0.5,
          actual_urea_bags: actUrea,
          actual_dap_bags: actDap,
          actual_mop_bags: 0.5,
          notes: "Coordinator-assisted entry",
        }),
      });

      const outRes = await fetch(`/api/v1/fpo/enrollments/${activeAssistedEnrollmentId}/outcome`, {
        method: "PUT",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          actual_yield_q: yieldQ,
          sale_channel: channel,
          sale_price_inr_per_q: price,
          actual_input_cost_inr: inputCost,
          pkvy_subsidy_inr: channel === "organic" ? 10000 : 0,
          changed_input_decision: changed,
          decision_tags: rawTags,
          harvest_date: new Date().toISOString().slice(0, 10),
        }),
      });
      if (outRes.ok) {
        getEl("pilot-assisted-entry-drawer")?.classList.add("hidden");
        showToast("Assisted outcome saved");
        window.refreshFpoPilotPanel();
      } else {
        showToast("Unable to save farmer outcome", "red");
      }
    });

    getEl("btn-save-assist-alert")?.addEventListener("click", async () => {
      const tok = getFpoToken();
      if (!tok || !activeAssistedEnrollmentId) return;
      const res = await fetch(`/api/v1/fpo/enrollments/${activeAssistedEnrollmentId}/alert-compliance`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          alert_code: getEl("assist-alert-code")?.value || "rain_hold",
          alert_date: new Date().toISOString().slice(0, 10),
          compliance_status: getEl("assist-alert-status")?.value || "complied",
          trigger_source: "fpo_assimilation",
        }),
      });
      if (res.ok) showToast("Alert compliance logged");
      else showToast("Unable to log alert compliance", "red");
    });

    // Explicit Lot vs Cluster Cohort toggle
    getEl("btn-mode-lot")?.addEventListener("click", () => {
      fpoEntryMode = "lot";
      getEl("btn-mode-lot").className = "px-3.5 py-2 min-h-[44px] rounded-lg text-xs font-extrabold bg-emerald-800 text-white transition";
      getEl("btn-mode-pilot").className = "px-3.5 py-2 min-h-[44px] rounded-lg text-xs font-extrabold text-slate-700 transition";
    });
    getEl("btn-mode-pilot")?.addEventListener("click", () => {
      fpoEntryMode = "pilot";
      getEl("btn-mode-pilot").className = "px-3.5 py-2 min-h-[44px] rounded-lg text-xs font-extrabold bg-emerald-800 text-white transition";
      getEl("btn-mode-lot").className = "px-3.5 py-2 min-h-[44px] rounded-lg text-xs font-extrabold text-slate-700 transition";
    });

    // Zone baseline NPK auto-fill
    getEl("rec-zone")?.addEventListener("change", (e) => {
      const z = ZONE_DEFAULT_COORDS[e.target.value];
      if (!z) return;
      if (getEl("rec-n")) getEl("rec-n").value = z.n;
      if (getEl("rec-p")) getEl("rec-p").value = z.p;
      if (getEl("rec-k")) getEl("rec-k").value = z.k;
      if (getEl("rec-district") && !getEl("rec-district").value.trim()) {
        getEl("rec-district").value = z.district;
      }
    });

    // Onboard Farmer Record
    getEl("fpo-record-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const tok = getFpoToken();
      if (!tok) {
        showToast("Sign in as FPO coordinator first", "amber");
        return;
      }
      const zone = getEl("rec-zone")?.value || "zone4";
      const z = ZONE_DEFAULT_COORDS[zone] || ZONE_DEFAULT_COORDS.zone4;
      const body = {
        farmer_name: getEl("rec-farmer-name")?.value.trim(),
        village: getEl("rec-village")?.value.trim(),
        district: getEl("rec-district")?.value.trim() || z.district,
        zone,
        crop: getEl("rec-crop")?.value || "wheat",
        area_ha: parseFloat(getEl("rec-area")?.value || "1.0"),
        n_kg_ha: parseFloat(getEl("rec-n")?.value || String(z.n)),
        p_kg_ha: parseFloat(getEl("rec-p")?.value || String(z.p)),
        k_kg_ha: parseFloat(getEl("rec-k")?.value || String(z.k)),
        oc_pct: 0.45,
        ph: 7.4,
        lot_status: getEl("rec-lot-status")?.value || "pending_harvest",
        phone: (getEl("rec-phone")?.value || "").trim() || null,
      };

      if (!navigator.onLine) {
        enqueueOfflineAction({ url: "/api/v1/fpo/records", method: "POST", body });
        return;
      }

      try {
        const res = await fetch("/api/v1/fpo/records", {
          method: "POST",
          headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
          body: JSON.stringify(body),
        });
        if (!res.ok) {
          showToast("Failed to save farmer record", "red");
          return;
        }
        if (fpoEntryMode === "pilot") {
          const clusterId = getEl("fpo-cluster-select")?.value;
          if (clusterId) {
            await fetch(`/api/v1/fpo/clusters/${clusterId}/onboard-farmer`, {
              method: "POST",
              headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
              body: JSON.stringify({
                full_name: body.farmer_name,
                village: body.village,
                district: body.district,
                zone: body.zone,
                crop: body.crop,
                area_ha: body.area_ha,
                sowing_date: new Date().toISOString().slice(0, 10),
                season_name: "Rabi",
                phone: body.phone || "9000000000",
              }),
            });
          }
        }
        showToast("Farmer record saved");
        getEl("fpo-record-form").reset();
        refreshFpoLedger();
        window.refreshFpoPilotPanel();
      } catch (_) {
        enqueueOfflineAction({ url: "/api/v1/fpo/records", method: "POST", body });
      }
    });

    getEl("btn-refresh-ledger")?.addEventListener("click", refreshFpoLedger);

    // Spot Quote Form
    getEl("fpo-quote-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const tok = getFpoToken();
      if (!tok) {
        showToast("Sign in as FPO coordinator first", "amber");
        return;
      }
      const modalP = parseFloat(getEl("quote-modal")?.value || "2585");
      const cropVal = getEl("quote-crop")?.value || "wheat";
      const res = await fetch("/api/v1/fpo/mandi-prices/quote", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          crop: cropVal,
          zone: getEl("quote-zone")?.value || "zone4",
          market_hub: getEl("quote-hub")?.value.trim() || "Ghazipur Mandi",
          min_price_inr_per_q: Math.round(modalP * 0.95),
          modal_price_inr_per_q: modalP,
          max_price_inr_per_q: Math.round(modalP * 1.05),
        }),
      });
      if (res.ok) {
        showToast("Spot mandi quote published");
        refreshMandiPrices(cropVal);
      } else {
        showToast("Unable to publish quote", "red");
      }
    });

    // Field Event Form
    getEl("fpo-event-form")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const tok = getFpoToken();
      if (!tok) {
        showToast("Sign in as FPO coordinator first", "amber");
        return;
      }
      const res = await fetch("/api/v1/fpo/events", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${tok}` },
        body: JSON.stringify({
          district: getEl("event-district")?.value.trim() || "Ghazipur",
          crop: "wheat",
          event_type: getEl("event-type")?.value || "rain_hold",
          note: getEl("event-note")?.value.trim() || "",
        }),
      });
      if (res.ok) {
        showToast("Field alert logged");
        getEl("event-note").value = "";
        refreshFpoEvents();
      } else {
        showToast("Unable to log field alert", "red");
      }
    });

    // KhetMitra Voice Host
    window.KhetSathiVaaniHost = {
      getContext: () => ({
        page: "fpo_console",
        lang: getApiLang(),
        cluster_id: getEl("fpo-cluster-select")?.value || null,
      }),
    };
    getEl("btn-open-vaani")?.addEventListener("click", () => {
      window.KhetMitra?.open?.();
    });

    // Initial load (live ledger + live mandi + clusters if authenticated)
    refreshFpoLedger();
    refreshFpoPilotPanel();
    refreshMandiPrices("wheat");

    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  });
})();
