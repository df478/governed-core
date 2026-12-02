"use strict";
/* Language switch for Governed Core pages (English / Spanish).
   Translates the page's own words (labels, buttons, statuses) from window.I18N_ES, also for parts
   drawn later (a MutationObserver). Answers, quotes and what people typed are never touched: they
   sit inside SKIP. Load i18n-es.js first, then this file, then the page script. */
(function () {
  const KEY = "govLang";
  const lang = localStorage.getItem(KEY) || ((navigator.language || "").toLowerCase().startsWith("es") ? "es" : "en");
  window.govLang = lang;
  window.setGovLang = (l) => { localStorage.setItem(KEY, l); location.reload(); };

  function addSwitch() {
    const host = document.querySelector(".badges") || document.querySelector(".side");
    if (!host || document.getElementById("lang-switch")) return;
    const b = document.createElement("button");
    b.type = "button"; b.id = "lang-switch"; b.className = "badge";
    b.textContent = lang === "es" ? "EN" : "ES";
    b.setAttribute("aria-label", lang === "es" ? "Switch to English" : "Cambiar a español");
    b.setAttribute("data-no-i18n", "");
    b.addEventListener("click", () => window.setGovLang(lang === "es" ? "en" : "es"));
    host.append(b);
  }

  const dict = window.I18N_ES || { exact: {}, patterns: [] };
  const SKIP = ".answer, blockquote, .steps, .msg.user, pre, textarea, input, .trace-detail, .draft dd, .src-chip, [data-no-i18n]";
  const ATTRS = ["placeholder", "title", "aria-label"];

  function tr(s) {
    const t = (s || "").trim();
    if (!t) return s;
    let out = dict.exact[t];
    if (out === undefined && t.startsWith("\u2192 ")) {
      const rest = dict.exact[t.slice(2)];
      if (rest !== undefined) out = "\u2192 " + rest;
    }
    if (out === undefined) {
      for (const [re, rep] of dict.patterns) {
        if (re.test(t)) { out = t.replace(re, typeof rep === "function" ? rep : rep); break; }
      }
    }
    return out === undefined ? s : s.replace(t, out);
  }
  window.govTr = (s) => (lang === "es" ? tr(s) : s);

  function walk(node) {
    if (node.nodeType === 3) {
      const p = node.parentElement;
      if (!p || p.closest(SKIP)) return;
      const n = tr(node.nodeValue);
      if (n !== node.nodeValue) node.nodeValue = n;
      return;
    }
    if (node.nodeType !== 1 || node.closest(SKIP.replace(", textarea, input", ""))) return;
    for (const a of ATTRS) {
      if (node.hasAttribute(a)) {
        const v = node.getAttribute(a), n = tr(v);
        if (n !== v) node.setAttribute(a, n);
      }
    }
    for (const c of node.childNodes) walk(c);
  }

  function start() {
    addSwitch();
    if (lang !== "es") return;
    document.documentElement.lang = "es";
    if (dict.title) document.title = dict.title;
    walk(document.body);
    new MutationObserver((ms) => {
      for (const m of ms) {
        if (m.type === "characterData" || m.type === "attributes") walk(m.target);
        else m.addedNodes.forEach(walk);
      }
    }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
