/* KhetSathi's application-owned UI localization. Never translate free-form
 * user content or scrape rendered farm records for translation. */
(() => {
  "use strict";
  const LANGS = ["en", "hi", "mr", "pa", "bn", "gu", "kn", "ta", "te", "ml"];
  const attrs = ["aria-label", "placeholder", "title", "alt"];
  const packCache = new Map();
  const translationCache = new Map();
  const unavailable = new Map();
  const requests = new Map();
  const FALLBACK_NOTICE = "Some text may remain in another language when translation is unavailable.";
  const staticNodes = [];
  const seen = new WeakSet();
  let activeLang = "en";
  let generation = 0;
  let staticPending = false;
  let dynamicPending = false;
  const normalize = (lang) => LANGS.includes(String(lang || "").toLowerCase()) ? String(lang).toLowerCase() : "en";
  const trim = (text) => String(text || "").replace(/\s+/g, " ").trim();
  const sampleOrTechnical = (s) =>
    /^(?:[+-]?₹[0-9,.]+|[+-]?\d+(?:[.\-]\d+)?%|\d+[.\-]\d+\s+प्रति वर्ग|0 \/ वर्ग|Daily ET₀: \d)/u.test(s) ||
    /^(?:EN|HI|EN\/HI|English \/ हिन्दी|FPO|Safe to apply · Rain 10%|10% बारिश · खाद डालना सुरक्षित|Saved: 0 bags)$/i.test(s) ||
    /^(?:KhetSathi(?: 360)?|KhetMitra|Amrit Mati|अमृत माटी|Jaivik Bharat|PGS-India|ICAR · NCOF|Ghazipur|Zamania|Rameshwar Prasad|Ghazipur, UP.*|गाजीपुर, उत्तर प्रदेश.*)$/i.test(s) ||
    /^(?:[-+₹=0-9.,% ]+)(?:kg|ha|g|q|t|mm|L|ppm|°[CNE]|bags?|bigha|acres?|Liters?|tonnes?|Mandis|बोरी|बीघा|किलो|लीटर|ग्राम|वर्ष|हे\.|क्विंटल).*$/iu.test(s) ||
    /^(?:\d+\.)?\s*(?:DAP|Urea|MOP|N-Credit|Remaining N).*?(?:=|\(\d+.*\))/.test(s) ||
    /^(?:MSP|Modal) ₹\/q$|^(?:N|P|K) \(kg\/ha\)$|^SHC \(N-P-K\)$|^NDVI —$|^Live NWP$/.test(s) ||
    /^(?:Step \d+ \/ \d+|0 farmers|0 queued|Code \(e\.g\.|4-digit PIN|Invite Code \(new reg\)|[0-9.]+°N, [0-9.]+°E)/.test(s);
  const meaningful = (s) => !sampleOrTechnical(s) && s.length > 1 && /\p{L}/u.test(s) && !/^(?:en|hi|mr|pa|bn|gu|kn|ta|te|ml|GPS|DAP|MOP|NPK|ICAR|FAO|NDVI|FPO|CSV|JSON|SHC|pH|MP3|WhatsApp|KhetSathi 360|KhetMitra)$/i.test(s);
  const sourceMap = (source) => Object.fromEntries(Object.entries(source || {}).filter(([, value]) => typeof value === "string" && meaningful(trim(value))));
  function collectStatic(root, excludeIds = []) {
    if (!root) return;
    const excluded = new Set(excludeIds);
    function skip(el, attribute = false) {
      return !el || el.closest("script,style,noscript,svg,template,[contenteditable],[data-no-i18n]") || (!attribute && el.closest("textarea")) ||
        excluded.has(el.id) || (el.matches("option") && el.closest("select#lang-select,select#auth-lang-select,select#auth-pref-lang"));
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (seen.has(node) || skip(node.parentElement)) continue;
      const raw = node.nodeValue;
      const source = trim(raw);
      if (source.length < 2 || !/\p{L}/u.test(source)) continue;
      seen.add(node);
      staticNodes.push({node, raw, source});
    }
    for (const el of [root, ...root.querySelectorAll("*")]) {
      if (!el.getAttribute || seen.has(el) || skip(el, true)) continue;
      seen.add(el);
      for (const attr of attrs) {
        const raw = el.getAttribute(attr);
        if (trim(raw).length > 1 && /\p{L}/u.test(trim(raw))) staticNodes.push({el, attr, raw, source: trim(raw)});
      }
    }
  }
  async function getPack(lang) {
    lang = normalize(lang);
    if (!packCache.has(lang)) {
      const promise = fetch(`/static/locales/${lang}.json`, {cache: "no-cache"})
        .then((res) => {
          if (!res.ok) throw new Error("Locale pack unavailable");
          return res.json();
        }).catch(() => {
          packCache.delete(lang);
          return {};
        });
      packCache.set(lang, promise);
    }
    return packCache.get(lang);
  }
  function cacheFor(lang) {
    if (!translationCache.has(lang)) translationCache.set(lang, new Map());
    return translationCache.get(lang);
  }
  // A separate language revision prevents late replies from repainting newer selections.
  function getRevision() { return generation; }
  function setLocale(lang) {
    activeLang = normalize(lang);
    staticPending = false;
    dynamicPending = false;
    document.documentElement.dataset.translationStatus = "loading";
    const notice = document.getElementById("locale-fallback-status");
    if (notice) notice.hidden = true;
    return ++generation;
  }
  function isCurrent(lang, revision) {
    return normalize(lang) === activeLang && revision === generation;
  }
  async function seed(lang) {
    const [en, hi, local] = await Promise.all([getPack("en"), getPack("hi"), getPack(lang)]);
    const cache = cacheFor(lang);
    for (const [key, value] of Object.entries(en)) {
      const localVal = local[key];
      if (typeof localVal === "string" && meaningful(trim(value)) && (localVal !== value || lang === "en")) {
        cache.set(trim(value), localVal);
      }
    }
    for (const [key, localVal] of Object.entries(local)) {
      if (key.startsWith("ui:") && typeof localVal === "string") cache.set(key.slice(3), localVal);
    }
    const hindiAliases = new Map();
    for (const [key, source] of Object.entries(hi)) {
      const value = lang === "en" ? en[key] : local[key];
      if (typeof source !== "string" || typeof value !== "string" || !/[\u0900-\u097f]/.test(source)) continue;
      const previous = hindiAliases.get(trim(source));
      if (!hindiAliases.has(trim(source))) hindiAliases.set(trim(source), value);
      else if (previous !== value) hindiAliases.set(trim(source), null);
    }
    for (const [source, value] of hindiAliases) {
      if (value && !cache.has(source)) cache.set(source, value);
    }
    return {en, local};
  }
  function translate(source, fallback = source, lang = activeLang) {
    const normalized = trim(source);
    return cacheFor(normalize(lang)).get(normalized) || fallback;
  }
  // Format local templates only. Runtime values never enter provider requests.
  function format(source, values, lang = activeLang, fallback = source) {
    const tokenPattern = /\{([a-zA-Z0-9_]+)\}/g;
    const keys = (text) => [...new Set([...text.matchAll(tokenPattern)].map(match => match[1]))].sort().join("|");
    let template = translate(source, fallback, lang);
    if (keys(template) !== keys(source)) template = source;
    return template.replace(tokenPattern, (placeholder, key) =>
      Object.prototype.hasOwnProperty.call(values, key) ? String(values[key]) : placeholder);
  }
  function record(source, value, lang = activeLang) {
    if (typeof source === "string" && typeof value === "string" && trim(value) && value !== source) {
      cacheFor(normalize(lang)).set(trim(source), value);
    }
  }
  async function requestMissing(sources, lang, revision, context = "application_ui") {
    if (lang === "en") return;
    const previous = requests.get(lang) || Promise.resolve();
    const job = previous.catch(() => {}).then(() => requestBatches(sources, lang, revision, context));
    requests.set(lang, job);
    await job;
    if (requests.get(lang) === job) requests.delete(lang);
  }
  async function requestBatches(sources, lang, revision, context) {
    if (!isCurrent(lang, revision) || (unavailable.get(lang) || 0) > Date.now()) return;
    const cache = cacheFor(lang);
    const pending = [...new Set(sources.map(trim))].filter((value) => meaningful(value) && !cache.has(value));
    // Only callers' fixed application-owned literals/initial markup enter these
    // requests; never serialize the DOM, account fields or generated records.
    for (let start = 0; start < pending.length; start += 100) {
      if (!isCurrent(lang, revision)) return;
      const batch = pending.slice(start, start + 100);
      try {
        const res = await fetch("/api/v1/translate", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({target_lang: lang, context, texts: Object.fromEntries(batch.map((source, i) => [String(i), source]))}),
        });
        if (!res.ok) { unavailable.set(lang, Date.now() + 30000); break; }
        const data = await res.json();
        for (const [i, source] of batch.entries()) {
          const value = data.translations?.[String(i)];
          if (typeof value === "string" && trim(value) && value !== source) record(source, value, lang);
        }
        if (data.provider === "offline_fallback") { unavailable.set(lang, Date.now() + 30000); break; }
      } catch (_) { unavailable.set(lang, Date.now() + 30000); break; }
    }
  }
  function paintStatic(lang, revision) {
    if (!isCurrent(lang, revision)) return;
    for (const item of staticNodes) {
      const {node, el, attr, raw, source} = item;
      if (node && !node.isConnected || el && !el.isConnected) continue;
      const current = node ? node.nodeValue : el.getAttribute(attr);
      // Don't overwrite fields that the application has repurposed for live data.
      if (current !== raw && current !== item.last) continue;
      const localized = translate(source, source, lang);
      const value = raw.replace(raw.trim(), localized);
      if (node) node.nodeValue = value;
      else el.setAttribute(attr, value);
      item.last = value;
    }
  }
  function staticSources() {
    return staticNodes.filter(({node, el}) => node?.isConnected || el?.isConnected).map(item => item.source);
  }
  function showFallback(lang, revision, pending, dynamic = false) {
    if (!isCurrent(lang, revision)) return;
    if (dynamic) dynamicPending = pending;
    else staticPending = pending;
    pending = staticPending || dynamicPending;
    document.documentElement.dataset.translationStatus = pending ? "partial" : "ready";
    let notice = document.getElementById("locale-fallback-status");
    if (!notice && pending) {
      notice = document.createElement("p");
      notice.id = "locale-fallback-status";
      notice.setAttribute("role", "status");
      notice.className = "px-3 py-2 text-xs text-amber-900 bg-amber-50 border-b border-amber-200";
      const header = document.querySelector("header");
      if (header) header.insertAdjacentElement("afterend", notice);
      else document.body.prepend(notice);
    }
    if (notice) {
      notice.hidden = !pending;
      if (pending) notice.textContent = translate(FALLBACK_NOTICE, FALLBACK_NOTICE, lang);
    }
  }
  function markDynamicFallback(lang, revision, pending = true) {
    showFallback(lang, revision, pending, true);
  }
  async function localizeStatic(lang, revision, context) {
    await seed(lang);
    paintStatic(lang, revision);
    const sources = staticSources();
    await requestMissing(sources, lang, revision, context);
    paintStatic(lang, revision);
    const pending = sources.some(source => lang === "en"
      ? meaningful(source) && /[\u0900-\u097f]/.test(source) && !cacheFor(lang).has(source)
      : meaningful(source) && !cacheFor(lang).has(source));
    showFallback(lang, revision, pending);
  }
  function setText(target, source, fallback = source, lang = activeLang, prop = "textContent") {
    if (!target || !["textContent", "placeholder"].includes(prop)) return;
    const revision = generation;
    let rendered = translate(source, fallback, lang);
    target[prop] = rendered;
    // Revisit after the local pack is loaded; unresolved fixed literals may use
    // the optional provider. Never send the target's current text or value.
    seed(lang).then(async () => {
      if (!isCurrent(lang, revision) || target[prop] !== rendered) return;
      rendered = translate(source, fallback, lang);
      target[prop] = rendered;
      if (!cacheFor(lang).has(trim(source))) {
        await requestMissing([source], lang, revision, "application_dynamic_label");
      }
      if (isCurrent(lang, revision) && target[prop] === rendered) target[prop] = translate(source, fallback, lang);
    }).catch(() => {});
  }
  async function translateElements(entries, lang, revision) {
    await seed(lang);
    function paint() {
      if (!isCurrent(lang, revision)) return;
      for (const [id, source] of Object.entries(entries)) {
        const el = document.getElementById(id);
        if (!el || typeof source !== "string") continue;
        const value = translate(source, source, lang);
        if (el.textContent === source || el.textContent === previous.get(id)) {
          el.textContent = value;
          previous.set(id, value);
        }
      }
    }
    const previous = new Map();
    paint();
    const sources = Object.values(entries).filter(value => typeof value === "string" && !/[\u0900-\u0d7f]/.test(value));
    await requestMissing(sources, lang, revision);
    paint();
  }
  async function dictionary(canonical, fallback, lang, revision) {
    const {local} = await seed(lang);
    const values = {};
    for (const [key, value] of Object.entries(canonical)) {
      if (typeof value !== "string") continue;
      const translated = local[key] && local[key] !== value ? local[key] : fallback?.[key];
      if (typeof translated === "string" && (lang === "hi" || (local[key] && local[key] !== value))) record(value, translated, lang);
      values[key] = translate(value, lang === "hi" ? fallback?.[key] || value : value, lang);
    }
    const sources = Object.values(sourceMap(canonical));
    await requestMissing(sources, lang, revision, "application_dictionary");
    for (const [key, value] of Object.entries(canonical)) {
      if (typeof value === "string") values[key] = translate(value, values[key], lang);
    }
    return values;
  }
  // Guides are fixed application copy. Resolve every leaf from the offline
  // catalog, including chips and action labels; do not call translation APIs.
  async function loadGuide(spec, lang) {
    const [local, en] = await Promise.all([getPack(lang), getPack("en")]);
    let missing = false;
    function resolve(value, key) {
      if (typeof value === "string") {
        if (key === "icon") return value;
        if (!local[value]) missing = true;
        return local[value] || en[value] || value;
      }
      if (Array.isArray(value)) return value.map(item => resolve(item, key));
      return Object.fromEntries(Object.entries(value).map(([name, item]) => [name, resolve(item, name)]));
    }
    const result = resolve(spec);
    if (missing && normalize(lang) !== "en" && normalize(lang) === activeLang) markDynamicFallback(lang, getRevision());
    return result;
  }
  window.KhetI18n = {normalize, setLocale, getRevision, isCurrent, collectStatic, localizeStatic, dictionary, translateElements, setText, translate, format, loadGuide, record, getPack, seed, markDynamicFallback, requestMissing};
  // The script is inserted after static markup and before application scripts.
  // Do not capture developer-generated or account data after this point.
  collectStatic(document.body);
})();
