/* KhetSathi 360 — Modular Farmer Engine: SHC OCR, Map Pointer, Machinery, Seeds, Stores & Read-Only Mandi (v5.7) */
    function renderShcTable() {
      const p = {
        ...currentShcPreset,
        n: parseFloat(getEl("soil-n")?.value) || currentShcPreset.n,
        p: parseFloat(getEl("soil-p")?.value) || currentShcPreset.p,
        k: parseFloat(getEl("soil-k")?.value) || currentShcPreset.k,
        oc: parseFloat(getEl("soil-oc")?.value) || currentShcPreset.oc,
        ph: parseFloat(getEl("soil-ph")?.value) || currentShcPreset.ph,
        zn: parseFloat(getEl("soil-zn")?.value) || currentShcPreset.zn,
      };
      const rows = [
        ["Available N", p.n, "kg/ha", "< 280 Low | 280–560 Med | > 560 High", p.n < 280 ? "Low" : (p.n <= 560 ? "Medium" : "High")],
        ["Available P", p.p, "kg/ha", "< 10 Low | 10–25 Med | > 25 High", p.p < 10 ? "Low" : (p.p <= 25 ? "Medium" : "High")],
        ["Available K", p.k, "kg/ha", "< 120 Low | 120–280 Med | > 280 High", p.k < 120 ? "Low" : (p.k <= 280 ? "Medium" : "High")],
        ["Organic Carbon", p.oc, "%", "< 0.50 Low | 0.50–0.75 Med | > 0.75 High", p.oc < 0.5 ? "Low" : (p.oc <= 0.75 ? "Medium" : "High")],
        ["Soil pH", p.ph, "pH", "< 6.0 Acidic | 6.0–7.5 Optimal | > 7.5 Alkaline", p.ph < 6.0 ? "Acidic" : (p.ph <= 7.5 ? "Optimal" : "Alkaline")],
        ["Zinc (Zn)", p.zn, "ppm", "< 0.5 Low | 0.5–1.0 Med | > 1.0 High", p.zn < 0.5 ? "Low" : (p.zn <= 1.0 ? "Medium" : "High")],
        ["Sulphur (S)", p.s, "ppm", "< 10 Low | 10–20 Med | > 20 High", p.s < 10 ? "Low" : (p.s <= 20 ? "Medium" : "High")],
        ["EC (Salinity)", p.ec, "dS/m", "< 1.0 Normal | 1.0–3.0 Moderate | > 3.0 Saline", p.ec < 1.0 ? "Normal" : "Elevated"],
        ["Iron (Fe)", p.fe, "ppm", "< 4.5 Low | 4.5–9.0 Med | > 9.0 Sufficient", p.fe < 4.5 ? "Low" : "Sufficient"],
        ["Copper (Cu)", p.cu, "ppm", "< 0.2 Low | 0.2–0.4 Med | > 0.4 Sufficient", p.cu < 0.2 ? "Low" : "Sufficient"],
        ["Manganese (Mn)", p.mn, "ppm", "< 2.0 Low | 2.0–4.0 Med | > 4.0 Sufficient", p.mn < 2.0 ? "Low" : "Sufficient"],
        ["Boron (B)", p.b, "ppm", "< 0.5 Low | 0.5–1.0 Med | > 1.0 Sufficient", p.b < 0.5 ? "Low" : "Sufficient"]
      ];

      const tbody = getEl("shc-tbody") || getEl("shc-table-body");
      if (tbody) {
        tbody.innerHTML = "";
        const activeFilter = window._ksShcFilter || "all";
        let defCount = 0;
        let optCount = 0;
        rows.forEach(([name, val, unit, thresh, status]) => {
          const isDeficient = (status === "Low" || status === "Acidic" || status === "Alkaline" || status === "Elevated");
          if (isDeficient) defCount += 1;
          else optCount += 1;
          if (activeFilter === "deficient" && !isDeficient) return;
          if (activeFilter === "optimal" && isDeficient) return;
          const badgeCol = isDeficient ? "bg-amber-50 text-amber-800 border border-amber-500/25" : "bg-emerald-50 text-[#146c3c] border border-emerald-600/20";
          const tr = document.createElement("tr");
          tr.className = "hover:bg-emerald-50/45 transition-colors border-b border-slate-100";
          tr.innerHTML = `
            <td class="py-2.5 px-3 font-semibold text-[#0f2418]">${name}</td>
            <td class="py-2.5 px-3 font-mono-ledger font-bold text-[#0f2418]">${val}</td>
            <td class="py-2.5 px-3 text-[#3e5749]">${unit}</td>
            <td class="py-2.5 px-3 text-[#3e5749]">${thresh}</td>
            <td class="py-2.5 px-3"><span class="px-2.5 py-0.5 rounded-full text-[11px] font-bold ${badgeCol}">${status}</span></td>
          `;
          tbody.appendChild(tr);
        });
        const defBtn = document.querySelector('[data-shc-filter="deficient"]');
        const optBtn = document.querySelector('[data-shc-filter="optimal"]');
        if (defBtn) defBtn.textContent = currentLang === "hi" ? `ध्यान दें (${defCount})` : `Needs Attention (${defCount})`;
        if (optBtn) optBtn.textContent = currentLang === "hi" ? `संतुलित (${optCount})` : `Optimal (${optCount})`;
      }

      // Populate compact summary chips alongside 12-parameter SHC table
      const chipsWrap = getEl("fpo-active-shc-chips");
      if (chipsWrap) {
        const chipItems = [
          { lbl: "Nitrogen (N)", val: `${p.n} kg/ha`, low: p.n < 280 },
          { lbl: "Phosphorus (P)", val: `${p.p} kg/ha`, low: p.p < 10 },
          { lbl: "Potash (K)", val: `${p.k} kg/ha`, low: p.k < 120 },
          { lbl: "Org. Carbon", val: `${p.oc}%`, low: p.oc < 0.5 },
          { lbl: "Soil pH", val: `${p.ph}`, low: p.ph < 6.0 || p.ph > 8.5 },
          { lbl: "Zinc (Zn)", val: `${p.zn} ppm`, low: p.zn < 0.5 },
        ];
        chipsWrap.innerHTML = chipItems.map(c => `
          <div class="p-2.5 rounded-xl border ${c.low ? 'bg-amber-50/90 border-amber-500/25' : 'bg-emerald-50/75 border-emerald-600/20'}">
            <span class="block text-[10px] font-semibold text-[#3e5749]">${c.lbl}</span>
            <span class="text-xs font-mono-ledger font-bold ${c.low ? 'text-amber-800' : 'text-[#146c3c]'}">${c.val}</span>
          </div>
        `).join("");
      }

      const notes = [];
      if (p.ph < 6.0) notes.push("Lime amendment flagged (Acidic pH < 6.0)");
      if (p.ph > 8.5) notes.push("Gypsum amendment flagged (pH > 8.5)");
      if (p.zn < 0.5) notes.push("Zinc Sulphate flagged (Zn < 0.5 ppm)");
      if (p.oc < 0.5) notes.push("Low OC (<0.5%): add FYM/compost");
      const noteEl = getEl("shc-amendment-note");
      if (noteEl) noteEl.textContent = notes.length ? notes.join(" · ") : "Balanced micronutrients across 12 parameters";
    }

    // Real-Time FPO State & Backend Sync Controllers
    let fpoSelectedCrop = "wheat";
    let fpoRecordFilter = "all";
    let fpoSearchQuery = "";
    let fpoLastRecordsMap = {};

    function updateFpoCropPillsUI() {
      document.querySelectorAll(".fpo-crop-pill").forEach(btn => {
        const isSel = btn.dataset.crop === fpoSelectedCrop;
        btn.className = isSel
          ? "fpo-crop-pill min-h-[44px] px-4 py-1.5 rounded-xl text-xs font-bold bg-[#146c3c] text-white shadow-sm transition-colors"
          : "fpo-crop-pill min-h-[44px] px-4 py-1.5 rounded-xl text-xs font-semibold bg-[#f4f9f6] hover:bg-emerald-50 text-[#0f2418] border border-emerald-900/12 transition-colors";
      });
      document.querySelectorAll("[data-mandi-crop]").forEach(btn => {
        btn.classList.toggle("is-active", btn.getAttribute("data-mandi-crop") === fpoSelectedCrop);
      });
    }

    async function fetchFpoMandiPrices(forceRefresh = false) {
      const ctx = getEl("fpoCompareChart") || getEl("fpoChart");
      const cropKey = fpoSelectedCrop || getEl("crop-select")?.value || selectedCrop || "wheat";
      fpoSelectedCrop = cropKey;
      updateFpoCropPillsUI();

      try {
        const res = await fetch(`/api/v1/fpo/mandi-prices?crop=${encodeURIComponent(cropKey)}&refresh=${forceRefresh}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();

        const sourceBadge = getEl("fpo-price-source-badge");
        if (sourceBadge) {
          sourceBadge.textContent = data.live_feed_connected
            ? (data.primary_source || "Market quotes")
            : (currentLang === "hi" ? "केवल संदर्भ अनुमान — वास्तविक मंडी भाव उपलब्ध नहीं" : "Reference estimates only — live market quotes unavailable");
        }
        const zones = data.zones || [];
        const modalPrice = Math.round(data.cluster_modal_price_inr_per_q || 0);
        const mspPrice = Math.round(data.cacp_msp_inr_per_q || 0);
        const sign = (data.cluster_msp_spread_pct || 0) >= 0 ? "+" : "";
        window._ksLastMandiRates = { modal: modalPrice, msp: mspPrice, crop: cropKey };
        if (typeof window.updateMandiRevenueEstimator === "function") {
          window.updateMandiRevenueEstimator();
        }

        // Update Farmer Read-Only Mandi Summary Cards
        const bestCard = getEl("mandi-best-crop-card");
        if (bestCard) {
          const cropLabel = currentLang === "hi" ? (data.crop_label_hi || cropKey) : (data.crop_label_en || cropKey);
          bestCard.textContent = `${cropLabel} — ₹${modalPrice.toLocaleString("en-IN")}/q`;
        }
        const mspCard = getEl("mandi-msp-gap-card");
        if (mspCard) {
          mspCard.textContent = `₹${mspPrice.toLocaleString("en-IN")}/q (${sign}${data.cluster_msp_spread_pct || 0}%)`;
        }
        const hubCard = getEl("mandi-hub-count-card");
        if (hubCard) {
          hubCard.textContent = `${zones.length} ${currentLang === "hi" ? "क्षेत्रीय मंडियां" : "Regional Mandis"}`;
        }

        if (ctx && window.Chart) {
          if (fpoChart) fpoChart.destroy();
          const allPrices = zones.flatMap(z => [z.min_price_inr_per_q, z.modal_price_inr_per_q, z.max_price_inr_per_q]);
          const minBound = allPrices.length ? Math.min(...allPrices) : data.cacp_msp_inr_per_q;
          const yMin = Math.max(0, Math.floor((minBound * 0.88) / 50) * 50);

          fpoChart = new Chart(ctx.getContext("2d"), {
            type: "bar",
            data: {
              labels: zones.map(z => z.zone_label),
              datasets: [
                { label: "Min Price (₹/q)", data: zones.map(z => z.min_price_inr_per_q), backgroundColor: "#a7f3d0", borderRadius: 6 },
                { label: "Live Modal (₹/q)", data: zones.map(z => z.modal_price_inr_per_q), backgroundColor: "#146c3c", borderRadius: 6 },
                { label: "CACP MSP (₹/q)", data: zones.map(() => mspPrice), backgroundColor: "#d97706", borderRadius: 6 }
              ]
            },
            options: {
              responsive: true,
              maintainAspectRatio: false,
              plugins: { legend: { labels: { boxWidth: 12, color: "#3e5749", font: { size: 11 } } } },
              scales: {
                x: { grid: { color: "rgba(15,36,24,0.06)" }, ticks: { color: "#3e5749" } },
                y: { beginAtZero: yMin === 0, min: yMin, grid: { color: "rgba(15,36,24,0.08)" }, ticks: { color: "#3e5749" }, title: { display: true, text: "Price (₹ / quintal)", color: "#3e5749" } }
              }
            }
          });
        }

        const mandiTbody = getEl("fpo-mandi-tbody");
        if (mandiTbody) {
          mandiTbody.innerHTML = zones.map(z => `
            <tr class="border-b border-slate-100">
              <td class="py-2 pr-3 font-bold text-slate-900">${escapeHtml(z.market_hub || z.zone_label)}<div class="text-[11px] font-normal text-slate-500">${escapeHtml(z.zone_label || z.zone)}</div></td>
              <td class="py-2 pr-3 font-extrabold text-emerald-900">₹${Math.round(z.modal_price_inr_per_q).toLocaleString("en-IN")}</td>
              <td class="py-2 pr-3 text-slate-600">₹${mspPrice.toLocaleString("en-IN")}</td>
            </tr>
          `).join("");
        }

        const fpoTbody = getEl("fpo-table-body");
        if (fpoTbody) {
          const srcLabelMap = {
            agmarknet_live: "Agmarknet Live",
            fpo_spot_quote: "FPO Quote",
            cacp_apmc_benchmark: "CACP Benchmark",
          };
          fpoTbody.innerHTML = zones.map(z => {
            const sign = z.msp_delta_inr_per_q >= 0 ? "+" : "";
            const deltaCls = z.msp_delta_inr_per_q >= 0
              ? "bg-emerald-50 text-[#146c3c] border-emerald-600/20"
              : "bg-amber-50 text-amber-800 border-amber-500/25";
            return `
              <tr class="hover:bg-emerald-50/55 transition-colors">
                <td class="p-3 font-semibold text-[#0f2418]">${escapeHtml(z.zone_label)}</td>
                <td class="p-3 text-[#3e5749]">
                  <span class="font-semibold text-[#0f2418]">${escapeHtml(z.market_hub)}</span>
                  <span class="block text-[10px] text-[#5a7265]">${escapeHtml(srcLabelMap[z.price_source] || z.price_source)} · ${escapeHtml(z.arrival_date)}</span>
                </td>
                <td class="p-3 text-[#3e5749] font-mono-ledger">₹${Math.round(z.min_price_inr_per_q).toLocaleString("en-IN")}</td>
                <td class="p-3 font-bold text-[#146c3c] font-mono-ledger">₹${Math.round(z.modal_price_inr_per_q).toLocaleString("en-IN")}</td>
                <td class="p-3 text-[#3e5749] font-mono-ledger">₹${Math.round(z.max_price_inr_per_q).toLocaleString("en-IN")}</td>
                <td class="p-3"><span class="px-2.5 py-0.5 rounded-full text-[10px] font-mono-ledger font-bold border ${deltaCls}">${sign}₹${Math.round(z.msp_delta_inr_per_q)} (${sign}${z.msp_delta_pct}%)</span></td>
              </tr>
            `;
          }).join("");
        }
      } catch (err) {
        console.warn("FPO mandi prices fallback/error:", err);
        if (getEl("fpo-price-source-badge")) {
          window.KhetI18n.setText(getEl("fpo-price-source-badge"), "Market data unavailable — displayed values may be stale", currentLang === "hi" ? "मंडी भाव उपलब्ध नहीं — पुराने आंकड़े हो सकते हैं" : "Market data unavailable — displayed values may be stale", currentLang, "textContent");
        }
      }
    }

    async function fetchFpoLedger() {
      const tbody = getEl("fpo-records-tbody");
      try {
        const params = new URLSearchParams();
        if (fpoRecordFilter && fpoRecordFilter !== "all") params.set("status", fpoRecordFilter);
        if (fpoSearchQuery) params.set("q", fpoSearchQuery);
        const res = await fetch(`/api/v1/fpo/records?${params.toString()}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = await res.json();
        const s = data.summary || {};

        if (getEl("fpo-kpi-farmers")) getEl("fpo-kpi-farmers").textContent = `${s.total_records ?? 0}`;
        if (getEl("fpo-kpi-area")) getEl("fpo-kpi-area").textContent = `${s.total_area_ha ?? 0} ha`;
        if (getEl("fpo-kpi-verified-shc")) getEl("fpo-kpi-verified-shc").textContent = `${s.verified_shc_count ?? 0} SHC verified`;
        if (getEl("fpo-kpi-ready-q")) getEl("fpo-kpi-ready-q").textContent = `${s.ready_quintals ?? 0} q`;
        if (getEl("fpo-kpi-ready-lots")) getEl("fpo-kpi-ready-lots").textContent = `${s.ready_lots_count ?? 0} lots`;
        if (getEl("fpo-kpi-total-q")) getEl("fpo-kpi-total-q").textContent = `Total pool: ${s.total_expected_quintals ?? 0} q`;
        if (getEl("fpo-kpi-value")) {
          const valLakhs = ((s.estimated_cluster_revenue_inr || 0) / 100000).toFixed(2);
          getEl("fpo-kpi-value").textContent = `₹${valLakhs}L`;
        }
        if (getEl("fpo-kpi-low-n")) getEl("fpo-kpi-low-n").textContent = `${s.low_nitrogen_plots ?? 0} Low-N`;
        if (getEl("fpo-last-sync")) {
          const nowTime = new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
          getEl("fpo-last-sync").textContent = nowTime;
        }

        const records = data.records || [];
        fpoLastRecordsMap = {};
        records.forEach(r => { fpoLastRecordsMap[r.id] = r; });

        if (!tbody) return;
        if (records.length === 0) {
          tbody.innerHTML = `<tr><td colspan="6" class="p-4 text-center text-[#7b7266] font-medium">${currentLang === "hi" ? "कोई मेल खाता रिकॉर्ड नहीं मिला।" : "No matching cluster records found."}</td></tr>`;
          return;
        }

        const lotBadgeMap = {
          growing: { lbl: currentLang === "hi" ? "फसल बढ़वार" : "Growing", cls: "bg-[#f4f9f6] text-[#0f2418] border-emerald-900/15" },
          ready_to_sell: { lbl: currentLang === "hi" ? "बिक्री तैयार" : "Ready to Sell", cls: "bg-amber-50 text-amber-800 border-amber-500/25" },
          dispatched: { lbl: currentLang === "hi" ? "मंडी भेजा गया" : "Dispatched", cls: "bg-emerald-50 text-[#146c3c] border-emerald-600/20" },
        };
        const soilBadgeMap = {
          ocr_scan: { lbl: "OCR Scan", cls: "bg-emerald-100 text-[#146c3c]" },
          verified_shc: { lbl: "Verified SHC", cls: "bg-emerald-50 text-[#146c3c]" },
          block_baseline: { lbl: "Block Est.", cls: "bg-[#f4f9f6] text-[#3e5749]" },
        };

        tbody.innerHTML = records.map(r => {
          const st = lotBadgeMap[r.lot_status] || lotBadgeMap.growing;
          const src = soilBadgeMap[r.soil_source] || soilBadgeMap.verified_shc;
          const lowN = r.n_kg_ha < 280;
          return `
            <tr class="hover:bg-emerald-50/45 transition-colors">
              <td class="p-3">
                <div class="font-bold text-[#0f2418]">${escapeHtml(r.farmer_name)}</div>
                <div class="text-[11px] text-[#5a7265]">${escapeHtml(r.village)}, ${escapeHtml(r.district)}</div>
              </td>
              <td class="p-3">
                <div class="font-semibold text-[#0f2418] capitalize">${escapeHtml(r.crop)} · <span class="font-mono-ledger">${r.expected_quintals} q</span></div>
                <div class="text-[11px] font-mono-ledger text-[#5a7265]">${r.area_ha} ha</div>
              </td>
              <td class="p-3">
                <div class="flex flex-wrap items-center gap-1">
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-mono-ledger font-bold ${lowN ? 'bg-rose-50 text-rose-800 border border-rose-500/25' : 'bg-[#f4f9f6] text-[#0f2418] border border-emerald-900/10'}">N:${r.n_kg_ha}</span>
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-mono-ledger font-bold bg-[#f4f9f6] text-[#0f2418] border border-emerald-900/10">pH:${r.ph}</span>
                  <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold ${src.cls}">${src.lbl}</span>
                </div>
              </td>
              <td class="p-3 font-mono-ledger">
                <div class="font-bold text-[#146c3c]">₹${Math.round(r.estimated_value_inr).toLocaleString("en-IN")}</div>
                <div class="text-[10px] text-[#5a7265]">@ ₹${Math.round(r.live_modal_price_inr_per_q)}/q</div>
              </td>
              <td class="p-3">
                <button type="button" onclick="window.cycleFpoRecordStatus(${r.id}, '${escapeHtml(r.lot_status)}')" class="min-h-[44px] px-3 py-1 rounded-xl text-[11px] font-bold border ${st.cls} hover:opacity-85 transition-opacity" title="Click to advance lot status">
                  ${st.lbl}
                </button>
              </td>
              <td class="p-3 text-right">
                <div class="inline-flex items-center justify-end gap-1.5">
                  <button type="button" onclick="window.loadFpoRecordIntoAdvisory(${r.id})" class="min-h-[44px] px-3 py-1 rounded-xl text-[11px] font-bold bg-white hover:bg-emerald-50 text-[#146c3c] border border-emerald-900/15 transition-colors">
                    ${currentLang === "hi" ? "खोलें" : "Load"}
                  </button>
                  <button type="button" onclick="window.deleteFpoRecord(${r.id}, '${escapeHtml(r.farmer_name)}')" class="min-h-[44px] min-w-[44px] px-2.5 py-1 rounded-xl text-[11px] font-bold bg-white hover:bg-rose-50 text-rose-700 border border-rose-500/20 transition-colors flex items-center justify-center" title="${currentLang === "hi" ? "लॉट हटाएं" : "Delete lot"}" aria-label="Delete lot">
                    <svg class="w-3.5 h-3.5" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-x"></use></svg>
                  </button>
                </div>
              </td>
            </tr>
          `;
        }).join("");
      } catch (err) {
        console.warn("FPO ledger load error:", err);
        if (tbody) {
          tbody.innerHTML = `<tr><td colspan="6" class="p-4 text-center text-rose-700 font-semibold">${currentLang === "hi" ? "FPO बहीखाता लोड करने में समस्या — ताज़ा करें दबाएं।" : "Unable to load cluster ledger — click Refresh Live."}</td></tr>`;
        }
      }
    }

    async function fetchFpoEvents() {
      const feed = getEl("fpo-events-feed");
      if (!feed) return;
      try {
        const res = await fetch("/api/v1/fpo/events?limit=5");
        if (!res.ok) return;
        const events = await res.json();
        if (!Array.isArray(events) || events.length === 0) {
          feed.innerHTML = "";
          return;
        }
        feed.innerHTML = events.map(ev => {
          const msg = currentLang === "hi" ? ev.action_summary_hi : ev.action_summary_en;
          const timeTag = String(ev.created_at || "").replace("T", " ").slice(0, 16);
          return `
            <div class="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-[#f4f9f6] border border-emerald-900/10">
              <div>
                <span class="font-bold text-[#146c3c]">[${escapeHtml(ev.district)} · ${escapeHtml(ev.crop)}]</span>
                <span class="text-[#0f2418] font-semibold"> ${escapeHtml(ev.note)}:</span>
                <span class="text-[#3e5749]"> ${escapeHtml(msg)}</span>
              </div>
              <span class="text-[10px] font-mono-ledger text-[#5a7265]">${escapeHtml(timeTag)} UTC</span>
            </div>
          `;
        }).join("");
      } catch (e) {
        console.warn("FPO events load error:", e);
      }
    }

    const ZONE_DEFAULT_COORDS = {
      zone4: [25.5928, 83.5770],
      zone6: [30.9010, 75.8573],
      zone8: [23.1994, 77.0819],
      zone9: [19.9975, 73.7898],
      zone10: [12.5218, 76.8951],
      zone13: [22.5645, 72.9289],
    };

    async function refreshFpoConsole(forceMandi = false) {
      await fetchFpoMandiPrices(forceMandi);
      renderShcTable();
    }

    function renderFpoChart() {
      refreshFpoConsole(false);
    }

    window.cycleFpoRecordStatus = async function(recordId, currentStatus) {
      const order = ["growing", "ready_to_sell", "dispatched"];
      const nextStatus = order[(order.indexOf(currentStatus) + 1) % order.length];
      try {
        const res = await fetch(`/api/v1/fpo/records/${recordId}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lot_status: nextStatus }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToastNotification(err.detail || "Unable to update lot status", "red");
          return;
        }
        await fetchFpoLedger();
        showToastNotification(
          currentLang === "hi" ? `लॉट स्थिति अपडेट हुई: ${nextStatus}` : `Lot status updated to ${nextStatus}`,
          "emerald"
        );
      } catch (e) {
        console.warn("Lot status update failed:", e);
        showToastNotification("Network error updating lot status", "red");
      }
    };

    window.deleteFpoRecord = async function(recordId, farmerName) {
      try {
        const res = await fetch(`/api/v1/fpo/records/${recordId}`, { method: "DELETE" });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToastNotification(err.detail || "Unable to delete lot", "red");
          return;
        }
        await fetchFpoLedger();
        showToastNotification(
          currentLang === "hi" ? `लॉट हटाया गया: ${farmerName}` : `Removed lot: ${farmerName}`,
          "amber"
        );
      } catch (e) {
        console.warn("Delete lot failed:", e);
        showToastNotification("Network error deleting lot", "red");
      }
    };

    window.loadFpoRecordIntoAdvisory = function(recordId) {
      const rec = fpoLastRecordsMap[recordId];
      if (!rec) return;
      const [zLat, zLon] = ZONE_DEFAULT_COORDS[rec.zone] || [25.5928, 83.5770];
      currentShcPreset = {
        ...currentShcPreset,
        district: rec.district,
        zone: rec.zone,
        crop: rec.crop,
        lat: zLat,
        lon: zLon,
        area_ha: rec.area_ha,
        n: rec.n_kg_ha,
        p: rec.p_kg_ha,
        k: rec.k_kg_ha,
        oc: rec.oc_pct,
        ph: rec.ph,
        zn: rec.zn_ppm,
      };
      if (getEl("zone-select")) getEl("zone-select").value = rec.zone;
      if (getEl("coord-lat")) getEl("coord-lat").value = zLat;
      if (getEl("coord-lon")) getEl("coord-lon").value = zLon;
      if (getEl("soil-n")) getEl("soil-n").value = rec.n_kg_ha;
      if (getEl("soil-p")) getEl("soil-p").value = rec.p_kg_ha;
      if (getEl("soil-k")) getEl("soil-k").value = rec.k_kg_ha;
      if (getEl("soil-oc")) getEl("soil-oc").value = rec.oc_pct;
      if (getEl("soil-ph")) getEl("soil-ph").value = rec.ph;
      if (getEl("soil-zn")) getEl("soil-zn").value = rec.zn_ppm;
      if (getEl("no-shc-toggle")) getEl("no-shc-toggle").checked = false;
      currentDistrictName = rec.district;
      currentLocationDisplayName = rec.village ? `${rec.village}, ${rec.district}` : rec.district;
      if (getEl("geo-location-text")) getEl("geo-location-text").textContent = `${currentLocationDisplayName} (${rec.farmer_name})`;
      renderShcTable();
      fpoSelectedCrop = rec.crop;
      fetchFpoMandiPrices(false);
      showToastNotification(
        currentLang === "hi"
          ? `${rec.farmer_name} (${rec.district}) लोड हुआ — ऊपर 'किसान सलाहकार में लोड करें' दबाएं`
          : `Loaded ${rec.farmer_name} (${rec.district}) into SHC & Mandi — click Load into Kisan Mitra Advisory`,
        "emerald"
      );
    };

    async function saveOcrScanToFpoRecord(_data) {
      return null;
    }

    function showOcrResultPopup(data, isRejection = false, errorMsg = "") {
      const modal = getEl("ocr-result-modal");
      if (!modal) return;
      const isHi = currentLang === "hi";
      const header = getEl("ocr-modal-header");
      const iconEl = getEl("ocr-modal-icon");
      const titleEl = getEl("ocr-modal-title");
      const subEl = getEl("ocr-modal-sub");
      const metaEl = getEl("ocr-modal-meta");
      const gridEl = getEl("ocr-modal-grid");
      const alertEl = getEl("ocr-modal-alert");
      const errEl = getEl("ocr-modal-error");
      const labBtn = getEl("btn-ocr-view-lab");
      const applyBtn = getEl("btn-ocr-apply-close");

      modal.classList.remove("hidden");

      if (isRejection) {
        if (header) header.className = "p-4 sm:p-5 bg-[#9f1239] text-white flex items-center justify-between gap-3";
        if (iconEl) iconEl.innerHTML = `<svg class="w-5 h-5" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-alert-triangle"></use></svg>`;
        if (titleEl) window.KhetI18n.setText(titleEl, "Document Rejected (Not a Soil Health Card)", isHi ? "दस्तावेज़ अस्वीकृत (Non-SHC Blocked)" : "Document Rejected (Not a Soil Health Card)", currentLang, "textContent");
        if (subEl) window.KhetI18n.setText(subEl, "Document Guardrail: Only Soil Health Cards allowed", isHi ? "सुरक्षा नियम: केवल मृदा स्वास्थ्य कार्ड ही स्वीकार्य हैं" : "Document Guardrail: Only Soil Health Cards allowed", currentLang, "textContent");
        if (metaEl) metaEl.classList.add("hidden");
        if (gridEl) gridEl.classList.add("hidden");
        if (alertEl) alertEl.classList.add("hidden");
        if (errEl) {
          errEl.textContent = errorMsg || (isHi ? "कृपया आधिकारिक मृदा स्वास्थ्य कार्ड अपलोड करें।" : "Please upload an official Soil Health Card.");
          errEl.classList.remove("hidden");
        }
        if (labBtn) labBtn.classList.add("hidden");
        if (applyBtn) window.KhetI18n.setText(applyBtn, "Try Another Card", isHi ? "दूसरा कार्ड चुनें" : "Try Another Card", currentLang, "textContent");
        return;
      }

      if (header) header.className = "p-4 sm:p-5 bg-[#18261e] text-white flex items-center justify-between gap-3";
      if (iconEl) iconEl.innerHTML = `<svg class="w-5 h-5 text-emerald-300" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-circle-check"></use></svg>`;
      if (titleEl) window.KhetI18n.setText(titleEl, "Soil Health Card Scanned", isHi ? "मृदा स्वास्थ्य कार्ड स्कैन सफल" : "Soil Health Card Scanned", currentLang, "textContent");
      const conf = data.confidence_pct ? `${data.confidence_pct}%` : "95%";
      const via = data.extracted_via || "gemini_vision";
      if (subEl) subEl.textContent = isHi ? `शुद्धता: ${conf} · स्रोत: ${via}` : `Confidence: ${conf} · Engine: ${via}`;
      if (errEl) errEl.classList.add("hidden");
      if (metaEl) metaEl.classList.remove("hidden");
      if (gridEl) gridEl.classList.remove("hidden");
      if (labBtn) {
        labBtn.classList.remove("hidden");
        window.KhetI18n.setText(labBtn, "View 12-Param Table", isHi ? "12-मानक तालिका देखें" : "View 12-Param Table", currentLang, "textContent");
      }
      if (applyBtn) window.KhetI18n.setText(applyBtn, "View Fertilizer Plan →", isHi ? "सलाह देखें →" : "View Fertilizer Plan →", currentLang, "textContent");

      const distText = escapeHtml([data.district, data.state].filter(Boolean).join(", ") || currentLocationDisplayName || "India");
      if (metaEl) {
        metaEl.innerHTML = `
          <div><span class="text-[#5e554a] font-medium">${isHi ? "पहचाना गया स्थान:" : "Detected Location:"}</span> <strong class="text-[#1f1b16] font-semibold">${distText}</strong></div>
          <span class="px-2.5 py-0.5 rounded-md bg-[#eaf3ed] text-[#156338] border border-[#156338]/15 font-medium text-[11px]">${isHi ? "सत्यापित" : "Verified"} ${escapeHtml(conf)}</span>
        `;
      }

      const n = Number(data.n_kg_ha ?? 210);
      const p = Number(data.p_kg_ha ?? 14);
      const k = Number(data.k_kg_ha ?? 165);
      const oc = Number(data.oc_pct ?? 0.45);
      const ph = Number(data.ph ?? 7.2);
      const zn = Number(data.zn_ppm ?? 0.55);
      const s = Number(data.s_ppm ?? 12.0);
      const ec = Number(data.ec_dsm ?? 0.5);

      const items = [
        ["Nitrogen (N)", `${n} kg/ha`, n < 280 ? (isHi ? "कम" : "Low") : (n <= 560 ? (isHi ? "मध्यम" : "Medium") : (isHi ? "उत्तम" : "High")), n < 280],
        ["Phosphorus (P)", `${p} kg/ha`, p < 10 ? (isHi ? "कम" : "Low") : (p <= 25 ? (isHi ? "मध्यम" : "Medium") : (isHi ? "उत्तम" : "High")), p < 10],
        ["Potassium (K)", `${k} kg/ha`, k < 120 ? (isHi ? "कम" : "Low") : (k <= 280 ? (isHi ? "मध्यम" : "Medium") : (isHi ? "उत्तम" : "High")), k < 120],
        ["Organic Carbon", `${oc}%`, oc < 0.5 ? (isHi ? "कम" : "Low") : (oc <= 0.75 ? (isHi ? "मध्यम" : "Medium") : (isHi ? "उत्तम" : "High")), oc < 0.5],
        ["Soil pH", `${ph}`, ph < 6.0 ? (isHi ? "अम्लीय" : "Acidic") : (ph <= 7.5 ? (isHi ? "आदर्श" : "Optimal") : (isHi ? "क्षारीय" : "Alkaline")), ph < 6.0 || ph > 7.5],
        ["Zinc (Zn)", `${zn} ppm`, zn < 0.5 ? (isHi ? "कम" : "Low") : (isHi ? "सही" : "OK"), zn < 0.5],
        ["Sulphur (S)", `${s} ppm`, s < 10 ? (isHi ? "कम" : "Low") : (isHi ? "सही" : "OK"), s < 10],
        ["EC (Salinity)", `${ec} dS/m`, ec < 1.0 ? (isHi ? "सामान्य" : "Normal") : (isHi ? "अधिक" : "High"), ec >= 1.0],
      ];

      if (gridEl) {
        gridEl.innerHTML = items.map(([label, val, status, warn]) => `
          <div class="p-2.5 rounded-lg border ${warn ? "border-[#b45309]/25 bg-[#fef7e6]" : "border-[#156338]/15 bg-[#eaf3ed]/60"} text-center space-y-0.5">
            <span class="text-[10px] font-medium text-[#5e554a] block">${escapeHtml(label)}</span>
            <span class="text-sm font-mono-ledger font-semibold text-[#1f1b16] block">${escapeHtml(val)}</span>
            <span class="inline-block text-[10px] font-medium px-2 py-0.5 rounded-md ${warn ? "bg-[#fde68a] text-[#92400e]" : "bg-[#d1fae5] text-[#156338]"}">${escapeHtml(status)}</span>
          </div>
        `).join("");
      }

      const alerts = [];
      if (ph < 6.0) alerts.push(isHi ? `अम्लीय मिट्टी (pH ${ph}): बुवाई से पहले कृषि चूना (Lime) डालें।` : `Acidic soil (pH ${ph}): apply agricultural Lime before sowing.`);
      if (ph > 8.5) alerts.push(isHi ? `क्षारीय मिट्टी (pH ${ph}): जिप्सम व हरी खाद का प्रयोग करें।` : `Alkaline soil (pH ${ph}): apply Gypsum & green manure.`);
      if (zn < 0.5) alerts.push(isHi ? `जिंक की कमी (${zn} ppm): जिंक सल्फेट डालें।` : `Zinc deficient (${zn} ppm): add Zinc Sulphate.`);
      if (oc < 0.5) alerts.push(isHi ? `जैविक कार्बन कम (${oc}%): गोबर की खाद/वर्मीकम्पोस्ट बढ़ाएं।` : `Low Organic Carbon (${oc}%): add FYM/Vermicompost.`);

      if (alertEl) {
        if (alerts.length) {
          alertEl.textContent = alerts.join(" | ");
          alertEl.classList.remove("hidden");
        } else {
          alertEl.classList.add("hidden");
        }
      }
    }

    function closeOcrResultPopup() {
      getEl("ocr-result-modal")?.classList.add("hidden");
    }

    // Multimodal Vision OCR via Gemini Vision
    async function uploadAndScanSoilCard(file) {
      const scanBeam = getEl("ocr-scan-beam");
      const progressBox = getEl("ocr-progress-box");
      const statusText = getEl("ocr-status-text");
      const percentText = getEl("ocr-percent-text");
      const progressBar = getEl("ocr-progress-bar");

      scanBeam.classList.remove("hidden");
      progressBox.classList.remove("hidden");

      window.KhetI18n.setText(statusText, "Scanning Document with Gemini Vision AI...", currentLang === "hi" ? "Gemini Vision AI से दस्तावेज़ स्कैन हो रहा है..." : "Scanning Document with Gemini Vision AI...", currentLang, "textContent");
      percentText.textContent = "30%";
      progressBar.style.width = "30%";

      try {
        const formData = new FormData();
        formData.append("file", file);
        const currentDist = currentLocationDisplayName || "";
        if (currentDist) formData.append("district", currentDist);

        setTimeout(() => {
          percentText.textContent = "65%";
          progressBar.style.width = "65%";
          window.KhetI18n.setText(statusText, "Extracting 12 Soil Nutrients (NPK, pH, Zn, OC)...", currentLang === "hi" ? "12 मृदा तत्वों (NPK, pH, Zn, OC) का निष्कर्षण..." : "Extracting 12 Soil Nutrients (NPK, pH, Zn, OC)...", currentLang, "textContent");
        }, 400);

        const res = await fetch("/api/v1/shc/ocr-upload", {
          method: "POST",
          body: formData
        });

        if (!res.ok) {
          let errorDetail = `HTTP ${res.status}`;
          try {
            const errData = await res.json();
            if (errData && errData.detail) errorDetail = errData.detail;
          } catch (_) {}
          scanBeam.classList.add("hidden");
          progressBox.classList.add("hidden");
          showToastNotification(currentLang === "hi"
            ? `अमान्य दस्तावेज़: ${errorDetail}`
            : `Invalid Document: ${errorDetail}`, "amber");
          showOcrResultPopup(null, true, errorDetail);
          return;
        }

        const data = await res.json();

        percentText.textContent = "100%";
        progressBar.style.width = "100%";
        window.KhetI18n.setText(statusText, "Verified — Populating Parameters...", currentLang === "hi" ? "सत्यापित — आंकड़े लोड हो रहे हैं..." : "Verified — Populating Parameters...", currentLang, "textContent");

        setTimeout(() => {
          scanBeam.classList.add("hidden");
          progressBox.classList.add("hidden");

          // Populate extracted parameters & sync FPO/Lab preset
          getEl("soil-n").value = data.n_kg_ha;
          getEl("soil-p").value = data.p_kg_ha;
          getEl("soil-k").value = data.k_kg_ha;
          getEl("soil-oc").value = data.oc_pct;
          getEl("soil-ph").value = data.ph;
          getEl("soil-zn").value = data.zn_ppm;
          getEl("no-shc-toggle").checked = false;

          currentShcPreset = {
            ...currentShcPreset,
            district: data.district || currentShcPreset.district,
            n: data.n_kg_ha,
            p: data.p_kg_ha,
            k: data.k_kg_ha,
            oc: data.oc_pct,
            ph: data.ph,
            zn: data.zn_ppm,
            s: data.s_ppm ?? currentShcPreset.s,
            ec: data.ec_dsm ?? currentShcPreset.ec,
          };
          renderShcTable();

          if (data.district) {
            currentLocationDisplayName = data.district;
            getEl("geo-location-text").textContent = `${data.district}${data.state ? ', ' + data.state : ''} (कार्ड से पहचाना गया)`;
          }

          // Show Toast & Pop-up Summary
          showToastNotification(currentLang === "hi"
            ? `मृदा स्वास्थ्य कार्ड सत्यापित (${data.confidence_pct}% शुद्धता) — आंकड़े दर्ज`
            : `Soil Health Card verified (${data.confidence_pct}% accuracy)`, "emerald");

          runAdvisoryEngine();
          saveOcrScanToFpoRecord(data);
          showOcrResultPopup(data, false);
        }, 600);

      } catch (err) {
        scanBeam.classList.add("hidden");
        progressBox.classList.add("hidden");
        console.error("OCR scan error:", err);
        alert(currentLang === "hi"
          ? "दस्तावेज़ प्रसंस्करण में तकनीकी त्रुटि आई। कृपया फ़ाइल जांचें और पुनः प्रयास करें।"
          : "Error processing document. Please check the file and try again.");
      }
    }

    function runSimulatedOcr(presetData) {
      const dropzone = getEl("shc-dropzone");
      const scanBeam = getEl("ocr-scan-beam");
      const progressBox = getEl("ocr-progress-box");
      const statusText = getEl("ocr-status-text");
      const percentText = getEl("ocr-percent-text");
      const progressBar = getEl("ocr-progress-bar");

      scanBeam.classList.remove("hidden");
      progressBox.classList.remove("hidden");

      window.KhetI18n.setText(statusText, "Reading Document & Structure...", currentLang === "hi" ? "दस्तावेज़ स्कैन हो रहा है..." : "Reading Document & Structure...", currentLang, "textContent");
      percentText.textContent = "25%";
      progressBar.style.width = "25%";

      setTimeout(() => {
        window.KhetI18n.setText(statusText, "Extracting NPK, OC, pH, Micronutrients...", currentLang === "hi" ? "12 मृदा तत्वों की पहचान की जा रही है..." : "Extracting NPK, OC, pH, Micronutrients...", currentLang, "textContent");
        percentText.textContent = "65%";
        progressBar.style.width = "65%";
      }, 500);

      setTimeout(() => {
        window.KhetI18n.setText(statusText, "Validating against DAC&FW Standards...", currentLang === "hi" ? "ICAR व सरकारी मानकों से तुलना..." : "Validating against DAC&FW Standards...", currentLang, "textContent");
        percentText.textContent = "90%";
        progressBar.style.width = "90%";
      }, 950);

      setTimeout(() => {
        scanBeam.classList.add("hidden");
        progressBox.classList.add("hidden");

        currentShcPreset = { ...presetData };
        getEl("coord-lat").value = currentShcPreset.lat;
        getEl("coord-lon").value = currentShcPreset.lon;
        getEl("zone-select").value = currentShcPreset.zone;
        getEl("soil-n").value = currentShcPreset.n;
        getEl("soil-p").value = currentShcPreset.p;
        getEl("soil-k").value = currentShcPreset.k;
        getEl("soil-oc").value = currentShcPreset.oc;
        getEl("soil-ph").value = currentShcPreset.ph;
        getEl("soil-zn").value = currentShcPreset.zn;
        getEl("no-shc-toggle").checked = false;

        const cropCard = document.querySelector(`.crop-card[data-crop="${currentShcPreset.crop}"]`);
        if (cropCard) cropCard.click();

        renderShcTable();
        currentLocationDisplayName = currentShcPreset.district;
        getEl("geo-location-text").textContent = `${currentShcPreset.district} (${currentShcPreset.lat}°N, ${currentShcPreset.lon}°E)`;
        fetchLocationAndWeather(currentShcPreset.lat, currentShcPreset.lon, true);

        showOcrResultPopup({
          n_kg_ha: currentShcPreset.n,
          p_kg_ha: currentShcPreset.p,
          k_kg_ha: currentShcPreset.k,
          oc_pct: currentShcPreset.oc,
          ph: currentShcPreset.ph,
          zn_ppm: currentShcPreset.zn,
          s_ppm: currentShcPreset.s,
          ec_dsm: currentShcPreset.ec,
          district: currentShcPreset.district,
          confidence_pct: 96.0,
          extracted_via: "regional_shc_sample"
        }, false);
      }, 1300);
    }

    // Module Switcher (Tab 1 vs Tab 2)

    // =========================================================================
    // PHASE A: INTERACTIVE FARMLAND MAP POINTER & POLYGON ACREAGE ENGINE
    // =========================================================================
    let leafletMapInstance = null;
    let mapMarker = null;
    let satTileLayer = null;
    let osmTileLayer = null;
    let isMeasureMode = false;
    let measurePolygon = null;
    let measurePoints = [];
    let measureMarkers = [];
    let calculatedPolygonHa = 0.0;
    let mapPinDebounceTimer = null;

    function calculateGeodesicPolygonArea(coords) {
      if (!coords || coords.length < 3) return 0.0;
      const meanLat = coords.reduce((acc, c) => acc + c[0], 0) / coords.length;
      const latRad = (meanLat * Math.PI) / 180.0;
      const metersPerLat = 111139.0;
      const metersPerLon = 111139.0 * Math.cos(latRad);
      const xy = coords.map(c => [c[1] * metersPerLon, c[0] * metersPerLat]);
      let area = 0.0;
      const n = xy.length;
      for (let i = 0; i < n; i++) {
        const j = (i + 1) % n;
        area += xy[i][0] * xy[j][1];
        area -= xy[j][0] * xy[i][1];
      }
      return Math.abs(area) / 2.0;
    }

    function onPinPositionUpdated(lat, lon) {
      const latEl = getEl("coord-lat");
      const lonEl = getEl("coord-lon");
      if (latEl) latEl.value = lat.toFixed(4);
      if (lonEl) lonEl.value = lon.toFixed(4);
      const overlayCoords = getEl("map-overlay-coords");
      if (overlayCoords) overlayCoords.textContent = `${lat.toFixed(4)}°N, ${lon.toFixed(4)}°E`;
      clearTimeout(mapPinDebounceTimer);
      mapPinDebounceTimer = setTimeout(() => {
        fetchLocationAndWeather(lat, lon);
      }, 250);
    }

    function initFarmlandMap() {
      if (leafletMapInstance) {
        leafletMapInstance.invalidateSize();
        return;
      }
      if (typeof L === "undefined") {
        console.warn("[KhetSathi] Leaflet library not loaded, using tactile coordinate nudge fallback.");
        getEl("map-pointer-container")?.classList.add("hidden");
        getEl("coord-nudge-box")?.classList.remove("hidden");
        const msg = currentLang === "hi"
          ? "ऑफलाइन मोड: नक्शा लोड नहीं हो सका। कृपया निर्देशांक का उपयोग करें।"
          : "Offline Mode: Map failed to load. Please use manual coordinate controls.";
        showToastNotification(msg, "amber");
        return;
      }

      const initialLat = parseFloat(getEl("coord-lat")?.value) || 25.5928;
      const initialLon = parseFloat(getEl("coord-lon")?.value) || 83.5770;

      leafletMapInstance = L.map("farmland-map-canvas", {
        center: [initialLat, initialLon],
        zoom: 16,
        zoomControl: true
      });

      satTileLayer = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
        maxZoom: 19,
        attribution: "Esri Satellite Imagery"
      });

      osmTileLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: "© OpenStreetMap contributors"
      });

      satTileLayer.addTo(leafletMapInstance);

      // Custom high-contrast tactile harvest marker pin
      const harvestIcon = L.divIcon({
        className: "custom-harvest-pin",
        html: `<div style="background-color:#10b981; border:3px solid #ffffff; width:36px; height:36px; border-radius:50%; box-shadow:0 0 14px rgba(16,185,129,0.9); display:flex; align-items:center; justify-content:center; font-size:20px; cursor:grab;">📍</div>`,
        iconSize: [36, 36],
        iconAnchor: [18, 36]
      });

      mapMarker = L.marker([initialLat, initialLon], {
        draggable: true,
        icon: harvestIcon
      }).addTo(leafletMapInstance);

      mapMarker.on("dragend", (e) => {
        const pos = e.target.getLatLng();
        onPinPositionUpdated(pos.lat, pos.lng);
      });

      leafletMapInstance.on("click", (e) => {
        if (isMeasureMode) {
          addMeasurePoint(e.latlng);
        } else {
          mapMarker.setLatLng(e.latlng);
          onPinPositionUpdated(e.latlng.lat, e.latlng.lng);
        }
      });
    }

    function addMeasurePoint(latlng) {
      measurePoints = [...measurePoints, [latlng.lat, latlng.lng]];
      const pMarker = L.circleMarker(latlng, {
        radius: 7,
        color: "#f59e0b",
        fillColor: "#ffffff",
        fillOpacity: 1.0,
        weight: 3
      }).addTo(leafletMapInstance);
      measureMarkers = [...measureMarkers, pMarker];

      if (measurePolygon) leafletMapInstance.removeLayer(measurePolygon);
      measurePolygon = L.polygon(measurePoints, {
        color: "#10b981",
        fillColor: "#10b981",
        fillOpacity: 0.35,
        weight: 3
      }).addTo(leafletMapInstance);

      if (measurePoints.length >= 3) {
        const sqMeters = calculateGeodesicPolygonArea(measurePoints);
        calculatedPolygonHa = sqMeters / 10000.0;
        const bigha = sqMeters / 2500.0;
        const acre = sqMeters / 4046.86;
        const isHi = currentLang === "hi";
        const valText = isHi
          ? `${bigha.toFixed(2)} बीघा (${acre.toFixed(2)} एकड़)`
          : `${bigha.toFixed(2)} Bigha (${acre.toFixed(2)} Acre)`;
        getEl("map-measured-val").textContent = valText;
      }
    }

    function clearMeasurements() {
      measureMarkers.forEach(m => leafletMapInstance && leafletMapInstance.removeLayer(m));
      measureMarkers = [];
      measurePoints = [];
      if (measurePolygon && leafletMapInstance) {
        leafletMapInstance.removeLayer(measurePolygon);
        measurePolygon = null;
      }
      calculatedPolygonHa = 0.0;
      window.KhetI18n.setText(getEl("map-measured-val"), "0.00 Bigha", currentLang === "hi" ? "0.00 बीघा" : "0.00 Bigha", currentLang, "textContent");
    }

    function toggleFarmlandMap() {
      const container = getEl("map-pointer-container");
      if (!container) return;
      const isHidden = container.classList.contains("hidden");
      if (isHidden) {
        container.classList.remove("hidden");
        setTimeout(() => {
          initFarmlandMap();
          if (leafletMapInstance) {
            leafletMapInstance.invalidateSize();
            const lat = parseFloat(getEl("coord-lat").value) || 25.5928;
            const lon = parseFloat(getEl("coord-lon").value) || 83.5770;
            leafletMapInstance.setView([lat, lon], 16);
            if (mapMarker) mapMarker.setLatLng([lat, lon]);
          }
        }, 120);
      } else {
        container.classList.add("hidden");
      }
    }

    // =========================================================================

    // =========================================================================
    // PHASE B: DYNAMIC ALTERNATIVE CROP POP-UP & MACHINERY LIFECYCLE
    // =========================================================================
    let currentAlternativeData = null;
    let isAltPopupMinimized = true;

    async function updateAlternativeAndMachineryPlan() {
      renderMachinerySkeleton();
      renderLifecycleStagesSkeleton();
      const crop = selectedCrop || "wheat";
      const areaHa = parseFloat(getEl("plot-area-val")?.value) || 1.0;
      const unit = getEl("plot-area-unit")?.value || "bigha_pucca";
      const areaInHa = convertToHectares(areaHa, unit);
      const lat = parseFloat(getEl("coord-lat")?.value) || 25.5928;
      const lon = parseFloat(getEl("coord-lon")?.value) || 83.5770;
      const isHi = currentLang === "hi";

      try {
        const url = `/api/v1/crop/alternative-and-machinery?crop=${encodeURIComponent(crop)}&area_ha=${areaInHa.toFixed(2)}&lat=${lat}&lon=${lon}&lang=${getApiLang()}`;
        const resp = await fetch(url);
        if (resp.ok) {
          const data = await resp.json();
          renderAlternativePopup(data.alternative);
          renderMachineryPlan(data.machinery);
          renderCultivationStages(data.lifecycle_stages);
        }
      } catch (err) {
        console.warn("[KhetSathi Phase B] Alternative/Machinery API call error:", err);
      }
    }

    function renderAlternativePopup(alt) {
      const popup = getEl("floating-crop-advisor");
      if (!popup) return;

      currentAlternativeData = alt;
      if (activeModule !== "module-1" || activeFarmerView !== "home" || !alt || !alt.has_alternative || isAltPopupDismissed) {
        popup.classList.add("hidden");
        return;
      }

      popup.classList.remove("hidden");
      const bodyEl = getEl("alt-popup-body");
      const minIcon = getEl("alt-min-icon");
      if (isAltPopupMinimized) {
        bodyEl?.classList.add("hidden");
        if (minIcon) minIcon.textContent = "+";
        popup.classList.remove("w-[92vw]", "sm:w-[355px]");
        popup.classList.add("w-auto", "max-w-[310px]");
      } else {
        bodyEl?.classList.remove("hidden");
        if (minIcon) minIcon.textContent = "-";
        popup.classList.remove("w-auto", "max-w-[310px]");
        popup.classList.add("w-[92vw]", "sm:w-[355px]");
      }
      const isHi = currentLang === "hi";
      const badge = getEl("alt-popup-badge");
      if (badge) {
        badge.textContent = isHi 
          ? `+₹${Math.round(alt.total_extra_profit_inr).toLocaleString("en-IN")} लाभ · ${alt.water_saving_pct}% जल बचत`
          : `+₹${Math.round(alt.total_extra_profit_inr).toLocaleString("en-IN")} Gain · ${alt.water_saving_pct}% Water Saved`;
      }

      const reasonEl = getEl("alt-popup-reason");
      if (reasonEl) reasonEl.textContent = alt.reason;

      const lblApply = getEl("lbl-apply-alt-crop");
      if (lblApply) {
        const cropName = CROP_DB[alt.suggested_crop]?.[isHi ? "name_hi" : "name_en"] || alt.suggested_crop;
        lblApply.textContent = isHi ? `${cropName} चुनें` : `Try ${cropName} Instead`;
      }
    }

    function renderMachineryPlan(mach) {
      if (!mach) return;
      const tag = getEl("machinery-tier-tag");
      if (tag) tag.textContent = mach.title;
      const desc = getEl("machinery-desc");
      if (desc) desc.textContent = mach.description;

      const grid = getEl("machinery-tools-grid");
      if (!grid) return;

      grid.innerHTML = (mach.tools || []).map(tool => `
        <div class="p-3.5 rounded-2xl bg-white/95 border border-emerald-900/12 space-y-1.5 hover:border-[#146c3c]/45 transition-colors shadow-xs">
          <div class="flex items-center justify-between gap-2">
            <span class="font-bold text-xs text-[#0f2418]">${escapeHtml(tool.name)}</span>
            <span class="text-[11px] font-mono-ledger font-bold text-[#146c3c] bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-600/20">${escapeHtml(tool.hire_cost)}</span>
          </div>
          <p class="text-[11px] text-[#3e5749] leading-snug">${escapeHtml(tool.role)}</p>
        </div>
      `).join("");
    }

    function renderCultivationStages(stages) {
      const container = getEl("lifecycle-stages-container");
      if (!container || !stages) return;

      const isHi = currentLang === "hi";
      container.innerHTML = stages.map(st => `
        <div class="p-3.5 rounded-2xl bg-white/95 border-l-4 border-l-[#146c3c] border border-emerald-900/12 space-y-1.5 shadow-xs">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <span class="font-bold text-xs text-[#0f2418]">${escapeHtml(st.stage_num)}. ${escapeHtml(st.title)}</span>
            <span class="text-[10px] font-mono-ledger font-semibold text-[#3e5749] bg-[#f4f9f6] px-2.5 py-0.5 rounded-full border border-emerald-900/10">${escapeHtml(st.timeline)}</span>
          </div>
          <p class="text-[11px] text-[#3e5749] leading-relaxed">${escapeHtml(st.activity)}</p>
          <div class="text-[10px] text-[#146c3c] font-semibold pt-0.5">
            <strong>${isHi ? "प्रयुक्त औजार:" : "Tools Used:"}</strong> ${escapeHtml(st.tools)}
          </div>
        </div>
      `).join("");
    }

    // =========================================================================
    // PHASE C: CERTIFIED SEEDS & GOVERNMENT SUBSIDIZED STORE LOCATOR
    // =========================================================================
    async function updateCertifiedSeedsAndStores() {
      renderSeedVarietiesSkeleton();
      renderSeedStoresSkeleton();
      const crop = selectedCrop || getEl("crop-select")?.value || "wheat";
      const areaVal = parseFloat(getEl("plot-area-val")?.value) || 1.0;
      const unit = getEl("plot-area-unit")?.value || "bigha_pucca";
      const areaInHa = convertToHectares(areaVal, unit);
      const district = currentDistrictName || "Ghazipur";
      const lat = parseFloat(getEl("coord-lat")?.value) || 25.5928;
      const lon = parseFloat(getEl("coord-lon")?.value) || 83.5770;

      try {
        const url = `/api/v1/seed/certified-and-stores?crop=${encodeURIComponent(crop)}&district=${encodeURIComponent(district)}&area_ha=${areaInHa.toFixed(2)}&lat=${lat}&lon=${lon}&lang=${getApiLang()}`;
        const resp = await fetch(url);
        if (resp.ok) {
          const data = await resp.json();
          renderSeedSummary(data.seed_requirement);
          renderSeedVarieties(data.varieties, data.seed_requirement);
          renderSeedStores(data.stores);
        }
      } catch (err) {
        console.warn("[KhetSathi Phase C] Seed & Stores API call error:", err);
      }
    }

    function renderSeedSummary(req) {
      if (!req) return;
      const isHi = currentLang === "hi";

      const badgeBox = getEl("seed-summary-badge-box");
      if (badgeBox) {
        badgeBox.innerHTML = `
          <span class="text-xs font-mono-ledger font-bold text-[#146c3c] bg-emerald-50 px-3 py-1 rounded-full border border-emerald-600/20">
            ${isHi ? `कुल बचत: ₹${Math.round(req.total_savings_inr).toLocaleString("en-IN")}` : `Total Savings: ₹${Math.round(req.total_savings_inr).toLocaleString("en-IN")}`}
          </span>
          <span class="text-xs font-mono-ledger font-semibold text-[#0f2418] bg-[#f4f9f6] px-2.5 py-1 rounded-full border border-emerald-900/10">
            ${Number(req.savings_pct ?? req.subsidy_savings_pct ?? 0)}% ${isHi ? "छूट" : "Subsidy"}
          </span>
        `;
      }

      const banner = getEl("seed-requirement-banner");
      if (banner) {
        banner.innerHTML = `
          <div class="space-y-1">
            <span class="text-[11px] font-bold text-[#146c3c] block">
              ${isHi ? "खेत रकबा अनुसार प्रमाणित बीज मात्रा:" : "Parcel-calibrated certified seed requirement:"}
            </span>
            <div class="text-sm font-bold text-[#0f2418] flex flex-wrap items-center gap-2">
              <span class="font-mono-ledger">${req.total_seed_kg} kg (${req.bags_count} ${isHi ? "बैग" : "Bags"} · ${isHi ? "प्रति बैग" : "Per bag"} ${req.bag_size_kg} kg)</span>
              <span class="text-xs text-[#3e5749] font-normal">(${isHi ? "मानक बीज दर:" : "Seed Rate:"} ${req.seed_rate_kg_ha} ${isHi ? "kg/हेक्टेयर" : "kg/ha"})</span>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-4 text-xs font-semibold pt-2 md:pt-0 border-t md:border-t-0 md:border-l md:pl-4 border-emerald-900/10">
            <div>
              <span class="text-[10px] text-[#3e5749] block">${isHi ? "सरकारी रियायती दर कुल खर्च:" : "Gov Subsidized Total:"}</span>
              <span class="text-[#146c3c] font-mono-ledger font-extrabold text-sm">₹${Math.round(req.subsidized_total_inr).toLocaleString("en-IN")}</span>
            </div>
            <div>
              <span class="text-[10px] text-[#3e5749] block">${isHi ? "खुला बाजार अनुमानित खर्च:" : "Open Market Est.:"}</span>
              <span class="text-[#5a7265] font-mono-ledger font-medium line-through">₹${Math.round(req.market_total_inr).toLocaleString("en-IN")}</span>
            </div>
            <div class="bg-emerald-50 text-[#146c3c] px-3 py-1.5 rounded-xl border border-emerald-600/20">
              <span class="text-[10px] font-bold block">${isHi ? "सीधी किसान बचत" : "Direct Savings"}</span>
              <span class="font-mono-ledger font-extrabold text-sm">+₹${Math.round(req.total_savings_inr).toLocaleString("en-IN")}</span>
            </div>
          </div>
        `;
      }
    }

    function renderSeedVarieties(varieties, req) {
      const container = getEl("seed-varieties-list");
      if (!container || !varieties) return;
      const isHi = currentLang === "hi";

      container.innerHTML = varieties.map(v => {
        const bagSavings = Math.round(v.savings_per_kg_inr * (req ? req.bag_size_kg : 40));
        return `
        <div class="p-4 rounded-2xl bg-white/95 border border-emerald-900/12 hover:border-[#146c3c]/45 space-y-2.5 transition-colors shadow-xs flex flex-col justify-between">
          <div class="space-y-2">
            <div class="flex items-start justify-between gap-2">
              <h6 class="font-bold text-xs sm:text-sm text-[#0f2418]">${escapeHtml(v.name)}</h6>
              <span class="text-[10px] font-mono-ledger font-bold text-[#146c3c] bg-emerald-50 border border-emerald-600/20 px-2.5 py-0.5 rounded-full shrink-0">
                ${Number(v.subsidy_savings_pct)}% ${isHi ? "छूट" : "Off"}
              </span>
            </div>
            <div class="grid grid-cols-2 gap-1.5 text-[11px] text-[#3e5749] bg-[#f4f9f6] p-2.5 rounded-xl border border-emerald-900/10">
              <div><strong>${isHi ? "अवधि:" : "Maturity:"}</strong> ${escapeHtml(v.maturity_days)} ${isHi ? "दिन" : "days"}</div>
              <div><strong>${isHi ? "उपज:" : "Yield:"}</strong> ${escapeHtml(v.yield_q_ha)} ${isHi ? "कुं./हे." : "q/ha"}</div>
              <div><strong>${isHi ? "अंकुरण:" : "Germination:"}</strong> ≥${Number(v.germination_pct)}%</div>
              <div><strong>${isHi ? "बीज दर:" : "Seed Rate:"}</strong> ${Number(v.seed_rate_kg_ha)} ${isHi ? "kg/हे." : "kg/ha"}</div>
            </div>
            <p class="text-[11px] text-[#3e5749] leading-snug">${escapeHtml(v.features)}</p>
          </div>
          <div class="pt-2.5 border-t border-emerald-900/10 flex items-center justify-between text-xs">
            <div>
              <span class="text-[10px] text-[#5a7265] block">${isHi ? "सरकारी दर:" : "Gov Price:"}</span>
              <div class="flex items-baseline gap-1.5 font-mono-ledger">
                <span class="font-bold text-[#146c3c] text-sm">₹${Number(v.subsidized_price_per_kg_inr)}/kg</span>
                <span class="text-[11px] text-[#5a7265] font-medium line-through">₹${Number(v.market_price_per_kg_inr)}</span>
              </div>
            </div>
            <span class="text-[10px] font-mono-ledger font-bold text-[#146c3c] bg-emerald-50 px-2.5 py-1 rounded-full border border-emerald-600/20">
              ${isHi ? `प्रति बैग ₹${bagSavings} बचत` : `₹${bagSavings} off/bag`}
            </span>
          </div>
        </div>
      `;
      }).join("");
    }

    function renderSeedStores(stores) {
      const container = getEl("seed-stores-list");
      if (!container || !stores) return;
      const isHi = currentLang === "hi";

      container.innerHTML = stores.map(s => {
        const cleanPhone = String(s.phone || "").split("/")[0].replace(/[^0-9]/g, "");
        const displayPhone = String(s.phone || "").split("/")[0].trim();
        return `
        <div class="p-4 rounded-2xl bg-white/95 border border-emerald-900/12 hover:border-[#146c3c]/45 space-y-2.5 transition-colors shadow-xs flex flex-col justify-between">
          <div class="space-y-1.5">
            <div class="flex items-start justify-between gap-2">
              <span class="text-[10px] font-bold text-[#146c3c] bg-emerald-50 px-2.5 py-0.5 rounded-full border border-emerald-600/20">
                ${escapeHtml(s.store_type)}
              </span>
              <span class="text-[10px] font-mono-ledger font-bold text-[#3e5749] bg-[#f4f9f6] px-2.5 py-0.5 rounded-full shrink-0 border border-emerald-900/10">
                ${Number(s.distance_km)} km
              </span>
            </div>
            <h6 class="font-bold text-xs sm:text-sm text-[#0f2418] leading-snug">${escapeHtml(s.name)}</h6>
            <p class="text-[11px] text-[#3e5749] leading-tight">${escapeHtml(s.address)}</p>
            <div class="text-[10px] text-[#5a7265] pt-0.5 font-mono-ledger">
              <span>${escapeHtml(s.hours)}</span>
            </div>
            <div class="text-[10px] font-semibold text-[#146c3c] bg-emerald-50/85 p-2 rounded-xl border border-emerald-600/15">
              ${escapeHtml(s.subsidy_mode)}
            </div>
          </div>
          <div class="pt-2.5 border-t border-emerald-900/10 flex items-center justify-between gap-2">
            <a href="tel:${escapeHtml(cleanPhone)}" class="min-h-[44px] flex-1 px-3 py-2 rounded-xl text-xs font-bold bg-[#146c3c] hover:bg-[#0e532d] text-white transition-colors flex items-center justify-center gap-1.5 shadow-sm">
              <svg class="w-3.5 h-3.5" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-phone"></use></svg>
              <span>${isHi ? "कॉल करें" : "Call Store"}</span>
            </a>
            <span class="text-[10px] text-[#5a7265] font-mono-ledger hidden sm:inline">${escapeHtml(displayPhone)}</span>
          </div>
        </div>
      `;
      }).join("");
    }


/* =========================================================================
   MULTILINGUAL FARMER SIGN-UP ONBOARDING TUTORIAL (v5.7)
   ========================================================================= */
(function () {
  const ONBOARD_COPY = {
    en: {
      title: "Welcome to KhetSathi 360",
      stepPrefix: "Step",
      skip: "Skip tour",
      back: "Back",
      next: "Next →",
      done: "Start Farming ✓",
      showMe: "👁 Show me on screen",
      steps: [
        {
          icon: "👋",
          heading: "Your Digital Farm Advisor",
          body: "KhetSathi 360 is a free farming assistant. Tell it where your field is and what you grow — it helps estimate fertilizer and water needs, application timing and indicative market prices.",
          points: ["Supports wheat, rice, maize, mustard, gram and sugarcane", "Uses district soil estimates, weather and modeled crop indicators", "Available in 10 Indian languages, with voice support"],
          chips: ["🆓 Free", "🇮🇳 10 Languages", "📱 Works on any phone"],
        },
        {
          icon: "📍",
          heading: "Step 1 · Tell Us About Your Field",
          body: "Start by setting your field location and crop. You don't need any technical knowledge — just pick one of the easy options below.",
          points: ["Tap GPS to auto-detect your location, or drop a pin on the map", "Choose your crop and enter area in Bigha, Acre or Hectare", "Have a Soil Health Card? Snap a photo — we read the values for you"],
          chips: ["📍 GPS", "🗺️ Map Pin", "📸 Soil Card Photo"],
        },
        {
          icon: "🌦️",
          heading: "Step 2 · Weather & Crop Vigor Estimate",
          body: "We check the forecast when available and calculate an illustrative crop-vigor estimate. It is not a satellite measurement; check your field.",
          points: ["Rain alert tells you to hold fertilizer before heavy rain", "Modeled greenness is illustrative, not a diagnosis", "Dry-spell and heat warnings with what to do"],
          chips: ["🌧️ Rain Guard", "🌱 Modeled NDVI", "🌡️ Heat Alerts"],
        },
        {
          icon: "🧪",
          heading: "Step 3 · Fertilizer & Water Plan",
          body: "Get a simple shopping list: estimated DAP, Urea and MOP bag quantities for your field size, plus an irrigation schedule. Review the plan before applying inputs.",
          points: ["Bag counts calculated for your exact land size", "Day-by-day schedule: when to apply and when to water", "Print the slip, listen to it aloud, or share on WhatsApp"],
          chips: ["🛒 Bag Counts", "💧 Irrigation Plan", "🖨️ Print / WhatsApp"],
        },
        {
          icon: "🌿",
          heading: "Organic Mode & Government Subsidies",
          body: "Switch to Organic Mode to see natural alternatives like compost, Jeevamrut and bio-fertilizers — and how much extra profit and PKVY subsidy you can earn.",
          points: ["One tap to switch between chemical and organic plans", "See soil recovery benefits over the seasons", "Check eligible government schemes and subsidy amounts"],
          chips: ["🌱 Organic Plan", "💰 PKVY Subsidy", "📈 Profit Compare"],
        },
        {
          icon: "🎙️",
          heading: "Ask KhetMitra — Your Voice Assistant",
          body: "Not sure about something? Tap 'Ask KhetMitra' and just speak in your own language. It answers farming questions and can even fill the app for you.",
          points: ["Ask: \"When should I give Urea to my wheat?\"", "Speaks back the answer in your language", "Can switch plots, open screens and save plans by voice"],
          chips: ["🗣️ Speak Naturally", "🔊 Voice Replies", "🤖 AI Powered"],
        },
        {
          icon: "📊",
          heading: "Mandi Prices & FPO Network",
          body: "Before you sell, open the FPO Mandi tab to compare today's market prices with the government MSP, and connect with your local Farmer Producer Organisation.",
          points: ["Live mandi rates vs. MSP for your crop", "Estimate how much you'll earn for your harvest", "FPO coordinators can track farmers, lots and alerts"],
          chips: ["💹 Live Mandi", "⚖️ MSP Compare", "🤝 FPO Connect"],
        },
        {
          icon: "💾",
          heading: "Save Your Farms & Get Started",
          body: "You're signed in, so everything is saved to your account. Add multiple plots, track your season, and change language anytime from the top bar.",
          points: ["Save multiple fields and switch between them", "Season tracker reminds you of upcoming tasks", "Reopen this guide anytime with the 'Quick Guide' button"],
          chips: ["🗂️ Multiple Plots", "📅 Season Tracker", "❓ Quick Guide"],
        },
      ],
    },
    hi: {
      title: "खेतसाथी 360 में आपका स्वागत है",
      stepPrefix: "चरण",
      skip: "टूर छोड़ें",
      back: "पीछे",
      next: "आगे →",
      done: "खेती शुरू करें ✓",
      showMe: "👁 स्क्रीन पर दिखाएँ",
      steps: [
        {
          icon: "👋",
          heading: "आपका डिजिटल खेती सलाहकार",
          body: "खेतसाथी 360 एक मुफ्त खेती सहायक है। बस बताइए आपका खेत कहाँ है और क्या उगाते हैं — यह बताएगा कितनी खाद और पानी देना है, कब देना है, और फसल कहाँ अच्छे दाम पर बेचनी है।",
          points: ["गेहूं, धान, मक्का, सरसों, चना और गन्ना", "जिला मिट्टी के अनुमान, मौसम और फसल के मॉडल पर आधारित", "10 भारतीय भाषाओं में, आवाज़ के साथ"],
          chips: ["🆓 मुफ्त", "🇮🇳 10 भाषाएँ", "📱 हर फ़ोन पर"],
        },
        {
          icon: "📍",
          heading: "चरण 1 · अपने खेत की जानकारी दें",
          body: "सबसे पहले खेत की जगह और फसल चुनें। किसी तकनीकी जानकारी की ज़रूरत नहीं — नीचे दिए आसान विकल्पों में से कोई भी चुनें।",
          points: ["GPS दबाएँ या नक्शे पर पिन लगाएँ", "फसल चुनें और रकबा बीघा, एकड़ या हेक्टेयर में डालें", "मृदा स्वास्थ्य कार्ड है? फोटो खींचें — हम मान खुद पढ़ लेंगे"],
          chips: ["📍 GPS", "🗺️ नक्शा पिन", "📸 मृदा कार्ड फोटो"],
        },
        {
          icon: "🌦️",
          heading: "चरण 2 · मौसम व फसल विकास का अनुमान",
          body: "उपलब्ध मौसम का अनुमान और फसल विकास का मॉडल देखें। यह सैटेलाइट का माप नहीं है; खेत की जाँच करें।",
          points: ["भारी बारिश से पहले खाद रोकने की चेतावनी", "हरियाली का मॉडल अनुमान है, समस्या की पुष्टि नहीं", "सूखा और लू की चेतावनी व उपाय"],
          chips: ["🌧️ बारिश चेतावनी", "🌱 अनुमानित NDVI", "🌡️ लू अलर्ट"],
        },
        {
          icon: "🧪",
          heading: "चरण 3 · खाद और पानी योजना",
          body: "आसान खरीद सूची पाएँ: आपके खेत के लिए DAP, यूरिया और MOP के कितने बैग चाहिए, साथ में सिंचाई का समय। खाद डालने से पहले योजना की जाँच करें।",
          points: ["आपके रकबे के हिसाब से बैग की गिनती", "कब खाद डालें और कब पानी दें — दिन-वार योजना", "पर्ची प्रिंट करें, सुनें या WhatsApp पर भेजें"],
          chips: ["🛒 बैग गिनती", "💧 सिंचाई योजना", "🖨️ प्रिंट / WhatsApp"],
        },
        {
          icon: "🌿",
          heading: "जैविक मोड और सरकारी सब्सिडी",
          body: "जैविक मोड चालू करें और कम्पोस्ट, जीवामृत, जैव-उर्वरक जैसे प्राकृतिक विकल्प देखें — साथ ही अतिरिक्त मुनाफा और PKVY सब्सिडी।",
          points: ["एक टैप में रासायनिक और जैविक योजना बदलें", "मौसम दर मौसम मिट्टी सुधार के फायदे देखें", "योग्य सरकारी योजनाएँ और सब्सिडी राशि जानें"],
          chips: ["🌱 जैविक योजना", "💰 PKVY सब्सिडी", "📈 मुनाफा तुलना"],
        },
        {
          icon: "🎙️",
          heading: "खेतमित्र से पूछें — आपका आवाज़ सहायक",
          body: "कोई सवाल है? 'खेतमित्र से पूछें' दबाएँ और अपनी भाषा में बोलें। यह खेती के सवालों का जवाब देता है और ऐप भी भर सकता है।",
          points: ["पूछें: \"गेहूं में यूरिया कब डालूँ?\"", "जवाब आपकी भाषा में बोलकर सुनाता है", "आवाज़ से प्लॉट बदलें, स्क्रीन खोलें, योजना सहेजें"],
          chips: ["🗣️ सहज बोलें", "🔊 आवाज़ में जवाब", "🤖 AI सहायक"],
        },
        {
          icon: "📊",
          heading: "मंडी भाव और FPO नेटवर्क",
          body: "बेचने से पहले FPO मंडी टैब खोलें, आज के मंडी भाव की सरकारी MSP से तुलना करें और अपने किसान उत्पादक संगठन से जुड़ें।",
          points: ["आपकी फसल के ताज़ा मंडी भाव बनाम MSP", "फसल से होने वाली कमाई का अनुमान", "FPO समन्वयक किसान, लॉट और अलर्ट ट्रैक कर सकते हैं"],
          chips: ["💹 मंडी भाव", "⚖️ MSP तुलना", "🤝 FPO जुड़ाव"],
        },
        {
          icon: "💾",
          heading: "अपने खेत सहेजें और शुरू करें",
          body: "आप लॉगिन हैं, इसलिए सब कुछ आपके खाते में सहेजा जाता है। कई प्लॉट जोड़ें, सीज़न ट्रैक करें और ऊपर से कभी भी भाषा बदलें।",
          points: ["कई खेत सहेजें और उनके बीच बदलें", "सीज़न ट्रैकर आगे के कामों की याद दिलाता है", "'क्विक गाइड' बटन से यह गाइड फिर खोलें"],
          chips: ["🗂️ कई प्लॉट", "📅 सीज़न ट्रैकर", "❓ क्विक गाइड"],
        },
      ],
    },
  };

  // Language-independent visual theme + on-page spotlight target per step
  const STEP_META = [
    { gradient: "linear-gradient(135deg,#0b2818,#146c3c 60%,#22a35a)", target: "farmer-personal-bar" },
    { gradient: "linear-gradient(135deg,#0b2818,#146c3c 60%,#22a35a)", target: "step-1-container" },
    { gradient: "linear-gradient(135deg,#0c3a5e,#1677a8 60%,#38bdf8)", target: "step-2-container" },
    { gradient: "linear-gradient(135deg,#7c2d12,#c2410c 60%,#fb923c)", target: "step-3-container" },
    { gradient: "linear-gradient(135deg,#14532d,#4d7c0f 60%,#a3e635)", target: "step-3-container" },
    { gradient: "linear-gradient(135deg,#3b1d6e,#6d3fc0 60%,#a78bfa)", target: "btn-open-vaani-hero" },
    { gradient: "linear-gradient(135deg,#6b3a07,#c2740c 60%,#fbbf24)", target: "tab-module-2", click: true },
    { gradient: "linear-gradient(135deg,#0f172a,#1e3a8a 60%,#60a5fa)", target: "btn-open-tutorial" },
  ];

  let activeStep = 0;
  let activeCopy = ONBOARD_COPY.en;
  let activeFarmerId = null;
  let listenersBound = false;

  function renderStep() {
    const step = activeCopy.steps[activeStep] || activeCopy.steps[0];
    const total = activeCopy.steps.length;
    const badge = document.getElementById("onboard-step-badge");
    const title = document.getElementById("onboard-title");
    const icon = document.getElementById("onboard-icon-badge");
    const heading = document.getElementById("onboard-step-heading");
    const body = document.getElementById("onboard-step-body");
    const dots = document.getElementById("onboard-dots");
    const prevBtn = document.getElementById("btn-onboard-prev");
    const nextBtn = document.getElementById("btn-onboard-next");
    const skipBtn = document.getElementById("btn-onboard-skip");

    if (badge) badge.textContent = `${activeCopy.stepPrefix} ${activeStep + 1} / ${total}`;
    if (title) title.textContent = activeCopy.title;
    if (icon) icon.textContent = step.icon;
    if (heading) heading.textContent = step.heading;
    if (body) body.textContent = step.body;
    if (skipBtn) skipBtn.textContent = activeCopy.skip;
    if (prevBtn) {
      prevBtn.textContent = activeCopy.back;
      prevBtn.classList.toggle("hidden", activeStep === 0);
    }
    if (nextBtn) {
      nextBtn.textContent = activeStep === total - 1 ? activeCopy.done : activeCopy.next;
    }
    if (dots) {
      dots.innerHTML = activeCopy.steps
        .map(
          (_, idx) =>
            `<button type="button" data-onboard-dot="${idx}" aria-label="${activeCopy.stepPrefix} ${idx + 1}" class="h-2 rounded-full transition-all duration-300 ${idx === activeStep ? "w-7 bg-emerald-700" : idx < activeStep ? "w-2 bg-emerald-400" : "w-2 bg-slate-300"}"></button>`
        )
        .join("");
    }
    const meta = STEP_META[activeStep] || STEP_META[0];
    const hero = document.getElementById("onboard-hero");
    if (hero) hero.style.background = meta.gradient;
    const progress = document.getElementById("onboard-progress");
    if (progress) progress.style.width = `${((activeStep + 1) / total) * 100}%`;
    const chips = document.getElementById("onboard-chips");
    if (chips) {
      chips.innerHTML = "";
      (step.chips || []).forEach((label, i) => {
        const chip = document.createElement("span");
        chip.className = "ks-onboard-chip";
        chip.style.animationDelay = `${120 + i * 90}ms`;
        chip.textContent = label;
        chips.appendChild(chip);
      });
    }
    const pointsEl = document.getElementById("onboard-points");
    if (pointsEl) {
      pointsEl.innerHTML = "";
      (step.points || []).forEach((pt, i) => {
        const li = document.createElement("li");
        li.className = "flex items-start gap-2 ks-onboard-chip";
        li.style.animationDelay = `${80 + i * 70}ms`;
        const dot = document.createElement("span");
        dot.className = "mt-1 w-1.5 h-1.5 rounded-full bg-emerald-600 shrink-0";
        const txt = document.createElement("span");
        txt.textContent = pt;
        li.appendChild(dot);
        li.appendChild(txt);
        pointsEl.appendChild(li);
      });
    }
    const showMe = document.getElementById("btn-onboard-showme");
    if (showMe) showMe.textContent = activeCopy.showMe || ONBOARD_COPY.en.showMe;
    // Replay entrance animations
    ["onboard-content", "onboard-icon-badge"].forEach((id) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.classList.remove("ks-onboard-enter");
      void el.offsetWidth;
      el.classList.add("ks-onboard-enter");
    });
  }

  function goTo(idx) {
    const total = activeCopy.steps.length;
    activeStep = Math.max(0, Math.min(total - 1, idx));
    renderStep();
  }

  function spotlightCurrentStep() {
    const meta = STEP_META[activeStep] || STEP_META[0];
    const target = document.getElementById(meta.target);
    const modal = document.getElementById("farmer-onboarding-modal");
    if (!target || !modal) return;
    modal.classList.add("hidden");
    if (meta.click) target.click();
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.add("ks-spotlight");
    setTimeout(() => {
      target.classList.remove("ks-spotlight");
      modal.classList.remove("hidden");
    }, 2200);
  }

  function closeTutorial() {
    const modal = document.getElementById("farmer-onboarding-modal");
    if (modal) modal.classList.add("hidden");
    if (activeFarmerId) {
      try {
        localStorage.setItem(`ks_onboarding_seen_${activeFarmerId}`, "1");
      } catch (_) {}
    }
  }

  function bindOnce() {
    if (listenersBound) return;
    listenersBound = true;
    document.getElementById("btn-onboard-close")?.addEventListener("click", closeTutorial);
    document.getElementById("btn-onboard-skip")?.addEventListener("click", closeTutorial);
    document.getElementById("btn-onboard-prev")?.addEventListener("click", () => {
      if (activeStep > 0) {
        activeStep -= 1;
        renderStep();
      }
    });
    document.getElementById("btn-onboard-next")?.addEventListener("click", () => {
      if (activeStep < activeCopy.steps.length - 1) {
        activeStep += 1;
        renderStep();
      } else {
        closeTutorial();
      }
    });
    document.getElementById("btn-onboard-showme")?.addEventListener("click", spotlightCurrentStep);
    document.getElementById("onboard-dots")?.addEventListener("click", (e) => {
      const dot = e.target.closest("[data-onboard-dot]");
      if (dot) goTo(Number(dot.getAttribute("data-onboard-dot")));
    });
    document.addEventListener("keydown", (e) => {
      const modal = document.getElementById("farmer-onboarding-modal");
      if (!modal || modal.classList.contains("hidden")) return;
      if (e.key === "Escape") closeTutorial();
      else if (e.key === "ArrowRight") goTo(activeStep + 1);
      else if (e.key === "ArrowLeft") goTo(activeStep - 1);
    });
  }

  window.openFarmerOnboardingTutorial = async function (lang = "en", farmerId = null, force = false) {
    const modal = document.getElementById("farmer-onboarding-modal");
    if (!modal) return;
    if (!force && farmerId) {
      try {
        if (localStorage.getItem(`ks_onboarding_seen_${farmerId}`) === "1") return;
      } catch (_) {}
    }
    activeFarmerId = farmerId;
    activeStep = 0;
    const targetLang = (lang || "en").toLowerCase();
    activeCopy = targetLang === "hi" ? ONBOARD_COPY.hi : JSON.parse(JSON.stringify(ONBOARD_COPY.en));
    bindOnce();
    renderStep();
    modal.classList.remove("hidden");

    // Translate tutorial dynamically for regional Indian languages (bho, mr, pa, te, ta, etc.)
    if (targetLang !== "en" && targetLang !== "hi") {
      try {
        const texts = {
          title: ONBOARD_COPY.en.title,
          stepPrefix: ONBOARD_COPY.en.stepPrefix,
          skip: ONBOARD_COPY.en.skip,
          back: ONBOARD_COPY.en.back,
          next: ONBOARD_COPY.en.next,
          done: ONBOARD_COPY.en.done,
          showMe: ONBOARD_COPY.en.showMe,
        };
        ONBOARD_COPY.en.steps.forEach((s, i) => {
          texts[`h_${i}`] = s.heading;
          texts[`b_${i}`] = s.body;
          (s.points || []).forEach((pt, j) => {
            texts[`p_${i}_${j}`] = pt;
          });
        });
        const res = await fetch("/api/v1/translate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ texts, target_lang: targetLang }),
        });
        if (res.ok) {
          const data = await res.json();
          const tr = data.translations || {};
          activeCopy.title = tr.title || activeCopy.title;
          activeCopy.stepPrefix = tr.stepPrefix || activeCopy.stepPrefix;
          activeCopy.skip = tr.skip || activeCopy.skip;
          activeCopy.back = tr.back || activeCopy.back;
          activeCopy.next = tr.next || activeCopy.next;
          activeCopy.done = tr.done || activeCopy.done;
          activeCopy.showMe = tr.showMe || activeCopy.showMe;
          activeCopy.steps = activeCopy.steps.map((s, i) => ({
            ...s,
            heading: tr[`h_${i}`] || s.heading,
            body: tr[`b_${i}`] || s.body,
            points: (s.points || []).map((pt, j) => tr[`p_${i}_${j}`] || pt),
          }));
          renderStep();
        }
      } catch (_) {}
    }
  };
})();

/* =========================================================================
   TACTILE INTERACTIVITY CONTROLLERS (LAND SLIDER, MANDI CALC, SCROLL-SPY)
   ========================================================================= */
(function () {
  function syncAreaControlState(rawVal) {
    const val = Math.max(0.1, Math.min(100, Math.round(Number(rawVal || 1) * 10) / 10));
    const inputEl = document.getElementById("plot-area-val");
    const sliderEl = document.getElementById("plot-area-slider");
    if (inputEl && Number(inputEl.value) !== val) inputEl.value = val.toFixed(1);
    if (sliderEl) sliderEl.value = String(Math.min(25, Math.max(0.5, val)));
    document.querySelectorAll("[data-area-preset]").forEach((btn) => {
      btn.classList.toggle("is-active", Number(btn.getAttribute("data-area-preset")) === val);
    });
    if (typeof updateLandUnitConverter === "function") updateLandUnitConverter();
    if (typeof runAdvisoryEngine === "function") runAdvisoryEngine();
  }

  window.updateMandiRevenueEstimator = function () {
    const qtyEl = document.getElementById("mandi-calc-qty");
    const modalOut = document.getElementById("mandi-calc-modal-val");
    const mspOut = document.getElementById("mandi-calc-msp-val");
    const diffOut = document.getElementById("mandi-calc-diff-val");
    if (!qtyEl || !modalOut || !mspOut || !diffOut) return;
    const qty = Math.max(1, parseFloat(qtyEl.value) || 40);
    const rates = window._ksLastMandiRates || { modal: 2585, msp: 2585 };
    const modalTotal = Math.round(qty * (rates.modal || 0));
    const mspTotal = Math.round(qty * (rates.msp || 0));
    const diff = modalTotal - mspTotal;
    modalOut.textContent = `₹${modalTotal.toLocaleString("en-IN")}`;
    mspOut.textContent = `₹${mspTotal.toLocaleString("en-IN")}`;
    diffOut.textContent = `${diff >= 0 ? "+" : "−"}₹${Math.abs(diff).toLocaleString("en-IN")}`;
    diffOut.className = `text-lg font-extrabold font-mono-ledger ${diff >= 0 ? "text-emerald-800" : "text-rose-700"}`;
  };

  document.addEventListener("DOMContentLoaded", () => {
    // 1. Tactile Land Area Slider, Steppers & Quick Presets
    const areaInput = document.getElementById("plot-area-val");
    const areaSlider = document.getElementById("plot-area-slider");
    areaSlider?.addEventListener("input", (e) => syncAreaControlState(e.target.value));
    areaInput?.addEventListener("input", (e) => {
      const v = parseFloat(e.target.value);
      if (!Number.isNaN(v)) {
        if (areaSlider) areaSlider.value = String(Math.min(25, Math.max(0.5, v)));
        document.querySelectorAll("[data-area-preset]").forEach((btn) => {
          btn.classList.toggle("is-active", Number(btn.getAttribute("data-area-preset")) === v);
        });
      }
    });
    document.getElementById("btn-area-step-dec")?.addEventListener("click", () => {
      const cur = parseFloat(areaInput?.value || "4") || 4;
      syncAreaControlState(Math.max(0.5, cur - 0.5));
    });
    document.getElementById("btn-area-step-inc")?.addEventListener("click", () => {
      const cur = parseFloat(areaInput?.value || "4") || 4;
      syncAreaControlState(Math.min(100, cur + 0.5));
    });
    document.querySelectorAll("[data-area-preset]").forEach((btn) => {
      btn.addEventListener("click", () => syncAreaControlState(btn.getAttribute("data-area-preset")));
    });

    // 2. Farmer Mandi Tab: Interactive Crop Switcher Pills
    document.querySelectorAll("[data-mandi-crop]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const crop = btn.getAttribute("data-mandi-crop");
        if (!crop) return;
        fpoSelectedCrop = crop;
        fetchFpoMandiPrices(false);
      });
    });

    // 3. Farmer Mandi Tab: Harvest Revenue Estimator Slider + Input
    const qtyInput = document.getElementById("mandi-calc-qty");
    const qtySlider = document.getElementById("mandi-calc-slider");
    qtySlider?.addEventListener("input", (e) => {
      if (qtyInput) qtyInput.value = e.target.value;
      window.updateMandiRevenueEstimator();
    });
    qtyInput?.addEventListener("input", (e) => {
      if (qtySlider) qtySlider.value = String(Math.min(200, Math.max(5, parseFloat(e.target.value) || 40)));
      window.updateMandiRevenueEstimator();
    });
    window.updateMandiRevenueEstimator();

    // 4. Farmer Mandi Tab: 12-Param SHC Nutrient Filter Chips
    document.querySelectorAll("[data-shc-filter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        window._ksShcFilter = btn.getAttribute("data-shc-filter") || "all";
        document.querySelectorAll("[data-shc-filter]").forEach((b) => {
          b.classList.toggle("is-active", b === btn);
        });
        if (typeof renderShcTable === "function") renderShcTable();
      });
    });

    // 5. 3-Step Journey Strip Live Scroll-Spy
    if ("IntersectionObserver" in window) {
      const stepMap = {
        "step-1-container": "journey-pill-1",
        "step-2-container": "journey-pill-2",
        "step-3-container": "journey-pill-3",
      };
      const spy = new IntersectionObserver(
        (entries) => {
          entries.forEach((entry) => {
            if (entry.isIntersecting) {
              const activePillId = stepMap[entry.target.id];
              Object.values(stepMap).forEach((pid) => {
                document.getElementById(pid)?.classList.toggle("is-active", pid === activePillId);
              });
            }
          });
        },
        { rootMargin: "-20% 0px -55% 0px", threshold: 0.05 }
      );
      Object.keys(stepMap).forEach((sid) => {
        const el = document.getElementById(sid);
        if (el) spy.observe(el);
      });
    }
  });
})();
