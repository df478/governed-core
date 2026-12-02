"use strict";
/* Light / dark switch for Governed Core pages. Load it in <head> so the saved theme applies before
   the page paints. With no saved choice the page follows the system. Shared by every app. */
(function () {
  const KEY = "govTheme";
  const root = document.documentElement;
  const saved = localStorage.getItem(KEY);
  if (saved === "light" || saved === "dark") root.dataset.theme = saved;

  const media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;
  const current = () => root.dataset.theme || (media && media.matches ? "dark" : "light");

  function paint(btn) {
    const dark = current() === "dark";
    const say = window.govTr || ((s) => s);  // the language switch, when the page has one
    const label = say(dark ? "Switch to light mode" : "Switch to dark mode");
    btn.textContent = dark ? "\u2600" : "\u263E";
    btn.setAttribute("aria-label", label);
    btn.setAttribute("title", label);
  }

  function addSwitch() {
    const host = document.querySelector(".badges") || document.querySelector(".side");
    if (!host || document.getElementById("theme-switch")) return;
    const b = document.createElement("button");
    b.type = "button"; b.id = "theme-switch"; b.className = "badge";
    b.setAttribute("data-no-i18n", "");
    paint(b);
    b.addEventListener("click", () => {
      const next = current() === "dark" ? "light" : "dark";
      const apply = () => { root.dataset.theme = next; localStorage.setItem(KEY, next); paint(b); };
      const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      if (!document.startViewTransition || still) { apply(); return; }
      // The new theme grows as a circle from the button until it covers the whole page.
      const r = b.getBoundingClientRect();
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      const end = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      document.startViewTransition(apply).ready.then(() => {
        root.animate({ clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${end}px at ${x}px ${y}px)`] },
          { duration: 550, easing: "cubic-bezier(.2, 0, 0, 1)", pseudoElement: "::view-transition-new(root)" });
      });
    });
    if (media && media.addEventListener) media.addEventListener("change", () => paint(b));
    host.append(b);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", addSwitch); else addSwitch();
})();
