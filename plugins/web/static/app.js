"use strict";
/* Generic page for a Governed Core pack. Plain JS; server text goes in as text only. */
const $ = (s) => document.querySelector(s);
const st = { user: localStorage.getItem("govUser") || "", users: [], me: null };

function h(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v; else if (k === "text") e.textContent = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v); else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c.nodeType ? c : document.createTextNode(String(c)));
  return e;
}
async function api(path, opts = {}) {
  const r = await fetch(path, { ...opts, headers: { "X-Demo-User": st.user, "Content-Type": "application/json" }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  let d = null; try { d = await r.json(); } catch { /* none */ }
  if (!r.ok) throw new Error((d && d.detail) || `Request failed (${r.status})`);
  return d;
}
function toast(m) { const t = $("#toast"); t.textContent = m; t.hidden = false; setTimeout(() => (t.hidden = true), 4000); }
const CLS = { answered: "ok", abstained: "idle", waiting_review: "info", rejected: "bad", blocked: "bad", unavailable: "warn", budget_limited: "warn" };

function card(r) {
  const d = r.data || {};
  return h("article", { class: "card" },
    h("div", { class: "row" }, h("span", { class: `chip ${CLS[r.status] || "idle"}`, text: r.status.replace(/_/g, " ") }),
      d.risk ? h("span", { class: "chip", text: `${d.risk} risk` }) : null),
    h("div", { class: "answer", text: (r.text || "").split("\n\nSources:\n")[0] }),
    (d.sources || []).length ? h("details", {}, h("summary", { text: `Sources (${d.sources.length})` }),
      h("ol", { class: "sources" }, d.sources.map((s) => h("li", {}, h("strong", { text: `${s.title} v${s.version} (${s.doc_id})` }), h("blockquote", { text: s.evidence }))))) : null,
    window.governedTrace(api, r.request_id));
}

async function ask(ev) {
  ev.preventDefault();
  $("#note").textContent = "Working\u2026";
  try {
    const r = await api("/api/ask", { method: "POST", body: { text: $("#q").value } });
    $("#result").replaceChildren(card(r));
    if (r.status === "waiting_review") {
      const p = setInterval(async () => {
        const n = await api(`/api/requests/${r.request_id}`).catch(() => null);
        if (n && n.status !== "waiting_review") { clearInterval(p); n.request_id = r.request_id; $("#result").replaceChildren(card(n)); }
      }, 3000);
    }
  } catch (e) { toast(e.message); }
  $("#note").textContent = "";
}

async function loadApprovals() {
  const list = await api("/api/approvals").catch((e) => (toast(e.message), []));
  $("#approvals").replaceChildren(...(list.length ? list.map((t) => {
    const v = t.view || {};
    const go = (body) => api(`/api/approvals/${t.ticket_id}/decision`, { method: "POST", body }).then(() => { toast("Saved."); loadApprovals(); }).catch((e) => toast(e.message));
    const why = h("input", { type: "text", placeholder: "Reason for rejecting" });
    return h("article", { class: "card" }, h("p", { class: "muted", text: `From ${t.requester} \u00B7 ${t.reason}` }),
      h("blockquote", { text: v.question || "" }), h("div", { class: "answer", text: v.draft || "" }),
      v.tool ? h("pre", { text: `${v.tool}(${JSON.stringify(v.args || {})})` }) : null,
      h("div", { class: "row" }, h("button", { class: "primary", disabled: t.own, onclick: () => go({ action: "approve" }) }, "Approve"),
        why, h("button", { class: "danger", disabled: t.own, onclick: () => why.value.trim() ? go({ action: "reject", reason: why.value }) : toast("Say why.") }, "Reject")));
  }) : [h("p", { class: "muted", text: "Nothing is waiting for you." })]));
}

async function loadAudit() {
  const rows = await api("/api/audit?limit=50").catch((e) => (toast(e.message), []));
  $("#audit").replaceChildren(h("thead", {}, h("tr", {}, ["Time", "User", "Decision", "Risk", "Model"].map((c) => h("th", { text: c })))),
    h("tbody", {}, rows.map((r) => h("tr", {}, [new Date((r.timestamp || r.at) * 1000).toLocaleTimeString(), r.user || r.actor || "", r.decision || r.event, r.risk || "", r.model || ""].map((c) => h("td", { text: String(c) }))))));
}

function showTab(name) {
  for (const t of document.querySelectorAll('[role="tab"]')) {
    const on = t.id === `tab-${name}`; t.setAttribute("aria-selected", on); $(`#${t.getAttribute("aria-controls")}`).hidden = !on;
  }
  if (name === "approvals") loadApprovals(); if (name === "audit") loadAudit();
}

async function pick(id) {
  st.user = id; localStorage.setItem("govUser", id);
  st.me = await api("/api/me");
  $("#tab-approvals").disabled = !st.me.can.approve; $("#tab-audit").disabled = !st.me.can.audit;
  $("#people").replaceChildren(...st.users.map((u) => h("button", { type: "button", class: `person${u.id === id ? " on" : ""}`, onclick: () => pick(u.id) },
    h("span", { class: "avatar", text: u.name[0] }), h("span", {}, h("strong", { text: u.name }), h("span", { class: "muted small", text: ` ${u.role.replace(/_/g, " ")}` })))));
  showTab("ask");
}

(async function init() {
  const info = await (await fetch("/api/info")).json();
  document.title = info.title; $("#title").textContent = info.title; $("#subtitle").textContent = info.subtitle;
  st.users = info.users;
  for (const t of document.querySelectorAll('[role="tab"]')) t.addEventListener("click", () => !t.disabled && showTab(t.id.slice(4)));
  $("#ask-form").addEventListener("submit", ask);
  $("#verify").addEventListener("click", async () => { const v = await api("/api/audit/verify"); $("#verify-out").textContent = v.ok ? `Chain intact (${v.records} records)` : `Broken at line ${v.broken_at}`; });
  await pick(st.users.some((u) => u.id === st.user) ? st.user : st.users[0].id);
})().catch((e) => toast(e.message));
