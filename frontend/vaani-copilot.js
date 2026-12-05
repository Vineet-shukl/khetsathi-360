/**
 * frontend/vaani-copilot.js — KhetSathi Vaani Vernacular Voice Agent UI & Edge Audio VAD
 *
 * Implements Wispr-Flow 4-Stage Voice Pipeline:
 * 1. Edge Capture (Web Audio 85Hz high-pass noise filter + RMS VAD auto-stop + waveform meters)
 * 2. Cloud ASR Cascade (/api/v1/voice/transcribe -> Sarvam / Groq Whisper / Gemini + Browser fallback)
 * 3. Transparent Cleaned Transcript + Phonetic Entity Repair Pills (editable by farmer)
 * 4. Tool-Grounded Agronomic Reply (/api/v1/voice/chat) + Neural Edge-TTS playback + UI Action Sync
 */
(function () {
  "use strict";

  const QUICK_PROMPTS = {
    hi: [
      { label: "2 बीघा गेहूं की खाद", query: "मेरे 2 बीघा गेहूं में कितनी यूरिया और डीएपी डालनी है?" },
      { label: "आज का मंडी भाव", query: "आज वाराणसी मंडी में गेहूं का भाव और एमएसपी क्या है?" },
      { label: "पीली पत्ती / रतुआ रोग", query: "गेहूं की पत्ती पीली पड़ रही है और हल्दी जैसा चूर्ण लगा है" },
      { label: "आज स्प्रे व बारिश?", query: "क्या आज मेरे खेत में दवा छिड़कना सुरक्षित रहेगा?" },
    ],
    en: [
      { label: "2 Bigha Wheat Urea", query: "How much urea and dap needed for 2 bigha wheat?" },
      { label: "Today Mandi Rate", query: "What is today wheat mandi price and MSP?" },
      { label: "Yellow Leaf Check", query: "Lower leaves of my wheat crop are turning pale yellow" },
      { label: "Spray Window Today", query: "Is it safe to spray pesticides in my farm today?" },
    ],
  };

  const state = {
    isOpen: false,
    isRecording: false,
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
    if (sel) return sel;
    if (window.KhetSathiVaaniHost?.getLanguage) return window.KhetSathiVaaniHost.getLanguage();
    return document.documentElement.lang === "hi" ? "hi" : "hi";
  }

  function getContextSnapshot() {
    if (window.KhetSathiVaaniHost?.getContext) {
      return window.KhetSathiVaaniHost.getContext();
    }
    const crop = document.getElementById("crop-select")?.value || "wheat";
    const areaRaw = parseFloat(document.getElementById("area-input")?.value || "1.0");
    const latRaw = parseFloat(document.getElementById("coord-lat")?.value || "25.5928");
    const lonRaw = parseFloat(document.getElementById("coord-lon")?.value || "83.5770");
    const zone = document.getElementById("zone-select")?.value || "zone4";
    return {
      crop,
      area_ha: Number.isFinite(areaRaw) && areaRaw > 0 ? areaRaw : 1.0,
      zone,
      lat: Number.isFinite(latRaw) ? latRaw : 25.5928,
      lon: Number.isFinite(lonRaw) ? lonRaw : 83.577,
    };
  }

  function getToken() {
    if (window.KhetSathiVaaniHost?.getToken) return window.KhetSathiVaaniHost.getToken();
    return localStorage.getItem("khetsathi_farmer_token") || "";
  }

  function injectModalIfMissing() {
    if (document.getElementById("vaani-voice-modal")) return;
    const modal = document.createElement("div");
    modal.id = "vaani-voice-modal";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "vaani-modal-title");
    modal.className =
      "hidden fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-[#07190f]/65 backdrop-blur-md no-print";

    modal.innerHTML = `
      <div class="glass-panel rounded-t-3xl sm:rounded-3xl max-w-xl w-full max-h-[92vh] flex flex-col overflow-hidden shadow-2xl border border-emerald-200/80">
        <!-- Header -->
        <div class="px-4 sm:px-5 py-3.5 bg-gradient-to-r from-[#0b2818] via-[#124429] to-[#175b37] text-white flex items-center justify-between gap-2 shrink-0">
          <div class="flex items-center gap-2.5 min-w-0">
            <div class="w-10 h-10 rounded-2xl bg-amber-400/20 border border-amber-300/40 flex items-center justify-center shrink-0">
              <svg class="w-5 h-5 text-amber-300" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-mic"></use></svg>
            </div>
            <div class="min-w-0">
              <div class="flex items-center gap-2">
                <h3 id="vaani-modal-title" class="text-sm sm:text-base font-bold truncate">KhetSathi Vaani · खेतसाथी वाणी</h3>
                <span class="text-[10px] font-mono-ledger px-2 py-0.5 rounded-full bg-emerald-400/20 text-emerald-200 border border-emerald-300/30 whitespace-nowrap shrink-0">ASR + ICAR</span>
              </div>
              <p id="vaani-modal-sub" class="text-[11px] text-emerald-100/85 truncate">हिंदी, Hinglish या क्षेत्रीय भाषा में बोलकर पूछें</p>
            </div>
          </div>
          <button id="vaani-close-btn" type="button" class="min-h-[44px] min-w-[44px] rounded-xl bg-white/12 hover:bg-white/22 text-white flex items-center justify-center transition-colors" aria-label="Close voice assistant">
            <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-x"></use></svg>
          </button>
        </div>

        <!-- Scrollable Chat + Status Body -->
        <div id="vaani-scroll-body" class="p-4 sm:p-5 space-y-3.5 overflow-y-auto flex-1 bg-gradient-to-b from-white/95 to-[#f4faf6]">
          <!-- Quick Prompts -->
          <div>
            <p id="vaani-quick-label" class="text-[11px] font-semibold text-[#3e5749] mb-2">तुरंत पूछें (एक टैप उदाहरण):</p>
            <div id="vaani-quick-chips" class="flex flex-wrap gap-1.5"></div>
          </div>

          <!-- Voice Status & Waveform -->
          <div id="vaani-stage-card" class="p-3.5 rounded-2xl bg-emerald-50/80 border border-emerald-900/12 space-y-2.5">
            <div class="flex items-center justify-between gap-2">
              <div class="flex items-center gap-2">
                <span id="vaani-live-dot" class="w-2.5 h-2.5 rounded-full bg-emerald-600"></span>
                <span id="vaani-status-text" class="text-xs font-bold text-[#0f2418]">माइक दबाकर बोलें या नीचे लिखें</span>
              </div>
              <span id="vaani-provider-badge" class="hidden text-[10px] font-mono-ledger px-2 py-0.5 rounded-full bg-white text-[#146c3c] border border-emerald-200"></span>
            </div>

            <!-- 5-bar waveform meter -->
            <div id="vaani-wave-bars" class="hidden h-7 flex items-center justify-center gap-1.5" aria-hidden="true">
              <span class="w-1.5 h-3 rounded-full bg-[#146c3c] transition-all duration-75"></span>
              <span class="w-1.5 h-5 rounded-full bg-[#146c3c] transition-all duration-75"></span>
              <span class="w-1.5 h-7 rounded-full bg-amber-500 transition-all duration-75"></span>
              <span class="w-1.5 h-5 rounded-full bg-[#146c3c] transition-all duration-75"></span>
              <span class="w-1.5 h-3 rounded-full bg-[#146c3c] transition-all duration-75"></span>
            </div>

            <!-- Cleaned Transcript + Wispr Repair Pills -->
            <div id="vaani-repairs-row" class="hidden flex flex-wrap gap-1.5 pt-1"></div>
          </div>

          <!-- Conversation Result Stream -->
          <div id="vaani-chat-log" class="space-y-3" aria-live="polite"></div>
        </div>

        <!-- Bottom Controls: Push/Tap Mic + Editable Text Input -->
        <div class="p-3.5 sm:p-4 bg-white border-t border-emerald-900/10 space-y-2.5 shrink-0">
          <form id="vaani-text-form" class="flex items-center gap-2">
            <button id="vaani-mic-toggle" type="button" class="min-h-[44px] min-w-[44px] px-3.5 rounded-xl bg-[#146c3c] hover:bg-[#0e532d] text-white font-bold text-xs shadow-sm transition-all flex items-center justify-center gap-1.5 shrink-0 active:scale-95" aria-label="Start or stop voice recording">
              <svg class="w-4 h-4 shrink-0" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-mic"></use></svg>
              <span id="vaani-mic-lbl">बोलें</span>
            </button>
            <input id="vaani-transcript-input" type="text" maxlength="1200" autocomplete="off"
              placeholder="उदा: मेरे 2 बीघा गेहूं में कितनी यूरिया डालनी है..."
              class="flex-1 min-h-[44px] px-3 py-2 rounded-xl border border-emerald-900/18 bg-[#f8fcfa] text-xs sm:text-sm font-medium text-[#0f2418] focus:outline-none focus:border-[#146c3c]" />
            <button id="vaani-send-btn" type="submit" class="btn-shine min-h-[44px] min-w-[44px] px-3.5 rounded-xl bg-amber-400 hover:bg-amber-300 text-[#0b2818] font-bold text-xs transition-colors flex items-center justify-center shrink-0" aria-label="Send query">
              <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/static/icons-sprite.svg#icon-send"></use></svg>
            </button>
          </form>
        </div>
      </div>
    `;
    document.body.appendChild(modal);

    document.getElementById("vaani-close-btn").addEventListener("click", closeModal);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) closeModal();
    });
    document.getElementById("vaani-mic-toggle").addEventListener("click", toggleRecording);
    document.getElementById("vaani-text-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const input = document.getElementById("vaani-transcript-input");
      const val = (input?.value || "").trim();
      if (val) sendChatQuery(val, val, "typed");
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && state.isOpen) closeModal();
    });
  }

  function renderQuickChips() {
    const box = document.getElementById("vaani-quick-chips");
    if (!box) return;
    const lang = getLang();
    const list = lang === "en" ? QUICK_PROMPTS.en : QUICK_PROMPTS.hi;
    const isHi = lang !== "en";
    const subEl = document.getElementById("vaani-modal-sub");
    const qLbl = document.getElementById("vaani-quick-label");
    const inputEl = document.getElementById("vaani-transcript-input");
    const micLbl = document.getElementById("vaani-mic-lbl");
    if (subEl) {
      subEl.textContent = isHi
        ? "हिंदी, Hinglish या क्षेत्रीय भाषा में बोलकर पूछें"
        : "Speak in Hindi, Hinglish, or English — instant ICAR-grounded answers";
    }
    if (qLbl) qLbl.textContent = isHi ? "तुरंत पूछें (एक टैप उदाहरण):" : "Quick Voice Prompts (1-Tap):";
    if (inputEl && !inputEl.value) {
      inputEl.placeholder = isHi
        ? "उदा: मेरे 2 बीघा गेहूं में कितनी यूरिया डालनी है..."
        : "e.g. How much urea for 2 bigha wheat in Varanasi...";
    }
    if (micLbl && !state.isRecording) micLbl.textContent = isHi ? "बोलें" : "Speak";

    box.innerHTML = list
      .map(
        (item) =>
          `<button type="button" data-vaani-q="${esc(item.query)}" class="min-h-[36px] px-2.5 py-1.5 rounded-xl bg-white hover:bg-emerald-50 border border-emerald-900/15 text-[11px] font-semibold text-[#0f2418] transition-colors">${esc(item.label)}</button>`
      )
      .join("");
    box.querySelectorAll("[data-vaani-q]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const q = btn.getAttribute("data-vaani-q");
        if (q) {
          const inp = document.getElementById("vaani-transcript-input");
          if (inp) inp.value = q;
          sendChatQuery(q, q, "quick-chip");
        }
      });
    });
  }

  function setStatus(msg, mode) {
    const txt = document.getElementById("vaani-status-text");
    const dot = document.getElementById("vaani-live-dot");
    const wave = document.getElementById("vaani-wave-bars");
    const micBtn = document.getElementById("vaani-mic-toggle");
    const micLbl = document.getElementById("vaani-mic-lbl");
    const isHi = getLang() !== "en";
    if (txt) txt.textContent = msg;
    if (dot) {
      dot.className =
        mode === "recording"
          ? "w-2.5 h-2.5 rounded-full bg-rose-500 animate-ping"
          : mode === "busy"
            ? "w-2.5 h-2.5 rounded-full bg-amber-500 animate-pulse"
            : "w-2.5 h-2.5 rounded-full bg-emerald-600";
    }
    if (wave) wave.classList.toggle("hidden", mode !== "recording");
    if (micBtn) {
      micBtn.classList.toggle("bg-rose-600", mode === "recording");
      micBtn.classList.toggle("hover:bg-rose-700", mode === "recording");
      micBtn.classList.toggle("bg-[#146c3c]", mode !== "recording");
    }
    if (micLbl) {
      micLbl.textContent = mode === "recording" ? (isHi ? "रोकें" : "Stop") : isHi ? "बोलें" : "Speak";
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

  function playBase64Audio(b64, fallbackText, lang) {
    stopAudioPlayback();
    if (b64) {
      try {
        const audio = new Audio(`data:audio/mpeg;base64,${b64}`);
        state.currentAudio = audio;
        audio.play().catch(() => {});
        return;
      } catch (_) {}
    }
    if (fallbackText && "speechSynthesis" in window) {
      try {
        const u = new SpeechSynthesisUtterance(fallbackText);
        u.lang = lang === "en" ? "en-IN" : "hi-IN";
        window.speechSynthesis.speak(u);
      } catch (_) {}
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
          `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded-lg bg-white border border-emerald-200 text-[11px] font-medium text-[#0f2418]"><span class="line-through text-rose-600/80">${esc(r.raw_token)}</span> → <strong class="text-[#146c3c]">${esc(r.repaired_token)}</strong></span>`
      )
      .join("");
  }

  function applyUIActions(actions) {
    if (!Array.isArray(actions) || actions.length === 0) return;
    if (window.KhetSathiVaaniHost?.applyActions) {
      window.KhetSathiVaaniHost.applyActions(actions);
      return;
    }
    let cropChanged = false;
    let areaChanged = false;
    actions.forEach((act) => {
      if (!act || !act.action) return;
      const p = act.payload || {};
      if (act.action === "set_crop" && p.crop) {
        const card = document.querySelector(`.crop-card[data-crop="${CSS.escape(p.crop)}"]`);
        if (card) {
          card.click();
          cropChanged = true;
        }
      } else if (act.action === "set_area" && p.area_ha) {
        const unitSel = document.getElementById("plot-area-unit");
        const valEl = document.getElementById("plot-area-val");
        const haEl = document.getElementById("area-input");
        if (unitSel) unitSel.value = "ha";
        if (valEl) valEl.value = Number(p.area_ha).toFixed(2);
        if (haEl) haEl.value = Number(p.area_ha).toFixed(2);
        valEl?.dispatchEvent(new Event("input", { bubbles: true }));
        areaChanged = true;
      } else if (act.action === "set_location" && p.lat && p.lon && window.fetchLocationAndWeather) {
        window.fetchLocationAndWeather(p.lat, p.lon, p.district || "");
      } else if (act.action === "switch_tab" && p.tab) {
        if (p.tab === "fpo" && window.switchModule) {
          window.switchModule("module-2");
        } else if (p.tab === "organic") {
          const btnOrg = document.getElementById("btn-mode-organic");
          if (btnOrg) btnOrg.click();
        }
      }
    });
    if ((cropChanged || areaChanged) && window.runAdvisoryEngine) {
      window.runAdvisoryEngine();
    }
  }

  async function sendFeedback(interactionId, helpful, btnEl) {
    const corrected = helpful ? "" : window.prompt(getLang() === "en" ? "Enter corrected text (optional):" : "सही शब्द लिखें (वैकल्पिक):") || "";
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

  function appendChatExchange(userText, data) {
    const log = document.getElementById("vaani-chat-log");
    if (!log) return;
    const card = document.createElement("div");
    card.className = "space-y-2.5 animate-fade-in";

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

    card.innerHTML = `
      <div class="flex justify-end">
        <div class="max-w-[85%] px-3.5 py-2 rounded-2xl rounded-br-sm bg-[#146c3c] text-white text-xs sm:text-sm font-medium shadow-sm">${esc(userText)}</div>
      </div>
      <div class="p-3.5 rounded-2xl rounded-tl-sm bg-white border border-emerald-900/12 shadow-sm space-y-2">
        <div class="flex items-center justify-between gap-2 text-[10px] font-mono-ledger text-[#3e5749]">
          <span>Intent: ${esc(data.intent)} (${Math.round((data.intent_confidence || 0) * 100)}%)</span>
          <span>${esc(data.latency_ms)} ms</span>
        </div>
        <p class="text-xs sm:text-sm text-[#0f2418] leading-relaxed font-medium">${esc(data.reply_text)}</p>
        ${kvkHtml}
        <div class="flex flex-wrap gap-1.5">${citationsHtml}</div>
        <div class="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-emerald-900/8">
          <button type="button" data-vaani-replay class="min-h-[36px] px-2.5 py-1 rounded-lg bg-emerald-50 hover:bg-emerald-100 text-[#146c3c] text-[11px] font-bold flex items-center gap-1">
            <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" stroke-width="1.8"><use href="/static/icons-sprite.svg#icon-volume-2"></use></svg>
            <span>${replayLbl}</span>
          </button>
          <div class="flex items-center gap-1.5">
            <button type="button" data-vaani-up class="min-h-[36px] px-2.5 py-1 rounded-lg bg-white hover:bg-emerald-50 border border-emerald-900/15 text-[11px] font-semibold">${upLbl}</button>
            <button type="button" data-vaani-down class="min-h-[36px] px-2.5 py-1 rounded-lg bg-white hover:bg-amber-50 border border-emerald-900/15 text-[11px] font-semibold">${downLbl}</button>
          </div>
        </div>
      </div>
    `;

    log.prepend(card);
    card.querySelector("[data-vaani-replay]")?.addEventListener("click", () => {
      playBase64Audio(data.audio_base64, data.reply_text, data.reply_language);
    });
    card.querySelector("[data-vaani-up]")?.addEventListener("click", (e) => sendFeedback(data.interaction_id, true, e.currentTarget));
    card.querySelector("[data-vaani-down]")?.addEventListener("click", (e) => sendFeedback(data.interaction_id, false, e.currentTarget));
  }

  async function sendChatQuery(transcript, rawTranscript, providerName) {
    const lang = getLang();
    state.lastTranscript = transcript;
    setStatus(lang === "en" ? "Checking ICAR tools & soil weather..." : "खेत डेटा व मौसम से उत्तर तैयार हो रहा है...", "busy");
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
          language: lang,
          include_audio: true,
          context: getContextSnapshot(),
        }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      state.lastInteractionId = data.interaction_id;
      renderRepairs(data.repairs, providerName);
      appendChatExchange(data.cleaned_transcript || transcript, data);
      try {
        applyUIActions(data.ui_actions);
      } catch (uiErr) {
        console.warn("Vaani UI sync note:", uiErr);
      }
      playBase64Audio(data.audio_base64, data.reply_text, data.reply_language);
      setStatus(lang === "en" ? "Done — tap Speak to ask next" : "उत्तर तैयार — अगला सवाल पूछने के लिए बोलें दबाएं", "idle");
    } catch (err) {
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
        lang === "en" ? "Microphone unavailable — type or tap an example below" : "माइक उपलब्ध नहीं — नीचे लिखें या उदाहरण चुनें",
        "idle"
      );
      document.getElementById("vaani-transcript-input")?.focus();
      return;
    }
    try {
      const r = new SpeechRec();
      r.lang = lang === "en" ? "en-IN" : "hi-IN";
      r.interimResults = false;
      r.maxAlternatives = 1;
      state.recognition = r;
      setStatus(lang === "en" ? "Listening (Browser Speech)..." : "सुन रहे हैं (ब्राउज़र स्पीच)...", "recording");
      r.onresult = (evt) => {
        const txt = evt.results?.[0]?.[0]?.transcript || "";
        if (txt) {
          const inp = document.getElementById("vaani-transcript-input");
          if (inp) inp.value = txt;
          sendChatQuery(txt, txt, "browser-webspeech");
        }
      };
      r.onerror = () => {
        setStatus(lang === "en" ? "Mic blocked — type your question below" : "माइक अनुमति नहीं मिली — नीचे टाइप करें", "idle");
      };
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

      // Stage-1 Edge Conditioning: 85Hz high-pass (reduces tractor/wind rumble) + RMS VAD monitor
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
          const inp = document.getElementById("vaani-transcript-input");
          if (inp) inp.value = trData.cleaned_transcript || trData.raw_transcript;
          renderRepairs(trData.repairs, trData.provider);
          await sendChatQuery(trData.cleaned_transcript, trData.raw_transcript, trData.provider);
        } catch (err) {
          setStatus(lang === "en" ? "Could not transcribe — try typing below" : "आवाज़ समझ नहीं आई — नीचे टाइप करें", "idle");
        }
      };

      recorder.start(250);
      setStatus(lang === "en" ? "Listening... (stops automatically after pause)" : "सुन रहे हैं... (चुप होने पर स्वतः रुकेगा)", "recording");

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

  function openModal() {
    injectModalIfMissing();
    renderQuickChips();
    const modal = document.getElementById("vaani-voice-modal");
    modal?.classList.remove("hidden");
    state.isOpen = true;
  }

  function closeModal() {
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

  window.KhetSathiVaani = { open: openModal, close: closeModal, sendChatQuery };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindTriggers);
  } else {
    bindTriggers();
  }
})();
