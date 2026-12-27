/**
 * frontend/vaani-copilot.js — KhetMitra (खेतमित्र) Supreme Interactive Agent HUD
 *
 * Capabilities:
 * - Proactive Personal Briefing (/api/v1/voice/briefing hydrated from authenticated profile & plots)
 * - Persistent Multi-Turn Conversation Memory (session_id) with chronological thread & auto-scroll
 * - Live Execution Trace (`steps`: profile read -> season stage -> DB save -> UI sync)
 * - Autonomous Platform & UI Automation (plot switch/create, season tasks, diary log, view switch)
 * - Persistent Voice Mute Toggle (stops active playback & saves TTS bandwidth)
 * - Optional Hands-Free Auto-Listen continuous voice conversation mode + 85Hz high-pass RMS VAD
 */
(function () {
  "use strict";

  const SPEECH_LOCALE_MAP = {
    en: "en-IN",
    hi: "hi-IN",
    mr: "mr-IN",
    pa: "pa-IN",
    bn: "bn-IN",
    gu: "gu-IN",
    kn: "kn-IN",
    ta: "ta-IN",
    te: "te-IN",
    ml: "ml-IN",
  };

  function createSessionId() {
    return `ks_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 7)}`;
  }

  const state = {
    isOpen: false,
    isRecording: false,
    isMuted: localStorage.getItem("ks_mitra_muted") === "1",
    handsFree: false,
    sessionId: sessionStorage.getItem("ks_mitra_sid") || createSessionId(),
    mediaRecorder: null,
    audioStream: null,
    audioCtx: null,
    rafId: null,
    chunks: [],
    currentAudio: null,
    lastInteractionId: null,
    lastTranscript: "",
    recognition: null,
  };
  sessionStorage.setItem("ks_mitra_sid", state.sessionId);

  function esc(str) {
    if (str == null) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function getLang() {
    const sel = document.getElementById("lang-select")?.value;
    if (sel && SPEECH_LOCALE_MAP[sel]) return sel;
    if (window.KhetSathiVaaniHost?.getLanguage) {
      const h = window.KhetSathiVaaniHost.getLanguage();
      if (h && SPEECH_LOCALE_MAP[h]) return h;
    }
    const stored = localStorage.getItem("khetsathi_lang");
    if (stored && SPEECH_LOCALE_MAP[stored]) return stored;
    const docLang = document.documentElement.lang;
    return SPEECH_LOCALE_MAP[docLang] ? docLang : "hi";
  }

  function getContextSnapshot() {
    if (window.KhetSathiVaaniHost?.getContext) {
      return window.KhetSathiVaaniHost.getContext();
    }
    const crop = document.getElementById("crop-select")?.value || "wheat";
    const areaField = document.getElementById("area-input");
    const areaRaw = areaField ? (window.KhetLandArea?.validate(areaField.value) ?? null) : 1.0;
    const latRaw = parseFloat(document.getElementById("coord-lat")?.value || "25.5928");
    const lonRaw = parseFloat(document.getElementById("coord-lon")?.value || "83.5770");
    const zone = document.getElementById("zone-select")?.value || "zone4";
    return {
      crop,
      area_ha: areaRaw,
      area_confirmation_required: areaRaw === null,
      zone,
      lat: Number.isFinite(latRaw) ? latRaw : 25.5928,
      lon: Number.isFinite(lonRaw) ? lonRaw : 83.577,
    };
  }

  function getToken() {
    if (window.KhetSathiVaaniHost?.getToken) return window.KhetSathiVaaniHost.getToken();
    return localStorage.getItem("khetsathi_farmer_token") || localStorage.getItem("khetsathi_fpo_token") || "";
  }

  function updateMuteButtonUI() {
    const btn = document.getElementById("vaani-mute-btn");
    const iconUse = document.getElementById("vaani-mute-icon-use");
    const lbl = document.getElementById("vaani-mute-lbl");
    if (!btn) return;
    const lang = getLang();
    btn.setAttribute("aria-pressed", String(state.isMuted));
    if (iconUse) {
      iconUse.setAttribute(
        "href",
        state.isMuted ? "/static/icons-sprite.svg#icon-volume-x" : "/static/icons-sprite.svg#icon-volume-2"
      );
    }
    if (lbl) {
      lbl.textContent = state.isMuted ? (window.KhetI18n.translate("Muted", lang === "hi" ? "म्यूट" : "Muted", lang)) : (window.KhetI18n.translate("Sound", lang === "hi" ? "आवाज़" : "Sound", lang));
    }
    btn.className = state.isMuted
      ? "min-h-[44px] px-2.5 py-1 rounded-xl bg-rose-500/85 hover:bg-rose-500 text-white border border-rose-300/60 text-[11px] font-extrabold whitespace-nowrap transition-colors flex items-center gap-1"
      : "min-h-[44px] px-2.5 py-1 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-[11px] font-bold text-emerald-100 whitespace-nowrap transition-colors flex items-center gap-1";
  }

  function injectModalIfMissing() {
    if (document.getElementById("vaani-voice-modal")) return;
    if (!document.getElementById("vaani-hud-styles")) {
      const style = document.createElement("style");
      style.id = "vaani-hud-styles";
      style.textContent = `
        @keyframes kmSpin { to { transform: rotate(360deg); } }
        @keyframes kmDotPulse { 0%, 80%, 100% { transform: scale(0.65); opacity: 0.4; } 40% { transform: scale(1.15); opacity: 1; } }
        @keyframes kmShimmer { 0% { background-position: -200% 0; } 100% { background-position: 200% 0; } }
        @keyframes kmPopAlert { 0% { opacity: 0; transform: translateY(-10px) scale(0.96); } 65% { opacity: 1; transform: translateY(2px) scale(1.01); } 100% { opacity: 1; transform: translateY(0) scale(1); } }
        @keyframes kmCardIn { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
        .km-spin { animation: kmSpin 0.9s linear infinite; }
        .km-dot { animation: kmDotPulse 1.2s ease-in-out infinite; }
        .km-shimmer { background: linear-gradient(90deg, rgba(20,108,60,0.08) 25%, rgba(245,158,11,0.16) 50%, rgba(20,108,60,0.08) 75%); background-size: 200% 100%; animation: kmShimmer 1.5s linear infinite; }
        .km-pop-alert { animation: kmPopAlert 0.28s cubic-bezier(0.22, 1, 0.36, 1) forwards; }
        .km-card-in { animation: kmCardIn 0.24s ease-out forwards; }
        @media (prefers-reduced-motion: reduce) {
          .km-spin, .km-dot, .km-shimmer, .km-pop-alert, .km-card-in { animation: none !important; }
        }
      `;
      document.head.appendChild(style);
    }
    const modal = document.createElement("div");
    modal.id = "vaani-voice-modal";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "vaani-modal-title");
    modal.className =
      "hidden fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-[#04120a]/75 backdrop-blur-md no-print";

    modal.innerHTML = `
      <div class="glass-panel rounded-t-3xl sm:rounded-3xl max-w-2xl w-full max-h-[92vh] flex flex-col overflow-hidden shadow-2xl border border-emerald-300/40">
        <!-- KhetMitra Telemetry Header (Responsive 2-row wrap on mobile so buttons never collide) -->
        <div class="px-4 sm:px-5 py-3 bg-gradient-to-r from-[#071f12] via-[#0d3520] to-[#145331] text-white space-y-2 shrink-0 border-b border-emerald-400/20">
          <div class="flex items-center justify-between gap-2">
            <div class="flex items-center gap-2.5 min-w-0">
              <div class="relative w-9 h-9 sm:w-10 sm:h-10 rounded-2xl bg-amber-400/20 border border-amber-300/45 flex items-center justify-center shrink-0">
                <svg class="w-4 h-4 sm:w-5 sm:h-5 text-amber-300" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-mic"></use></svg>
                <span class="absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse border border-[#071f12]"></span>
              </div>
              <div class="min-w-0">
                <div class="flex items-center gap-1.5 flex-wrap">
                  <h3 id="vaani-modal-title" class="text-sm sm:text-base font-extrabold tracking-tight truncate">KhetMitra · खेतमित्र</h3>
                  <span id="vaani-brain-pill" class="text-[10px] font-mono-ledger px-2 py-0.5 rounded-full bg-emerald-400/20 text-emerald-200 border border-emerald-300/35 whitespace-nowrap shrink-0">KhetMitra AI</span>
                </div>
              </div>
            </div>
            <button id="vaani-close-btn" type="button" class="min-h-[44px] min-w-[44px] rounded-xl bg-white/12 hover:bg-white/22 text-white flex items-center justify-center transition-colors shrink-0" aria-label="Close voice assistant">
              <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-x"></use></svg>
            </button>
          </div>
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p id="vaani-modal-sub" class="text-[11px] text-emerald-100/85 truncate max-w-full sm:max-w-[55%]">व्यक्तिगत प्रोफाइल, प्लॉट कार्य व पूर्ण वेबसाइट ऑटोमेशन एजेंट</p>
            <div class="flex flex-wrap items-center gap-1.5 shrink-0 max-w-full">
              <button id="vaani-mute-btn" type="button" aria-pressed="false" title="Mute or unmute voice output" class="min-h-[44px] px-2.5 py-1 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-[11px] font-bold text-emerald-100 whitespace-nowrap transition-colors flex items-center gap-1">
                <svg class="w-3.5 h-3.5 shrink-0" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use id="vaani-mute-icon-use" href="/static/icons-sprite.svg#icon-volume-2"></use></svg>
                <span id="vaani-mute-lbl">Sound</span>
              </button>
              <button id="vaani-handsfree-btn" type="button" aria-pressed="false" title="Toggle hands-free voice loop" class="min-h-[44px] px-2.5 py-1 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-[11px] font-bold text-emerald-100 whitespace-nowrap transition-colors">
                Auto-Mic: OFF
              </button>
              <button id="vaani-reset-chat-btn" type="button" title="Start fresh session" class="min-h-[44px] px-2.5 py-1 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-[11px] font-semibold text-white whitespace-nowrap transition-colors">
                New Chat
              </button>
            </div>
          </div>
        </div>

        <!-- Early-Stage Non-Farming Guardrail Pop-Out Alert -->
        <div id="vaani-guardrail-popout" role="alert" aria-live="assertive" class="hidden mx-3 sm:mx-5 mt-2.5 p-3 rounded-2xl bg-gradient-to-r from-rose-50 via-amber-50 to-rose-50 border-2 border-rose-400/80 shadow-lg flex items-start justify-between gap-2.5 shrink-0">
          <div class="flex items-start gap-2.5 min-w-0">
            <span class="w-7 h-7 rounded-xl bg-rose-600 text-white font-extrabold text-xs flex items-center justify-center shrink-0 shadow-xs">!</span>
            <div class="min-w-0">
              <p id="vaani-guardrail-title" class="text-xs font-extrabold text-rose-900">Farming Questions Only</p>
              <p id="vaani-guardrail-msg" class="text-[11px] sm:text-xs font-medium text-rose-950/90 leading-snug"></p>
            </div>
          </div>
          <button id="vaani-guardrail-dismiss" type="button" class="min-h-[44px] px-2.5 py-1 rounded-xl bg-white hover:bg-rose-100 border border-rose-300 text-[11px] font-bold text-rose-900 shrink-0 transition-colors">OK</button>
        </div>

        <p class="px-3 py-1.5 text-[11px] text-amber-900 bg-amber-50 border-b border-amber-200">Additional generated or spoken advice may use English or Hindi when regional translation is unavailable.</p>
        <!-- Scrollable Telemetry Briefing + Multi-Turn Conversation -->
        <div id="vaani-scroll-body" class="p-4 sm:p-5 space-y-3.5 overflow-y-auto flex-1 bg-gradient-to-b from-[#f7fcf9] to-[#edf6f1]">
          <!-- Personalized Proactive Briefing Card -->
          <div id="vaani-briefing-card" class="p-3.5 rounded-2xl bg-gradient-to-br from-[#0c2d1b] to-[#14472c] text-white shadow-md space-y-2.5 border border-emerald-500/30">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <p id="vaani-briefing-greeting" class="text-xs sm:text-sm font-bold text-amber-300">KhetMitra Initializing...</p>
              <span id="vaani-briefing-tasks" class="text-[10px] font-mono-ledger px-2 py-0.5 rounded-full bg-white/15 text-emerald-100">Syncing Plot</span>
            </div>
            <p id="vaani-briefing-plot" class="text-[11px] font-mono-ledger text-emerald-100/90"></p>
            <div>
              <p id="vaani-quick-label" class="text-[10px] uppercase tracking-wider text-emerald-200/80 font-bold mb-1.5">Personalized Smart Commands:</p>
              <div id="vaani-quick-chips" class="flex flex-wrap gap-1.5"></div>
            </div>
          </div>

          <!-- Voice Capture Status, Waveform & Phonetic Repairs -->
          <div id="vaani-stage-card" class="p-3 rounded-2xl bg-white/95 border border-emerald-900/12 space-y-2 shadow-2xs">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2 min-w-0">
                <span id="vaani-live-dot" class="w-2.5 h-2.5 rounded-full bg-emerald-600 shrink-0"></span>
                <span id="vaani-status-text" class="text-xs font-bold text-[#0f2418] truncate">माइक दबाकर बोलें या कोई भी काम लिखें</span>
              </div>
              <span id="vaani-provider-badge" class="hidden text-[10px] font-mono-ledger px-2 py-0.5 rounded-full bg-emerald-50 text-[#146c3c] border border-emerald-200 shrink-0"></span>
            </div>

            <div id="vaani-wave-bars" class="hidden h-7 flex items-center justify-center gap-1.5" aria-hidden="true">
              <span class="w-1.5 h-3 rounded-full bg-[#146c3c] transition-all duration-75"></span>
              <span class="w-1.5 h-5 rounded-full bg-[#146c3c] transition-all duration-75"></span>
              <span class="w-1.5 h-7 rounded-full bg-amber-500 transition-all duration-75"></span>
              <span class="w-1.5 h-5 rounded-full bg-[#146c3c] transition-all duration-75"></span>
              <span class="w-1.5 h-3 rounded-full bg-[#146c3c] transition-all duration-75"></span>
            </div>

            <div id="vaani-repairs-row" class="hidden flex flex-wrap gap-1.5 pt-1"></div>
          </div>

          <!-- Chronological Conversation Stream -->
          <div id="vaani-chat-log" class="space-y-3" aria-live="polite"></div>
        </div>

        <!-- Bottom Command Bar -->
        <div class="p-3.5 sm:p-4 bg-white border-t border-emerald-900/10 shrink-0">
          <form id="vaani-text-form" class="flex items-center gap-2">
            <button id="vaani-mic-toggle" type="button" class="min-h-[44px] min-w-[44px] px-3.5 rounded-xl bg-[#146c3c] hover:bg-[#0e532d] text-white font-bold text-xs shadow-sm transition-all flex items-center justify-center gap-1.5 shrink-0 active:scale-95" aria-label="Start or stop voice recording">
              <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-mic"></use></svg>
              <span id="vaani-mic-lbl">बोलें</span>
            </button>
            <input id="vaani-transcript-input" type="text" maxlength="1200" autocomplete="off"
              placeholder="बोलें या लिखें: 'मेरा दूसरा प्लॉट खोलो', 'खाद सेव करो', 'सिंचाई दर्ज करो'..."
              class="flex-1 min-h-[44px] px-3 py-2 rounded-xl border border-emerald-900/18 bg-[#f8fcfa] text-xs sm:text-sm font-medium text-[#0f2418] focus:outline-none focus:border-[#146c3c]" />
            <button id="vaani-send-btn" type="submit" class="btn-shine min-h-[44px] min-w-[44px] px-3.5 rounded-xl bg-amber-400 hover:bg-amber-300 text-[#0b2818] font-bold text-xs transition-colors flex items-center justify-center shrink-0" aria-label="Send query">
              <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-send"></use></svg>
            </button>
          </form>
        </div>
      </div>
    `;
    document.body.appendChild(modal);
    window.KhetI18n.collectStatic(modal);
    window.KhetI18n.localizeStatic(getLang(), window.KhetI18n.getRevision(), "voice_static_ui");

    document.getElementById("vaani-close-btn").addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });
    document.getElementById("vaani-mic-toggle").addEventListener("click", toggleRecording);
    updateMuteButtonUI();
    document.getElementById("vaani-mute-btn")?.addEventListener("click", () => {
      state.isMuted = !state.isMuted;
      localStorage.setItem("ks_mitra_muted", state.isMuted ? "1" : "0");
      if (state.isMuted) stopAudioPlayback();
      updateMuteButtonUI();
      const lang = getLang();
      setStatus(
        state.isMuted
          ? (lang !== "hi" ? "Voice muted — replies shown as text" : "आवाज़ बंद (म्यूट) — उत्तर केवल टेक्स्ट में दिखेंगे")
          : (lang !== "hi" ? "Voice sound active — KhetMitra will speak" : "आवाज़ चालू — खेतमित्र अब बोलकर जवाब देगा"),
        "idle"
      );
    });
    document.getElementById("vaani-handsfree-btn").addEventListener("click", () => {
      state.handsFree = !state.handsFree;
      const b = document.getElementById("vaani-handsfree-btn");
      if (b) {
        b.setAttribute("aria-pressed", String(state.handsFree));
        b.textContent = state.handsFree ? "Auto-Mic: ON" : "Auto-Mic: OFF";
        b.className = state.handsFree
          ? "min-h-[44px] px-2.5 py-1 rounded-xl bg-amber-400 text-[#0b2818] border border-amber-300 text-[11px] font-extrabold whitespace-nowrap transition-colors"
          : "min-h-[44px] px-2.5 py-1 rounded-xl bg-white/10 hover:bg-white/20 border border-white/20 text-[11px] font-bold text-emerald-100 whitespace-nowrap transition-colors";
      }
    });
    document.getElementById("vaani-guardrail-dismiss")?.addEventListener("click", hideGuardrailPopout);
    document.getElementById("vaani-reset-chat-btn").addEventListener("click", () => {
      state.sessionId = createSessionId();
      sessionStorage.setItem("ks_mitra_sid", state.sessionId);
      hideGuardrailPopout();
      const log = document.getElementById("vaani-chat-log");
      if (log) log.innerHTML = "";
      loadPersonalBriefing();
    });
    document.getElementById("vaani-text-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = document.getElementById("vaani-transcript-input");
      const val = (input?.value || "").trim();
      if (val) {
        input.value = "";
        sendChatQuery(val, val, "typed");
      }
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && state.isOpen) closeModal();
    });
  }

  function renderPromptChips(prompts) {
    const box = document.getElementById("vaani-quick-chips");
    if (!box) return;
    box.innerHTML = (prompts || [])
      .map(
        (item) =>
          `<button type="button" data-vaani-q="${esc(item.query)}" class="min-h-[44px] px-2.5 py-1 rounded-xl bg-white/12 hover:bg-white/22 border border-white/20 text-[11px] font-semibold text-white transition-colors">${esc(item.label)}</button>`
      )
      .join("");
    box.querySelectorAll("[data-vaani-q]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = btn.getAttribute("data-vaani-q");
        if (q) sendChatQuery(q, q, "khetmitra-chip");
      });
    });
  }

  async function loadPersonalBriefing() {
    const lang = getLang();
    const isHi = lang === "hi";
    const subEl = document.getElementById("vaani-modal-sub");
    const qLbl = document.getElementById("vaani-quick-label");
    const inputEl = document.getElementById("vaani-transcript-input");
    const micLbl = document.getElementById("vaani-mic-lbl");

    if (subEl) {
      window.KhetI18n.setText(subEl, "Profile-Aware, Multi-Step Planning & Autonomous Platform Control", isHi ? "व्यक्तिगत प्रोफाइल, प्लॉट कार्य व पूर्ण वेबसाइट ऑटोमेशन एजेंट" : "Profile-Aware, Multi-Step Planning & Autonomous Platform Control", getLang(), "textContent");
    }
    if (qLbl) window.KhetI18n.setText(qLbl, "Personalized Smart Commands:", isHi ? "आपके खेत के लिए स्मार्ट कमांड:" : "Personalized Smart Commands:", getLang(), "textContent");
    if (inputEl && !inputEl.value) {
      window.KhetI18n.setText(inputEl, "Ask or command: 'Switch to mustard plot & save NPK', 'Log irrigation done'...", isHi ? "बोलें या लिखें: 'मेरे प्लॉट पर आज का काम बताओ', 'खाद सेव करो', 'FPO खोलो'..." : "Ask or command: 'Switch to mustard plot & save NPK', 'Log irrigation done'...", getLang(), "placeholder");
    }
    if (micLbl && !state.isRecording) micLbl.textContent = window.KhetI18n.translate("Speak", isHi ? "बोलें" : "Speak", lang);

    const ctx = getContextSnapshot();
    if (ctx.area_confirmation_required) {
      const plot = document.getElementById("vaani-briefing-plot");
      if (plot) plot.textContent = window.KhetLandArea?.msg(lang, "pending") || "Confirm the field area before planning.";
      renderPromptChips([]);
      return;
    }
    const params = new URLSearchParams({
      lang,
      crop: ctx.crop || "wheat",
      area_ha: String(ctx.area_ha || 1.0),
      district: ctx.district || "Ghazipur",
      zone: ctx.zone || "zone4",
    });

    try {
      const res = await fetch(`/api/v1/voice/briefing?${params.toString()}`, {
        headers: getToken() ? { Authorization: `Bearer ${getToken()}` } : {},
      });
      if (!res.ok) return;
      const b = await res.json();
      const gEl = document.getElementById("vaani-briefing-greeting");
      const pEl = document.getElementById("vaani-briefing-plot");
      const tEl = document.getElementById("vaani-briefing-tasks");
      const brainEl = document.getElementById("vaani-brain-pill");

      if (gEl) gEl.textContent = b.greeting;
      if (pEl) pEl.textContent = b.active_plot_summary || "";
      if (brainEl && b.agent_brain) brainEl.textContent = b.agent_brain;
      if (tEl) {
        if (b.authenticated) {
          tEl.textContent = isHi ? `${b.pending_tasks_count} लंबित कार्य` : `${b.pending_tasks_count} Tasks Pending`;
        } else {
          window.KhetI18n.setText(tEl, "Guest Workspace", isHi ? "अतिथि मोड" : "Guest Workspace", getLang(), "textContent");
        }
      }
      renderPromptChips(b.suggested_prompts);
      const activeLastCard = document.getElementById("vaani-chat-log")?.lastElementChild;
      if (activeLastCard) scrollExchangeToTop(activeLastCard, true);
    } catch (_) {}
  }

  function setStatus(msg, mode) {
    const txt = document.getElementById("vaani-status-text");
    const dot = document.getElementById("vaani-live-dot");
    const wave = document.getElementById("vaani-wave-bars");
    const micBtn = document.getElementById("vaani-mic-toggle");
    const micLbl = document.getElementById("vaani-mic-lbl");
    const isHi = getLang() === "hi";
    if (txt) txt.textContent = msg;
    if (dot) {
      dot.className =
        mode === "recording"
          ? "w-2.5 h-2.5 rounded-full bg-rose-500 animate-ping shrink-0"
          : mode === "busy"
            ? "w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse shrink-0"
            : "w-2.5 h-2.5 rounded-full bg-emerald-600 shrink-0";
    }
    if (wave) wave.classList.toggle("hidden", mode !== "recording");
    if (micBtn) {
      micBtn.classList.toggle("bg-rose-600", mode === "recording");
      micBtn.classList.toggle("hover:bg-rose-700", mode === "recording");
      micBtn.classList.toggle("bg-[#146c3c]", mode !== "recording");
    }
    if (micLbl) {
      micLbl.textContent = mode === "recording" ? window.KhetI18n.translate("Stop", isHi ? "रोकें" : "Stop", getLang()) : window.KhetI18n.translate("Speak", isHi ? "बोलें" : "Speak", getLang());
    }
  }

  function stopAudioPlayback() {
    if (state.currentAudio) {
      try {
        state.currentAudio.pause();
      } catch (_) {}
      state.currentAudio = null;
    }
    if ("speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch (_) {}
    }
  }

  function maybeAutoRelisten() {
    if (state.handsFree && state.isOpen && !state.isRecording) {
      setTimeout(() => {
        if (state.handsFree && state.isOpen && !state.isRecording) toggleRecording();
      }, 350);
    }
  }

  function formatForSpeech(text, lang) {
    let cleaned = String(text || "").trim();
    if (!cleaned) return "";
    const baseLang = String(lang || getLang() || "hi").toLowerCase().split("-")[0];
    const useHi = baseLang === "hi" || baseLang === "mr" || baseLang === "pa";

    cleaned = cleaned
      .replace(/\[([^\]]+)\]\([^\)]+\)/g, "$1")
      .replace(/[*_`#]+/g, "")
      .replace(/→|->/g, ", ")
      .replace(/\s*[·•|]\s*/g, ", ");

    let prev;
    do {
      prev = cleaned;
      cleaned = cleaned.replace(/(\d),(\d{2,3})(?=(?:,|\b))/g, "$1$2");
    } while (prev !== cleaned);

    cleaned = cleaned.replace(/\b(\d{3,4})-(\d{3,4})-(\d{3,5})\b/g, "$1, $2, $3");

    cleaned = cleaned
      .replace(/\b(?:kg|kgs|kilo)\s*\/\s*ha(?![A-Za-z])/gi, useHi ? " किलोग्राम प्रति हेक्टेयर" : " kilograms per hectare")
      .replace(/किग्रा\.?\s*\/\s*(?:हे\.?|हेक्टेयर)/g, " किलोग्राम प्रति हेक्टेयर")
      .replace(/\b(?:mt|t|tons?|tonnes?)\s*\/\s*ha(?![A-Za-z])/gi, useHi ? " टन प्रति हेक्टेयर" : " tonnes per hectare")
      .replace(/\b(?:q|qt|qtl)\s*\/\s*ha(?![A-Za-z])/gi, useHi ? " क्विंटल प्रति हेक्टेयर" : " quintals per hectare")
      .replace(/\bbags?\s*\/\s*ha(?![A-Za-z])/gi, useHi ? " बोरी प्रति हेक्टेयर" : " bags per hectare")
      .replace(/\b(?:gm?|grams?)\s*\/\s*[Ll](?![A-Za-z])/g, useHi ? " ग्राम प्रति लीटर" : " grams per liter")
      .replace(/\b(?:ml|mL)\s*\/\s*[Ll](?![A-Za-z])/g, useHi ? " मिलीलीटर प्रति लीटर" : " milliliters per liter")
      .replace(/\bkm\s*\/\s*h(?:r|rs)?\b|\bkmph\b/gi, useHi ? " किलोमीटर प्रति घंटा" : " kilometers per hour")
      .replace(/किमी\s*\/\s*घंटा/g, " किलोमीटर प्रति घंटा");

    const perMap = {
      ha: useHi ? "हेक्टेयर" : "hectare",
      hectare: useHi ? "हेक्टेयर" : "hectare",
      hectares: useHi ? "हेक्टेयर" : "hectare",
      qtl: useHi ? "क्विंटल" : "quintal",
      qt: useHi ? "क्विंटल" : "quintal",
      q: useHi ? "क्विंटल" : "quintal",
      kg: useHi ? "किलोग्राम" : "kilogram",
      gm: useHi ? "ग्राम" : "gram",
      g: useHi ? "ग्राम" : "gram",
      ml: useHi ? "मिलीलीटर" : "milliliter",
      ltr: useHi ? "लीटर" : "liter",
      l: useHi ? "लीटर" : "liter",
      acre: useHi ? "एकड़" : "acre",
      bigha: useHi ? "बीघा" : "bigha",
      bag: useHi ? "बोरी" : "bag",
      day: useHi ? "दिन" : "day",
    };
    cleaned = cleaned.replace(
      /\s*\/\s*(ha|hectares?|qtl|qt|q|kg|gm|g|ml|ltr|l|acre|bigha|bag|day)(?![A-Za-z])/gi,
      (_, u) => (useHi ? " प्रति " : " per ") + (perMap[u.toLowerCase()] || u)
    );

    cleaned = cleaned
      .replace(/(?:₹|\bRs\.?|\bINR)\s*(\d+(?:\.\d+)?)/gi, (_, n) => (useHi ? `${n} रुपये` : `${n} rupees`))
      .replace(/₹/g, useHi ? " रुपये " : " rupees ")
      .replace(/°\s*[Cc]\b|℃/g, useHi ? " डिग्री सेल्सियस" : " degrees Celsius")
      .replace(/(\d+(?:\.\d+)?)\s*%/g, (_, n) => (useHi ? `${n} प्रतिशत` : `${n} percent`))
      .replace(/किग्रा\.?/g, "किलोग्राम")
      .replace(/क्विं\.?/g, "क्विंटल")
      .replace(/मिमी\.?/g, "मिलीमीटर")
      .replace(/किमी\.?/g, "किलोमीटर")
      .replace(/(\d+(?:\.\d+)?)\s*[Hh][Aa](?![A-Za-z])/g, (_, n) =>
        useHi ? `${n} हेक्टेयर` : `${n} ${parseFloat(n) > 1 ? "hectares" : "hectare"}`
      )
      .replace(/\bper\s+[Hh][Aa](?![A-Za-z])/g, useHi ? "प्रति हेक्टेयर" : "per hectare")
      .replace(/(^|[^A-Za-z])ha(?![A-Za-z])/g, (_, pre) => pre + (useHi ? "हेक्टेयर" : "hectare"))
      .replace(/(\d+(?:\.\d+)?)\s*(?:qtl|QTL|qt|q)(?![A-Za-z])/g, (_, n) => (useHi ? `${n} क्विंटल` : `${n} quintal`))
      .replace(/\bqtl(?![A-Za-z])/gi, useHi ? "क्विंटल" : "quintal")
      .replace(/(\d+(?:\.\d+)?)\s*kgs?(?![A-Za-z])/gi, (_, n) => (useHi ? `${n} किलोग्राम` : `${n} kilograms`))
      .replace(/(\d+(?:\.\d+)?)\s*(?:gm|g)(?![A-Za-z])/g, (_, n) => (useHi ? `${n} ग्राम` : `${n} grams`))
      .replace(/(\d+(?:\.\d+)?)\s*ml(?![A-Za-z])/gi, (_, n) => (useHi ? `${n} मिलीलीटर` : `${n} milliliters`))
      .replace(/(\d+(?:\.\d+)?)\s*(?:ltr|L)(?![A-Za-z])/g, (_, n) => (useHi ? `${n} लीटर` : `${n} liters`))
      .replace(/(\d+(?:\.\d+)?)\s*mm(?![A-Za-z])/gi, (_, n) => (useHi ? `${n} मिलीमीटर` : `${n} millimeters`))
      .replace(/(\d+(?:\.\d+)?)\s*cm(?![A-Za-z])/gi, (_, n) => (useHi ? `${n} सेंटीमीटर` : `${n} centimeters`))
      .replace(/(\d+(?:\.\d+)?)\s*km(?![A-Za-z])/gi, (_, n) => (useHi ? `${n} किलोमीटर` : `${n} kilometers`))
      .replace(/(\d+(?:\.\d+)?)\s*ac(?![A-Za-z])/gi, (_, n) => (useHi ? `${n} एकड़` : `${n} acre`));

    cleaned = cleaned.replace(/(^|[^A-Za-z])(\d{1,3}(?:\.\d+)?)\s*[–—-]\s*(\d{1,3}(?:\.\d+)?)(?![-\d])/g, (_, pre, a, b) =>
      useHi ? `${pre}${a} से ${b}` : `${pre}${a} to ${b}`
    );

    const acros = useHi
      ? { NPK: "एन पी के", DAP: "डी ए पी", MOP: "एम ओ पी", SSP: "एस एस पी", MSP: "एम एस पी", FPO: "एफ पी ओ", KVK: "के वी के", SHC: "मृदा स्वास्थ्य कार्ड", PKVY: "पी के वी वाई", ICAR: "आई सी ए आर", FYM: "गोबर की खाद" }
      : { NPK: "N P K", DAP: "D A P", MOP: "M O P", SSP: "S S P", MSP: "M S P", FPO: "F P O", KVK: "K V K", SHC: "Soil Health Card", PKVY: "P K V Y", ICAR: "I C A R", FYM: "farmyard manure" };
    Object.keys(acros).forEach((k) => {
      cleaned = cleaned.replace(new RegExp(`(^|[^A-Za-z])${k}(?![A-Za-z])`, "g"), `$1${acros[k]}`);
    });
    cleaned = cleaned
      .replace(/(^|[^A-Za-z])pH(?![A-Za-z])/g, useHi ? "$1पी एच" : "$1p H")
      .replace(/(^|[^A-Za-z])ZnSO4(?![A-Za-z])/g, useHi ? "$1जिंक सल्फेट" : "$1Zinc Sulphate")
      .replace(/(^|[^A-Za-z])KhetMitra(?![A-Za-z])/g, useHi ? "$1खेतमित्र" : "$1Khet Mitra");

    return cleaned.replace(/\s{2,}/g, " ").replace(/ ,/g, ",").trim();
  }

  function playBase64Audio(b64, fallbackText, lang, forceManual) {
    stopAudioPlayback();
    if (state.isMuted && !forceManual) {
      maybeAutoRelisten();
      return;
    }
    if (b64) {
      try {
        const audio = new Audio(`data:audio/mpeg;base64,${b64}`);
        state.currentAudio = audio;
        audio.onended = maybeAutoRelisten;
        audio.play().catch(() => {});
        return;
      } catch (_) {}
    }
    if (fallbackText && "speechSynthesis" in window) {
      try {
        const spoken = formatForSpeech(fallbackText, lang);
        const u = new SpeechSynthesisUtterance(spoken);
        u.lang = SPEECH_LOCALE_MAP[lang] || "hi-IN";
        u.onend = maybeAutoRelisten;
        window.speechSynthesis.speak(u);
      } catch (_) {}
    }
  }

  function playMessageReplay(data) {
    stopAudioPlayback();
    if (data.audio_base64) {
      playBase64Audio(data.audio_base64, data.reply_text, data.reply_language, true);
      return;
    }
    if (!data.reply_text) return;
    try {
      const ttsUrl = `/api/v1/tts/synthesize?text=${encodeURIComponent(data.reply_text.slice(0, 1800))}&lang=${encodeURIComponent(data.reply_language || getLang())}`;
      const audio = new Audio(ttsUrl);
      state.currentAudio = audio;
      audio.onerror = () => playBase64Audio(null, data.reply_text, data.reply_language, true);
      audio.play().catch(() => playBase64Audio(null, data.reply_text, data.reply_language, true));
    } catch (_) {
      playBase64Audio(null, data.reply_text, data.reply_language, true);
    }
  }

  function renderRepairs(repairs, provider) {
    const badge = document.getElementById("vaani-provider-badge");
    const row = document.getElementById("vaani-repairs-row");
    if (badge) {
      if (provider) {
        badge.textContent = provider;
        badge.classList.remove("hidden");
      } else {
        badge.classList.add("hidden");
      }
    }
    if (!row) return;
    if (!repairs || repairs.length === 0) {
      row.innerHTML = "";
      row.classList.add("hidden");
      return;
    }
    row.classList.remove("hidden");
    row.innerHTML = repairs
      .slice(0, 6)
      .map(
        (r) =>
          `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-emerald-50 border border-emerald-200 text-[11px] font-medium text-[#0f2418]"><span class="line-through text-rose-600/80">${esc(r.raw_token)}</span> → <strong class="text-[#146c3c]">${esc(r.repaired_token)}</strong></span>`
      )
      .join("");
  }

  function applyUIActions(actions) {
    if (!Array.isArray(actions) || actions.length === 0) return;
    if (window.KhetSathiVaaniHost?.applyActions) {
      window.KhetSathiVaaniHost.applyActions(actions);
    }
    if (actions.some((a) => a && a.action === "set_language")) {
      setTimeout(() => syncLanguage(), 150);
    }
  }

  async function sendFeedback(interactionId, helpful, btnEl) {
    const corrected = helpful
      ? ""
      : window.prompt(getLang() === "en" ? "Enter corrected text (optional):" : "सही शब्द लिखें (वैकल्पिक):") || "";
    try {
      await fetch("/api/v1/voice/feedback", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
        },
        body: JSON.stringify({
          interaction_id: interactionId,
          transcript: state.lastTranscript,
          corrected_text: corrected,
          helpful,
        }),
      });
      if (btnEl) {
        btnEl.textContent = helpful ? "✓ धन्यवाद" : "✓ सहेजा";
        btnEl.disabled = true;
      }
    } catch (_) {}
  }

  let guardrailTimer = null;

  function hideGuardrailPopout() {
    if (guardrailTimer) {
      clearTimeout(guardrailTimer);
      guardrailTimer = null;
    }
    const pop = document.getElementById("vaani-guardrail-popout");
    if (pop) {
      pop.classList.add("hidden");
      pop.classList.remove("km-pop-alert");
    }
  }

  function showGuardrailPopout(message, lang) {
    const pop = document.getElementById("vaani-guardrail-popout");
    const titleEl = document.getElementById("vaani-guardrail-title");
    const msgEl = document.getElementById("vaani-guardrail-msg");
    if (!pop) return;
    if (guardrailTimer) clearTimeout(guardrailTimer);
    const isEn = (lang || getLang()) === "en";
    if (titleEl) {
      titleEl.textContent = isEn ? "Farming & Agriculture Only" : "केवल खेती-किसानी से जुड़े प्रश्न पूछें";
    }
    if (msgEl) {
      msgEl.textContent = message || (isEn ? "We can't answer non-farming questions." : "हम गैर-कृषि प्रश्नों का उत्तर नहीं दे सकते।");
    }
    pop.classList.remove("hidden", "km-pop-alert");
    void pop.offsetWidth;
    pop.classList.add("km-pop-alert");
    guardrailTimer = setTimeout(hideGuardrailPopout, 9000);
  }

  function scrollExchangeToTop(card, instant) {
    const scrollBody = document.getElementById("vaani-scroll-body");
    if (!scrollBody || !card) return;
    const align = () => {
      const bodyRect = scrollBody.getBoundingClientRect();
      const cardRect = card.getBoundingClientRect();
      const targetTop = Math.max(0, scrollBody.scrollTop + (cardRect.top - bodyRect.top) - 10);
      if (instant) {
        scrollBody.scrollTop = targetTop;
      } else {
        scrollBody.scrollTo({ top: targetTop, behavior: "smooth" });
      }
    };
    requestAnimationFrame(() => requestAnimationFrame(align));
  }

  function createLoadingExchangeCard(userText, lang) {
    const log = document.getElementById("vaani-chat-log");
    if (!log) return { card: null, stopTimer: () => {} };
    const isEn = lang === "en";
    const stages = isEn
      ? [
          "Checking topic & analyzing your farm context...",
          "Running ICAR, weather & soil engines...",
          "Preparing grounded KhetMitra response...",
        ]
      : [
          "सवाल व खेत प्रोफ़ाइल की जांच हो रही है...",
          "खाद, मौसम व मिट्टी डेटा का विश्लेषण जारी है...",
          "खेतमित्र का सटीक उत्तर तैयार हो रहा है...",
        ];

    const card = document.createElement("div");
    card.className = "space-y-2.5 km-card-in";
    card.innerHTML = `
      <div class="flex justify-end">
        <div class="max-w-[85%] px-3.5 py-2 rounded-2xl rounded-br-sm bg-[#146c3c] text-white text-xs sm:text-sm font-medium shadow-sm">${esc(userText)}</div>
      </div>
      <div data-km-loading-box class="p-3.5 rounded-2xl rounded-tl-sm bg-white border border-emerald-900/15 shadow-sm space-y-2.5">
        <div class="flex items-center justify-between gap-2">
          <div class="flex items-center gap-2.5 min-w-0">
            <span class="w-5 h-5 rounded-full border-2 border-emerald-200 border-t-[#146c3c] border-r-amber-400 km-spin shrink-0" aria-hidden="true"></span>
            <span class="text-xs font-bold text-[#0f2418] truncate" data-km-load-stage>${esc(stages[0])}</span>
          </div>
          <div class="flex items-center gap-1 shrink-0" aria-hidden="true">
            <span class="w-1.5 h-1.5 rounded-full bg-[#146c3c] km-dot" style="animation-delay:0ms"></span>
            <span class="w-1.5 h-1.5 rounded-full bg-amber-500 km-dot" style="animation-delay:160ms"></span>
            <span class="w-1.5 h-1.5 rounded-full bg-[#146c3c] km-dot" style="animation-delay:320ms"></span>
          </div>
        </div>
        <div class="space-y-1.5 pt-0.5" aria-hidden="true">
          <div class="h-2.5 w-4/5 rounded-full km-shimmer"></div>
          <div class="h-2.5 w-3/5 rounded-full km-shimmer"></div>
        </div>
      </div>
    `;
    log.classList.add("pb-28");
    log.appendChild(card);
    scrollExchangeToTop(card, false);

    let stepIdx = 0;
    const stageEl = card.querySelector("[data-km-load-stage]");
    const intervalId = setInterval(() => {
      stepIdx = (stepIdx + 1) % stages.length;
      if (stageEl) stageEl.textContent = stages[stepIdx];
    }, 1500);

    return {
      card,
      stopTimer: () => clearInterval(intervalId),
    };
  }

  function populateExchangeCard(existingCard, userText, data) {
    const log = document.getElementById("vaani-chat-log");
    if (!log) return;

    const brainEl = document.getElementById("vaani-brain-pill");
    if (brainEl && data.agent_mode) brainEl.textContent = data.agent_mode;

    const card = existingCard || document.createElement("div");
    card.className = "space-y-2.5 km-card-in";

    const isBlocked = Boolean(data.guardrail_blocked || data.agent_mode === "khetmitra-guardrail");
    const stepsHtml = (data.steps || [])
      .map(
        (s) =>
          `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md ${isBlocked ? "bg-rose-50 text-rose-800 border-rose-200" : "bg-[#0f2418]/5 text-[#146c3c] border-emerald-900/12"} border text-[10px] font-mono-ledger font-semibold">${s.status === "done" ? "✓" : "!"} ${esc(s.tool_name)}: ${esc(s.detail)}</span>`
      )
      .join("");

    const citationsHtml = (data.citations || [])
      .map(
        (c) =>
          `<div class="px-2.5 py-1.5 rounded-xl bg-emerald-50 border border-emerald-200/80 text-[11px] text-[#0f2418]"><strong class="text-[#146c3c]">${esc(c.tool_name)}:</strong> ${esc(c.summary)}</div>`
      )
      .join("");

    const isEnReply = (data.reply_language || getLang()) === "en";
    const replayLbl = isEnReply ? "Listen Again" : "दोबारा सुनें";
    const upLbl = isEnReply ? "👍 Helpful" : "👍 सही";
    const downLbl = isEnReply ? "✏️ Fix" : "✏️ सुधार";

    const kvkHtml = data.kvk_escalated
      ? `<div class="p-2.5 rounded-xl bg-amber-50 border border-amber-300 text-xs font-semibold text-amber-950 flex items-center justify-between gap-2">
          <span>${isEnReply ? "⚠️ KVK Expert Consultation Recommended" : "⚠️ KVK विशेषज्ञ सलाह अनुशंसित"}</span>
          <a href="tel:${esc(data.kvk_helpline || "18001801551")}" class="px-2.5 py-1 rounded-lg bg-amber-400 text-[#0b2818] font-bold whitespace-nowrap">Call ${esc(data.kvk_helpline || "1800-180-1551")}</a>
         </div>`
      : "";

    const fpPrefix = isBlocked ? (isEnReply ? "Try a farming question:" : "खेती से जुड़ा प्रश्न चुनें:") : "";
    const followUpsHtml = (data.follow_up_prompts || [])
      .slice(0, 3)
      .map(
        (fp) =>
          `<button type="button" data-khetmitra-fp="${esc(fp)}" class="min-h-[44px] px-2.5 py-1 rounded-xl bg-[#f2f9f5] hover:bg-emerald-100 border border-emerald-200 text-[11px] font-semibold text-[#146c3c] transition-colors">${esc(fp)}</button>`
      )
      .join("");

    const replyBoxClass = isBlocked
      ? "p-3.5 rounded-2xl rounded-tl-sm bg-rose-50/90 border border-rose-300 shadow-sm space-y-2.5"
      : "p-3.5 rounded-2xl rounded-tl-sm bg-white border border-emerald-900/12 shadow-sm space-y-2.5";

    card.innerHTML = `
      <div class="flex justify-end">
        <div class="max-w-[85%] px-3.5 py-2 rounded-2xl rounded-br-sm bg-[#146c3c] text-white text-xs sm:text-sm font-medium shadow-sm">${esc(userText)}</div>
      </div>
      <div class="${replyBoxClass}">
        <div class="flex items-center justify-between gap-2 text-[10px] font-mono-ledger ${isBlocked ? "text-rose-800" : "text-[#3e5749]"}">
          <span>${esc(data.agent_mode || "khetmitra")} · ${esc(data.intent)} (${Math.round((data.intent_confidence || 0) * 100)}%)</span>
          <span>${esc(data.latency_ms)} ms</span>
        </div>
        ${stepsHtml ? `<div class="flex flex-wrap gap-1">${stepsHtml}</div>` : ""}
        <p class="text-xs sm:text-sm ${isBlocked ? "text-rose-950 font-semibold" : "text-[#0f2418] font-medium"} leading-relaxed whitespace-pre-line">${esc(data.reply_text)}</p>
        ${kvkHtml}
        ${citationsHtml ? `<div class="flex flex-wrap gap-1.5">${citationsHtml}</div>` : ""}
        ${followUpsHtml ? `<div class="space-y-1 pt-1">${fpPrefix ? `<p class="text-[10px] font-bold text-[#3e5749]">${esc(fpPrefix)}</p>` : ""}<div class="flex flex-wrap gap-1.5">${followUpsHtml}</div></div>` : ""}
        <div class="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-emerald-900/8">
          <button type="button" data-vaani-replay class="min-h-[44px] px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-[#146c3c] text-[11px] font-bold flex items-center gap-1">
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="1.8"><use href="/static/icons-sprite.svg#icon-volume-2"></use></svg>
            <span>${replayLbl}</span>
          </button>
          <div class="flex items-center gap-1.5">
            <button type="button" data-vaani-up class="min-h-[44px] px-2.5 py-1 rounded-lg bg-white hover:bg-emerald-50 border border-emerald-900/15 text-[11px] font-semibold">${upLbl}</button>
            <button type="button" data-vaani-down class="min-h-[44px] px-2.5 py-1 rounded-lg bg-white hover:bg-amber-50 border border-emerald-900/15 text-[11px] font-semibold">${downLbl}</button>
          </div>
        </div>
      </div>
    `;

    if (!existingCard) {
      log.classList.add("pb-28");
      log.appendChild(card);
    }
    // Keep question visible at top (instant re-anchor avoids race with popout/briefing resize)
    scrollExchangeToTop(card, true);

    card.querySelectorAll("[data-khetmitra-fp]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = btn.getAttribute("data-khetmitra-fp");
        if (q) sendChatQuery(q, q, "khetmitra-followup");
      });
    });
    card.querySelector("[data-vaani-replay]")?.addEventListener("click", () => {
      playMessageReplay(data);
    });
    card.querySelector("[data-vaani-up]")?.addEventListener("click", (e) => sendFeedback(data.interaction_id, true, e.currentTarget));
    card.querySelector("[data-vaani-down]")?.addEventListener("click", (e) => sendFeedback(data.interaction_id, false, e.currentTarget));
  }

  async function sendChatQuery(transcript, rawTranscript, providerName) {
    const lang = getLang();
    state.lastTranscript = transcript;
    hideGuardrailPopout();
    setStatus(lang === "en" ? "KhetMitra analyzing profile, executing tools & syncing UI..." : "खेतमित्र प्रोफाइल जांच कर टूल्स व कार्य निष्पादित कर रहा है...", "busy");
    const loader = createLoadingExchangeCard(transcript, lang);
    try {
      const res = await fetch("/api/v1/voice/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(getToken() ? { Authorization: `Bearer ${getToken()}` } : {}),
        },
        body: JSON.stringify({
          transcript,
          raw_transcript: rawTranscript || transcript,
          asr_provider: providerName || "typed",
          session_id: state.sessionId,
          language: lang,
          include_audio: !state.isMuted,
          context: getContextSnapshot(),
        }),
      });
      loader.stopTimer();
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      state.lastInteractionId = data.interaction_id;
      renderRepairs(data.repairs, providerName);
      if (data.guardrail_blocked || data.agent_mode === "khetmitra-guardrail") {
        showGuardrailPopout(data.reply_text, data.reply_language || lang);
      }
      populateExchangeCard(loader.card, data.cleaned_transcript || transcript, data);
      try {
        applyUIActions(data.ui_actions);
      } catch (uiErr) {
        console.warn("KhetMitra UI sync note:", uiErr);
      }
      playBase64Audio(data.audio_base64, data.reply_text, data.reply_language);
      setStatus(
        data.guardrail_blocked
          ? (lang === "en" ? "Farming questions only — ask crop, soil, weather or mandi queries" : "केवल खेती-किसानी से जुड़े प्रश्न पूछें")
          : (lang === "en" ? "Ready — ask next command or tap Speak" : "तैयार — अगला सवाल पूछें या बोलें दबाएं"),
        "idle"
      );
    } catch (err) {
      loader.stopTimer();
      if (loader.card) {
        const box = loader.card.querySelector("[data-km-loading-box]");
        if (box) {
          box.className = "p-3.5 rounded-2xl rounded-tl-sm bg-rose-50 border border-rose-200 text-xs text-rose-900 font-medium";
          box.textContent = lang !== "hi" ? "Unable to reach KhetMitra right now. Please try again." : "अभी खेतमित्र से संपर्क नहीं हो पाया, कृपया पुनः प्रयास करें।";
        }
      }
      setStatus(lang === "en" ? "Voice agent temporarily unavailable" : "संपर्क में समस्या आई, पुनः प्रयास करें", "idle");
    }
  }

  function cleanupAudioGraph() {
    if (state.rafId) {
      cancelAnimationFrame(state.rafId);
      state.rafId = null;
    }
    if (state.audioStream) {
      state.audioStream.getTracks().forEach((t) => t.stop());
      state.audioStream = null;
    }
    if (state.audioCtx) {
      try {
        state.audioCtx.close();
      } catch (_) {}
      state.audioCtx = null;
    }
    state.mediaRecorder = null;
  }

  async function stopAndUploadRecording() {
    if (!state.isRecording) return;
    state.isRecording = false;
    const rec = state.mediaRecorder;
    if (rec && rec.state !== "inactive") {
      try {
        rec.stop();
      } catch (_) {
        cleanupAudioGraph();
      }
    } else {
      cleanupAudioGraph();
    }
  }

  function tryBrowserWebSpeechFallback(lang) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      setStatus(
        lang === "en" ? "Microphone unavailable — type or tap an example above" : "माइक उपलब्ध नहीं — ऊपर कमांड चुनें या लिखें",
        "idle"
      );
      document.getElementById("vaani-transcript-input")?.focus();
      return;
    }
    try {
      const r = new SpeechRec();
      r.lang = SPEECH_LOCALE_MAP[lang] || "hi-IN";
      r.interimResults = false;
      r.maxAlternatives = 1;
      state.recognition = r;
      setStatus(lang === "en" ? "Listening (Browser Speech)..." : "सुन रहे हैं (ब्राउज़र स्पीच)...", "recording");
      r.onresult = (evt) => {
        const txt = evt.results?.[0]?.[0]?.transcript || "";
        if (txt) sendChatQuery(txt, txt, "browser-webspeech");
      };
      r.onerror = () => setStatus(lang === "en" ? "Mic blocked — type below" : "माइक अनुमति नहीं — नीचे टाइप करें", "idle");
      r.onend = () => {
        state.recognition = null;
      };
      r.start();
    } catch (_) {
      setStatus(lang === "en" ? "Type your query below" : "अपना सवाल नीचे लिखें", "idle");
    }
  }

  async function toggleRecording() {
    if (state.isRecording) {
      await stopAndUploadRecording();
      return;
    }
    stopAudioPlayback();
    const lang = getLang();

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === "undefined") {
      tryBrowserWebSpeechFallback(lang);
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      state.audioStream = stream;
      state.chunks = [];

      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      const ctx = new AudioCtx();
      state.audioCtx = ctx;
      const src = ctx.createMediaStreamSource(stream);
      const hp = ctx.createBiquadFilter();
      hp.type = "highpass";
      hp.frequency.value = 85;
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 256;
      src.connect(hp);
      hp.connect(analyser);

      const mimeCandidate = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : MediaRecorder.isTypeSupported("audio/webm")
          ? "audio/webm"
          : "";
      const recorder = mimeCandidate ? new MediaRecorder(stream, { mimeType: mimeCandidate }) : new MediaRecorder(stream);
      state.mediaRecorder = recorder;
      state.isRecording = true;

      recorder.ondataavailable = (evt) => {
        if (evt.data && evt.data.size > 0) state.chunks.push(evt.data);
      };
      recorder.onstop = async () => {
        const mime = recorder.mimeType || "audio/webm";
        const blob = new Blob(state.chunks, { type: mime });
        cleanupAudioGraph();
        if (blob.size < 400) {
          setStatus(lang === "en" ? "Too short — please speak clearly" : "आवाज़ बहुत छोटी थी — फिर से बोलें", "idle");
          return;
        }
        setStatus(lang === "en" ? "Transcribing via Sarvam / Whisper..." : "सरवम / व्हिस्पर से पहचान हो रही है...", "busy");
        try {
          const fd = new FormData();
          fd.append("file", blob, mime.includes("mp4") ? "voice.m4a" : "voice.webm");
          fd.append("language", lang);
          const trRes = await fetch("/api/v1/voice/transcribe", { method: "POST", body: fd });
          if (!trRes.ok) throw new Error(`HTTP ${trRes.status}`);
          const trData = await trRes.json();
          renderRepairs(trData.repairs, trData.provider);
          await sendChatQuery(trData.cleaned_transcript, trData.raw_transcript, trData.provider);
        } catch (_) {
          setStatus(lang === "en" ? "Could not transcribe — try typing below" : "आवाज़ समझ नहीं आई — नीचे टाइप करें", "idle");
        }
      };

      recorder.start(250);
      setStatus(lang === "en" ? "Listening... (auto-stops after pause)" : "सुन रहे हैं... (चुप होने पर स्वतः रुकेगा)", "recording");

      const dataArr = new Uint8Array(analyser.frequencyBinCount);
      const waveBars = Array.from(document.querySelectorAll("#vaani-wave-bars span"));
      let heardSpeech = false;
      let silenceStart = performance.now();
      const recordStart = silenceStart;

      const tick = () => {
        if (!state.isRecording) return;
        analyser.getByteTimeDomainData(dataArr);
        let sumSq = 0;
        for (let i = 0; i < dataArr.length; i++) {
          const v = (dataArr[i] - 128) / 128;
          sumSq += v * v;
        }
        const rms = Math.sqrt(sumSq / dataArr.length);
        waveBars.forEach((bar, idx) => {
          const scale = Math.min(28, Math.max(8, Math.round(rms * 160 + (idx === 2 ? 12 : 6))));
          bar.style.height = `${scale}px`;
        });
        const now = performance.now();
        if (rms > 0.028) {
          heardSpeech = true;
          silenceStart = now;
        } else if (heardSpeech && now - silenceStart > 1100) {
          stopAndUploadRecording();
          return;
        }
        if (now - recordStart > 20000) {
          stopAndUploadRecording();
          return;
        }
        state.rafId = requestAnimationFrame(tick);
      };
      state.rafId = requestAnimationFrame(tick);
    } catch (_) {
      tryBrowserWebSpeechFallback(lang);
    }
  }

  function syncLanguage() {
    updateMuteButtonUI();
    if (document.getElementById("vaani-voice-modal")) {
      loadPersonalBriefing();
    }
  }

  function onAuthChanged() {
    state.handsFree = false;
    if (state.isRecording) stopAndUploadRecording();
    stopAudioPlayback();
    state.sessionId = createSessionId();
    sessionStorage.setItem("ks_mitra_sid", state.sessionId);
    state.lastInteractionId = null;
    state.lastTranscript = "";
    hideGuardrailPopout();
    const log = document.getElementById("vaani-chat-log");
    if (log) log.innerHTML = "";
    updateMuteButtonUI();
    if (document.getElementById("vaani-voice-modal")) {
      loadPersonalBriefing();
    }
  }

  function openModal() {
    injectModalIfMissing();
    updateMuteButtonUI();
    const modal = document.getElementById("vaani-voice-modal");
    modal?.classList.remove("hidden");
    state.isOpen = true;
    loadPersonalBriefing();
  }

  function closeModal() {
    state.handsFree = false;
    if (state.isRecording) stopAndUploadRecording();
    stopAudioPlayback();
    const modal = document.getElementById("vaani-voice-modal");
    modal?.classList.add("hidden");
    state.isOpen = false;
  }

  function bindTriggers() {
    ["btn-open-vaani-hero", "btn-open-vaani-dock", "btn-open-vaani-fab"].forEach((id) => {
      document.getElementById(id)?.addEventListener("click", openModal);
    });
  }

  window.KhetSathiVaani = { open: openModal, close: closeModal, sendChatQuery, formatForSpeech, syncLanguage, onAuthChanged };
  window.KhetMitra = window.KhetSathiVaani;

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindTriggers);
  } else {
    bindTriggers();
  }
})();
