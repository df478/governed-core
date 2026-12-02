"use strict";
/* "Show the path" panel: draws the stages one request went through, from GET /api/requests/{id}/trace.
   Shared by every Governed Core page (each app folder keeps its own copy). Text goes in as text only. */

(function () {
  const ICON = { ok: "\u2713", warn: "!", stop: "\u2715", wait: "\u23F3", skip: "\u2013" };
  const SAY = { ok: "passed", warn: "passed with a change", stop: "stopped here", wait: "waiting for a person", skip: "not used" };

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }

  function drawOne(t) {
    const box = el("div", "trace-run");
    const head = el("div", "trace-head");
    head.append(el("strong", null, t.resumes ? "After the review" : "The request"),
      el("span", "muted small", ` \u00B7 ${t.decision} \u00B7 risk ${t.risk || "?"} \u00B7 ${t.duration_ms ?? "?"} ms`));
    box.append(head);
    const list = el("ol", "trace");
    t.stages.forEach((s, i) => {
      const li = el("li", `trace-stage ${s.status}`);
      li.style.setProperty("--i", i);
      const dot = el("span", "trace-dot", ICON[s.status] || "\u2022");
      dot.setAttribute("aria-hidden", "true");
      const body = el("div", "trace-body");
      body.append(el("strong", null, s.label), el("span", "trace-state", ` ${SAY[s.status] || s.status}`), el("div", "trace-detail", s.detail));
      li.append(dot, body);
      list.append(li);
    });
    box.append(list);
    return box;
  }

  /** A <details> that loads the path the first time it opens. `api(path)` must send the demo-user header. */
  window.governedTrace = function (api, requestId) {
    const d = el("details", "trace-box");
    d.append(el("summary", null, "Show the path through the controls"));
    const area = el("div", "trace-area", "Loading\u2026");
    d.append(area);
    let loaded = false;
    d.addEventListener("toggle", async () => {
      if (!d.open || loaded) return;
      loaded = true;
      try {
        const res = await api(`/api/requests/${requestId}/trace`);
        area.replaceChildren(...res.chain.map(drawOne));
        if (!res.chain.length) area.textContent = "No record yet.";
      } catch (e) { area.textContent = e.message; loaded = false; }
    });
    return d;
  };
})();
