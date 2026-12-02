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

  /* The timeline: a track that fills left to right up to the last stage that ran, with one dot per
     stage popping in as the fill reaches it. Plain elements and CSS variables, no markup strings. */
  function timeline(t) {
    const n = t.stages.length;
    // The fill stops where the request stopped; otherwise it runs to the end (the audit always runs).
    const stopAt = t.stages.findIndex((s) => s.status === "stop");
    let reach = stopAt >= 0 ? stopAt : 0;
    if (stopAt < 0) t.stages.forEach((s, i) => { if (s.status !== "skip") reach = i; });
    const has = (st) => t.stages.some((s) => s.status === st);
    const end = has("stop") ? "stop" : has("wait") ? "wait" : has("warn") ? "warn" : "ok";
    const last = t.stages[stopAt >= 0 ? stopAt : t.stages.findIndex((s) => s.status === end)] || t.stages[reach] || {};
    const line = el("div", `trace-line end-${end}`);
    line.style.setProperty("--n", String(n));
    line.style.setProperty("--pct", `${n > 1 ? (reach / (n - 1)) * 100 : 100}%`);
    line.setAttribute("role", "img");
    line.setAttribute("aria-label", `${reach + 1} of ${n} stages ran; ended: ${last.label || "?"} (${SAY[last.status] || last.status || "?"})`);
    const track = el("div", "trace-track");
    track.append(el("i", "trace-fill"));
    line.append(track);
    t.stages.forEach((s, i) => {
      const stop = el("div", `trace-tick ${s.status}`);
      stop.style.setProperty("--d", `${n > 1 ? Math.round((Math.min(i, reach) / Math.max(reach, 1)) * 900) : 0}ms`);
      const dot = el("span", "trace-pin", ICON[s.status] || "\u2022");
      dot.title = `${i + 1}. ${s.label}: ${SAY[s.status] || s.status}`;
      stop.append(dot, el("span", "trace-tick-label", s.label));
      line.append(stop);
    });
    const ends = el("div", "trace-ends");
    ends.append(el("span", null, "0 ms"), el("span", null, `${t.duration_ms ?? "?"} ms`));
    return [line, ends];
  }

  function drawOne(t) {
    const box = el("div", "trace-run play");
    const head = el("div", "trace-head");
    head.append(el("strong", null, t.resumes ? "After the review" : "The request"),
      el("span", "muted small", ` \u00B7 ${t.decision} \u00B7 risk ${t.risk || "?"} \u00B7 ${t.duration_ms ?? "?"} ms`));
    box.append(head, ...timeline(t));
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
      if (d.open && loaded) {  // opened again: play the timeline once more
        area.querySelectorAll(".trace-run").forEach((r) => { r.classList.remove("play"); void r.offsetWidth; r.classList.add("play"); });
        return;
      }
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
