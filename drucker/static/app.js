import { TEXT } from "/static/i18n.js";
import { hoardLinks } from "/api/family/uri-links.js";
import { rowsInto } from "/api/family/fast.js";
import { panel } from "/static/frame.js";

const main = document.getElementById("main");
let lang = (() => { try { return localStorage.getItem("drucker-lang"); } catch { return null; } })() || (navigator.language || "es").slice(0, 2);
if (!TEXT[lang]) lang = "es";
const t = (k) => TEXT[lang][k] ?? k;
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const $ = (sel, root = document.body) => root.querySelector(sel);
const $$ = (sel, root = document.body) => [...root.querySelectorAll(sel)];
const ctx = { page: "", engagement: null, deliverable: null };
let routeRevision = 0;
let arrivedHash;
let arrivalTimer;

const pathId = (id) => encodeURIComponent(id);
const linkedText = (value) => '<hoard-links describe="false">' + esc(value) + '</hoard-links>';

function copyAddress(kind, id) {
  const uri = "hoard://drucker/" + kind + "/" + pathId(id);
  return '<button class="h-btn h-btn-0 h-btn-s" type="button" data-copy-address="' + esc(uri) + '">' + esc(t("copy_address")) + '</button>';
}

document.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-copy-address]");
  if (!button) return;
  try {
    await navigator.clipboard.writeText(button.dataset.copyAddress);
    toast(t("address_copied"));
  } catch {
    fail(new Error(t("address_copy_failed")));
  }
});

function focusAt(target) {
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
}

function markArrival(target, title) {
  if (!target || arrivedHash === location.hash) return;
  arrivedHash = location.hash;
  target.setAttribute("data-hoard-arrived", "");
  focusAt(target);
  clearTimeout(arrivalTimer);
  arrivalTimer = setTimeout(() => target.removeAttribute("data-hoard-arrived"), 4000);
  document.getElementById("arrival-status").textContent = t("family_arrived") + " " + title;
}

async function api(path, method = "GET", body) {
  const res = await fetch(path, { method, headers: { "X-Lang": lang, ...(body ? { "Content-Type": "application/json" } : {}) }, body: body ? JSON.stringify(body) : undefined });
  const data = res.headers.get("content-type")?.includes("json") ? await res.json() : await res.text();
  if (!res.ok) { const e = new Error(data.error || data.detail || res.statusText); e.data = data; e.status = res.status; throw e; }
  return data;
}
let toastTimer;
function toast(msg, bad = false) {
  const el = document.getElementById("toast");
  el.textContent = msg; el.className = "show" + (bad ? " err" : "");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => (el.className = ""), 4500);
}
const fail = (e) => toast(e.message, true);
const guard = (fn) => async (...a) => { try { await fn(...a); } catch (e) { fail(e); } };
const opts = (list, cur, labelFn = (x) => t("v_" + x)) => list.map((v) => `<option value="${esc(v)}"${v === cur ? " selected" : ""}>${esc(labelFn(v))}</option>`).join("");
const lines = (s) => s.split("\n").map((x) => x.trim()).filter(Boolean);
const number = (v) => (typeof v === "number" ? v.toLocaleString(lang === "en" ? "en-GB" : "es-ES") : v);
const range = (h) => (h.max === h.min ? `${number(h.min)}` : `${number(h.min)}–${number(h.max)}`) + " " + t("hours");
const money = (m) => (m ? `, ${number(m.min)}–${number(m.max)} ${esc(m.currency)}` : "");
const shortHash = (h) => (h ? h.slice(0, 10) + "…" : t("hash_unknown"));

let filters = (() => { try { return JSON.parse(sessionStorage.getItem("drucker-filters")) || {}; } catch { return {}; } })();
filters = { query: filters.query || "", status: filters.status || "" };
// ---------- shell
const side = document.getElementById("side");
// One frame for every page: a bar with the title and its keys, the work below, and the details at the side.
function frame({ title, id = "", about = "", keys = "", tabs = "", body, details = "" }) {
  main.innerHTML = `<div class="h-herr"><h1${id ? ` id="${id}"` : ""} tabindex="-1" class="h-corta">${title}</h1><span class="about h-corta" title="${about.includes("<") ? "" : about}">${about}</span><span class="h-crece"></span>${keys}</div>${tabs}<div class="h-rueda" id="stage">${body}</div>`;
  side.innerHTML = details;
  document.getElementById("shell").dataset.sin = details ? "" : "inspector";
  document.getElementById("details-key").hidden = !details;
  panel(null);
}
function shell() {
  document.documentElement.lang = lang;
  document.title = "Drucker";
  document.getElementById("nav").setAttribute("aria-label", t("sections"));
  const other = lang === "es" ? "en" : "es", key = document.getElementById("language");
  key.dataset.lang = other; key.lang = other; key.textContent = other === "en" ? "English" : "Español";
  for (const node of $$("[data-t]")) node.textContent = t(node.dataset.t);
  for (const node of $$("[data-t-label]")) { node.setAttribute("aria-label", t(node.dataset.tLabel)); if (node.localName === "input") node.placeholder = t(node.dataset.tLabel); }
  const routes = [["encargos", "nav_eng"], ["comparar", "nav_cmp"], ["propuesta", "nav_prop"], ["revision", "nav_rev"], ["paquete", "nav_pkg"]];
  const page = location.hash.split("/")[1] || "encargos";
  const cur = { item: "encargos", version: "revision" }[page] || page;
  document.getElementById("nav").innerHTML = routes.map(([r, k]) => `<a href="#/${r === "encargos" && ctx.engagement ? "encargos/" + pathId(ctx.engagement) : r}"${cur === r ? ' aria-current="page"' : ""}>${esc(t(k))}</a>`).join("");
  const find = document.getElementById("find");
  find.status.innerHTML = `<option value="">${esc(t("all_states"))}</option>${opts(["lead", "active", "paused", "closed"], filters.status, (x) => t("s_" + x))}`;
  find.query.value = filters.query;
}
// The engagements stay at hand on every page; the one the page is about is lit.
let listTurn = 0;
async function drawList() {
  const turn = ++listTurn, list = await loadEngagements().catch(() => null);
  if (turn !== listTurn || !list) return;
  const facts = (e) => [e.client_name, e.deliverables.next_due ? dateText(e.deliverables.next_due) : t("s_" + e.status)].filter(Boolean).join(", ");
  document.getElementById("eng-nav").innerHTML = list.map((e) => `<a class="h-fila row2" href="#/encargos/${pathId(e.id)}" data-eng="${esc(e.id)}" data-hoard-thing="hoard://drucker/engagement/${pathId(e.id)}" data-hoard-type="task" data-hoard-title="${esc(e.name)}"><span>${esc(e.name)}</span><small>${esc(facts(e))}</small></a>`).join("")
    || `<p class="muted small">${esc(t(filters.query || filters.status ? "no_match" : "none"))}</p>`;
  $$("[data-eng]").forEach((row) => row.setAttribute("aria-current", String(row.dataset.eng === ctx.engagement)));
  document.getElementById("state-line").textContent = `${list.length} ${t(list.length === 1 ? "one_eng" : "engagements").toLowerCase()}`;
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-lang]");
  if (b) { lang = b.dataset.lang; try { localStorage.setItem("drucker-lang", lang); } catch {} route(); }
});
{
  const find = document.getElementById("find");
  let typing;
  const search = () => {
    filters = { query: find.query.value.trim(), status: find.status.value };
    try { sessionStorage.setItem("drucker-filters", JSON.stringify(filters)); } catch {}
    void drawList();
  };
  find.onsubmit = (ev) => { ev.preventDefault(); search(); };
  find.query.oninput = () => { clearTimeout(typing); typing = setTimeout(search, 200); };
  find.status.onchange = search;
  document.getElementById("home").onclick = () => { ctx.engagement = null; ctx.deliverable = null; };
}
window.addEventListener("hashchange", route);

async function route() {
  try { await show(); } finally { shell(); void drawList(); }
}
async function show() {
  shell();
  const revision = ++routeRevision;
  const [, page = "encargos", rawId] = location.hash.split("/");
  if (arrivedHash !== location.hash) {
    arrivedHash = undefined;
    document.getElementById("arrival-status").textContent = "";
  }
  ctx.page = page;
  const exact = rawId && ["encargos", "revision", "item", "version", "paquete"].includes(page);
  try {
    const id = exact ? pathId(decodeURIComponent(rawId)) : "";
    if (page === "encargos" || page === "item") {
      if (!id && page === "encargos") return await listView();
      const item = page === "item" ? await api("/api/family/address/item/" + id) : null;
      if (revision !== routeRevision) return;
      ctx.page = "encargos";
      if (item) tab = item.kind;
      const e = await fileView(item ? pathId(item.engagement_id) : id, revision);
      const target = item ? $('[data-item-id="' + CSS.escape(decodeURIComponent(id)) + '"]') : $("#engagement-title");
      if (e) markArrival(target, item ? target?.cells[0].textContent : e.name);
      return;
    }
    if (page === "comparar") return await compareView();
    if (page === "propuesta") return await proposalView();
    if (page === "revision" || page === "version") {
      const version = page === "version" ? await api("/api/family/address/version/" + id) : null;
      const deliverableId = version ? pathId(version.deliverable_id) : id;
      const d = deliverableId ? await api("/api/deliverables/" + deliverableId) : null;
      if (revision !== routeRevision) return;
      ctx.page = "revision";
      if (d) {
        ctx.engagement = d.engagement_id;
        ctx.deliverable = d.id;
      }
      if (!await reviewView(d, revision) || !d) return;
      const target = version ? $('[data-version-id="' + CSS.escape(decodeURIComponent(id)) + '"]') : $("#deliverable-title");
      markArrival(target, version ? d.name + ", " + t("version") + " " + version.n : d.name);
      return;
    }
    if (page === "paquete") {
      const version = id ? await api("/api/family/address/version/" + id) : null;
      if (revision !== routeRevision) return;
      if (version) { ctx.engagement = version.engagement_id; ctx.deliverable = version.deliverable_id; }
      return await packageView(version?.n, revision);
    }
    location.hash = "#/encargos";
  } catch (e) {
    if (revision !== routeRevision) return;
    if (exact && (e.status === 404 || e instanceof URIError)) {
      frame({ title: esc(t("family_missing")), body: '<div class="h-vacio"><a class="h-btn" href="#/encargos">' + esc(t("back")) + '</a></div>' });
      main.focus();
      return;
    }
    frame({ title: esc(t("err_load")), body: '<p class="errbox" role="alert">' + esc(e.message) + '</p>' });
  }
}

async function engagementPicker(selected, onChange, extra = "") {
  const list = await api("/api/engagements");
  const html = `<label>${esc(t("pick_eng"))}<select id="eng"><option value="">${esc(t("pick_first"))}</option>${list.map((e) => `<option value="${e.id}"${e.id === selected ? " selected" : ""}>${esc(e.name)}</option>`).join("")}</select></label>`;
  return { html, bind: () => $("#eng").addEventListener("change", (ev) => { ctx.engagement = ev.target.value || null; onChange(ev.target.value); }) };
}

// ---------- Encargos: list
async function listView() {
  const revision = routeRevision;
  ctx.engagement = null;
  ctx.deliverable = null;
  const [list, tray] = await Promise.all([loadEngagements(), api("/api/attention")]);
  if (revision !== routeRevision) return;
  const owed = Object.entries(tray.payments).map(([c, v]) => `${number(v)} ${c}`).join(", ");
  frame({ title: esc(t("tray")), about: esc([tray.items.length || "", owed ? `${t("owed")} ${owed}` : ""].filter(Boolean).join(", ")),
    body: `${attentionTable(tray)}<h2 class="band">${esc(t("engagements"))}</h2><div id="eng-list"></div>`,
    details: `<h2>${esc(t("new_eng"))}</h2><form id="new" class="sheet">
    <label class="h-dato"><span>${esc(t("name"))}</span><input name="name" required /></label><label class="h-dato"><span>${esc(t("client"))}</span><input name="client_name" /></label>
    <label class="h-dato"><span>${esc(t("budget_min"))}</span><input name="budget_min" type="number" min="0" step="any" /></label><label class="h-dato"><span>${esc(t("budget_max"))}</span><input name="budget_max" type="number" min="0" step="any" /></label>
    <label class="h-dato"><span>${esc(t("currency"))}</span><input name="currency" value="EUR" maxlength="3" /></label>
    <label class="tall">${esc(t("origin"))}<textarea name="origin" rows="4"></textarea></label>
    <div class="bar"><button class="h-btn h-btn-1">${esc(t("create"))}</button><button type="button" id="ex">${esc(t("load_example"))}</button></div></form>
    <p class="muted small">${esc(t("people_note"))}</p>` });
  showEngagements(list);
  $("#ex").onclick = guard(async () => { const e = await api("/api/example/load", "POST"); location.hash = "#/encargos/" + e.id; });
  $("#new").onsubmit = guard(async (ev) => { ev.preventDefault(); const e = await api("/api/engagements", "POST", formBody(ev.target)); location.hash = "#/encargos/" + e.id; });
  stageRows();
}
// A row of a table opens what it is about.
function stageRows() {
  $("#stage").onclick = (event) => { const row = event.target.closest("tr.click"); if (row && !event.target.closest("a, button, input, select, label")) $("a", row).click(); };
}
const loadEngagements = () => api("/api/engagements?" + new URLSearchParams(Object.entries(filters).filter(([, v]) => v)));
const dateText = (iso) => (iso ? new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES", { dateStyle: "medium", timeZone: "UTC" }).format(new Date(iso.slice(0, 10))) : "");
const momentText = (iso) => new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "es-ES", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
const stateChip = (state) => `<span class="chip ${{ accepted: "ok", changes: "bad", review: "warn" }[state] || ""}">${esc(t("ds_" + state))}</span>`;
// Years of engagements: only the rows on screen are painted.
let painted = null;
function showEngagements(list) {
  painted?.stop(); painted = null;
  $("#eng-list").innerHTML = engagementTable(list);
  if (list.length) painted = rowsInto($("#eng-list tbody"), list, engagementRow);
}
function engagementTable(list) {
  if (!list.length) return `<p class="muted">${esc(t(filters.query || filters.status ? "no_match" : "none"))}</p>`;
  return `<div class="scroll"><table class="h-tabla"><thead><tr><th>${esc(t("name"))}</th><th>${esc(t("client"))}</th><th>${esc(t("status"))}</th><th class="h-num">${esc(t("accepted_of"))}</th><th class="h-num">${esc(t("next_due"))}</th><th class="h-num">${esc(t("budget"))}</th></tr></thead><tbody></tbody></table></div>`;
}
const engagementRow = (e) => `<tr class="click" data-hoard-thing="hoard://drucker/engagement/${pathId(e.id)}" data-hoard-type="task" data-hoard-title="${esc(e.name)}"><td><a href="#/encargos/${pathId(e.id)}">${esc(e.name)}</a></td><td data-label="${esc(t("client"))}">${esc(e.client_name || "—")}</td><td data-label="${esc(t("status"))}"><span class="chip">${esc(t("s_" + e.status))}</span></td>
    <td class="h-num" data-label="${esc(t("accepted_of"))}">${e.deliverables.total ? `${e.deliverables.accepted}/${e.deliverables.total}` : "—"}</td><td class="h-num" data-label="${esc(t("next_due"))}">${esc(dateText(e.deliverables.next_due) || "—")}</td><td class="h-num" data-label="${esc(t("budget"))}">${budgetText(e)}</td></tr>`;
// What needs attention across the open engagements, each line one click from the exact item.
function attentionTable(tray) {
  if (!tray.items.length) return `<p class="h-vacio" id="tray">${esc(t("tray_empty"))}</p>`;
  const tone = { overdue: "bad", soon: "warn", open: "" };
  const line = (i) => `<tr class="click"><td><a href="${esc(i.path.slice(1))}">${esc(i.title.replace(" · ", ", "))}</a></td><td>${esc(t("tk_" + i.kind))}${i.count ? ", " + i.count : ""}</td>
    <td>${i.due ? `<span class="${tone[i.when]}">${esc(dateText(i.due))}${i.when === "overdue" ? ", " + esc(t("overdue")) : ""}</span>` : ""}</td><td class="h-num">${i.amount ? `${esc(number(i.amount))} ${esc(i.currency)}` : ""}</td><td class="muted">${i.title === i.engagement ? "" : esc(i.engagement)}</td></tr>`;
  return `<div class="scroll"><table class="h-tabla" id="tray"><thead><tr><th>${esc(t("what"))}</th><th>${esc(t("kind"))}</th><th>${esc(t("date"))}</th><th class="h-num">${esc(t("amount"))}</th><th>${esc(t("pick_eng"))}</th></tr></thead><tbody>${tray.items.map(line).join("")}</tbody></table></div>`;
}
const budgetText = (e) => (e.budget_min == null && e.budget_max == null ? "—" : `${number(e.budget_min) ?? "?"}–${number(e.budget_max) ?? "?"} ${esc(e.currency)}`);
function formBody(form) {
  const o = {};
  for (const [k, v] of new FormData(form)) { if (v === "") continue; o[k] = k.startsWith("budget") || k === "amount" ? Number(v) : v; }
  return o;
}

// ---------- Encargos: file
const KINDS = {
  assumption: { cols: ["text"], fields: [["text", "text"]] },
  question: { cols: ["text", "status", "answer"], fields: [["text", "text"], ["status", "select", ["open", "answered"]], ["answer", "text"]] },
  scope: { cols: ["title", "status", "origin", "deliverable"], fields: [["title", "text"], ["detail", "text"], ["status", "select", ["proposed", "agreed", "done", "dropped"]], ["origin", "select", ["initial", "agreement", "change"]], ["deliverable", "text"]] },
  milestone: { cols: ["title", "due", "status"], fields: [["title", "text"], ["due", "date"], ["status", "select", ["planned", "in_progress", "done", "late", "blocked"]], ["note", "text"]] },
  material: { cols: ["title", "kind", "ref"], fields: [["title", "text"], ["kind", "select", ["path", "url", "atlas", "note"]], ["ref", "text"], ["note", "text"]] },
  decision: { cols: ["what", "option", "hours", "date", "who"], fields: [["what", "text"], ["why", "text"], ["date", "date"], ["who", "text"]] },
  effort: { cols: ["title", "family", "part", "hours", "units"], fields: [["title", "text"], ["family", "select", ["format", "content", "pipeline", "quantity"]], ["part", "select", ["per_deliverable", "base", "per_extra", "per_unit"]], ["hours", "number"], ["units", "number"], ["note", "text"]] },
  payment: { cols: ["title", "kind", "amount", "status", "date", "source"], fields: [["title", "text"], ["kind", "select", ["invoice", "payment"]], ["amount", "number"], ["currency", "text"], ["status", "select", ["planned", "issued", "paid", "overdue"]], ["date", "date"], ["ledger_id", "text"]] },
};
const FIELD_LABEL = { ledger_id: "ledger_ref", origin: "origin_f", hours: "hours_f", part: "part_f", family: "family_f", option: "option_f", units: "units_f" };
let tab = "deliverables";

// ---------- The decision the work came from and the proofs it cites
function basisCard(basis) {
  if (!basis) return "";
  const tone = { current: "ok", kept: "ok", changed: "bad", missing: "bad", unavailable: "warn", unsupported: "", unchecked: "" };
  const proof = (i) => `<li data-proof="${i.position}"><blockquote>${esc(i.excerpt)}</blockquote>
    <div class="bar tight"><span class="chip ${tone[i.state]}">${esc(t("bs_" + i.state))}</span> <hoard-links describe="false">${esc(i.address)}</hoard-links></div>
    ${i.current_excerpt && i.state === "changed" ? `<p class="small"><strong>${esc(t("basis_now"))}</strong> ${esc(i.current_excerpt)}</p>` : ""}
    ${i.accepted ? `<p class="muted small">${esc(t("basis_before"))} ${esc(i.accepted.previous.excerpt)}</p>` : ""}
    ${i.state === "changed" ? `<form class="bar tight" data-accept="${i.position}"><label class="grow">${esc(t("note"))}<input name="note" /></label><button class="h-btn h-btn-s">${esc(t("basis_accept"))}</button></form>` : ""}</li>`;
  const [decision, ...evidence] = basis.items;
  return `<section aria-labelledby="basis-title"><div class="detail-title"><h2 id="basis-title">${esc(t("basis"))}</h2>
    ${basis.outdated.length ? `<span class="chip bad">${esc(t("basis_outdated"))}, ${basis.outdated.length}</span>` : ""}
    <button type="button" class="h-btn h-btn-s" data-check-basis>${esc(t("basis_check"))}</button><span class="muted small" data-basis-status role="status">${basis.checked ? esc(t("basis_checked") + " " + basis.checked.slice(0, 16).replace("T", " ")) : ""}</span></div>
    <ul class="plain proofs">${proof(decision)}</ul>
    ${evidence.length ? `<details${basis.outdated.length ? " open" : ""}><summary>${esc(t("basis_proofs"))} (${evidence.length})</summary><ul class="plain proofs">${evidence.map(proof).join("")}</ul></details>` : ""}</section>`;
}
function bindBasis(engagementId, after) {
  const box = $("#basis");
  if (!box?.firstElementChild) return;
  const show = (basis, note) => {
    box.innerHTML = basisCard(basis);
    bindBasis(engagementId, after);
    if (note) $("[data-basis-status]", box).textContent = note;
    after?.();
  };
  $("[data-check-basis]", box).onclick = guard(async (ev) => {
    ev.target.disabled = true;
    $("[data-basis-status]", box).textContent = t("loading");
    try {
      const b = await api(`/api/engagements/${pathId(engagementId)}/basis/check`, "POST");
      show(b, b.unavailable_apps.length ? t("basis_silent") + " " + b.unavailable_apps.join(", ") : "");
    } finally { ev.target.disabled = false; }
  });
  $$("[data-accept]", box).forEach((form) => (form.onsubmit = guard(async (ev) => {
    ev.preventDefault();
    show(await api(`/api/engagements/${pathId(engagementId)}/basis/${form.dataset.accept}/accept`, "POST", { note: form.note.value }));
    toast(t("saved"));
  })));
}

async function fileView(id, revision = routeRevision) {
  const [e, templateList] = await Promise.all([api("/api/engagements/" + id), api("/api/templates")]);
  if (revision !== routeRevision) return;
  ctx.engagement = e.id;
  ctx.deliverable = null;
  const tabs = ["deliverables", "scope", "milestone", "question", "decision", "material", "payment", "effort", "assumption", "changes", "refs", "history"];
  const types = templateList.templates;
  const accepted = e.deliverables.filter((d) => d.state === "accepted").length;
  frame({ title: esc(e.name), id: "engagement-title", about: esc([e.client_name, t("s_" + e.status), e.deliverables.length ? `${accepted}/${e.deliverables.length} ${t("accepted_of").toLowerCase()}` : ""].filter(Boolean).join(", ")), keys: copyAddress("engagement", e.id),
    tabs: `<div class="h-tabs" role="tablist" aria-label="${esc(t("sections"))}">${tabs.map((k) => `<button role="tab" id="tab-${k}" data-tab="${k}" aria-controls="pane" aria-selected="${k === tab}" tabindex="${k === tab ? 0 : -1}">${esc(t("tab_" + k))}</button>`).join("")}</div>`,
    body: `<div id="pane" role="tabpanel" tabindex="0" aria-labelledby="tab-${tab}"></div>`,
    details: `<hoard-proposal uri="hoard://drucker/engagement/${pathId(e.id)}"></hoard-proposal><div id="basis">${basisCard(e.basis)}</div>
  <form id="head" class="sheet"><h2>${esc(t("eng_data"))}</h2>
    <label class="h-dato"><span>${esc(t("name"))}</span><input name="name" data-proposal-path="name" value="${esc(e.name)}" required /></label>
    <label class="h-dato"><span>${esc(t("client"))}</span><input name="client_name" data-proposal-path="client_name" value="${esc(e.client_name)}" /></label>
    <label class="h-dato"><span>${esc(t("client_ref"))}</span><input name="people_id" value="${esc(e.client_ref?.id || "")}" /></label>
    <label class="h-dato"><span>${esc(t("status"))}</span><select name="status" data-proposal-path="status">${opts(["lead", "active", "paused", "closed"], e.status, (x) => t("s_" + x))}</select></label>
    <label class="h-dato"><span>${esc(t("budget_min"))}</span><input name="budget_min" data-proposal-path="budget_min" type="number" min="0" step="any" value="${e.budget_min ?? ""}" /></label>
    <label class="h-dato"><span>${esc(t("budget_max"))}</span><input name="budget_max" data-proposal-path="budget_max" type="number" min="0" step="any" value="${e.budget_max ?? ""}" /></label>
    <label class="h-dato"><span>${esc(t("currency"))}</span><input name="currency" value="${esc(e.currency)}" maxlength="3" /></label>
    <label class="h-dato"><span>${esc(t("eng_type"))}</span><select name="kind">${types.map((x) => `<option value="${x.type}"${x.type === e.kind ? " selected" : ""}>${esc(x.name)}</option>`).join("")}</select></label>
    <label class="tall">${esc(t("origin"))}<textarea name="origin" rows="4" data-proposal-path="origin">${esc(e.origin)}</textarea></label>
    <label class="tall">${esc(t("notes"))}<textarea name="notes" rows="4" data-proposal-path="notes">${esc(e.notes)}</textarea></label>
    <div class="bar"><button class="h-btn">${esc(t("save"))}</button><button type="button" id="del" class="h-btn h-btn-0 h-btn-x">${esc(t("delete"))}</button></div></form><p class="muted small">${esc(t("people_note"))}</p>` });
  document.title = e.name + ", Drucker";
  window.hoardProposals?.watch?.(document.getElementById("shell"), { uri: "hoard://drucker/engagement/" + pathId(e.id) });
  bindBasis(e.id);
  $("#head").onsubmit = guard(async (ev) => {
    ev.preventDefault();
    const f = new FormData(ev.target), body = {};
    for (const k of ["name", "client_name", "status", "currency", "origin", "notes", "kind"]) body[k] = f.get(k);
    for (const k of ["budget_min", "budget_max"]) body[k] = f.get(k) === "" ? null : Number(f.get(k));
    const pid = f.get("people_id").trim();
    body.client_ref = pid ? { app: "people", id: pid, label: f.get("client_name") } : null;
    await api("/api/engagements/" + id, "PUT", body); toast(t("saved")); await fileView(id);
  });
  $("#del").onclick = guard(async () => { if (confirm(t("delete") + "?")) { await api("/api/engagements/" + id, "DELETE"); location.hash = "#/encargos"; } });
  const buttons = $$("[data-tab]");
  const selectTab = (choice) => {
    tab = choice.dataset.tab;
    buttons.forEach((button) => {
      button.setAttribute("aria-selected", button === choice);
      button.tabIndex = button === choice ? 0 : -1;
    });
    $("#pane").setAttribute("aria-labelledby", choice.id);
    pane(e).catch(fail);
  };
  buttons.forEach((button, index) => {
    button.onclick = () => selectTab(button);
    button.onkeydown = (event) => {
      const positions = { ArrowLeft: (index + buttons.length - 1) % buttons.length, ArrowRight: (index + 1) % buttons.length, Home: 0, End: buttons.length - 1 };
      if (!Object.hasOwn(positions, event.key)) return;
      event.preventDefault();
      const choice = buttons[positions[event.key]];
      choice.focus();
      selectTab(choice);
    };
  });
  await pane(e);
  return revision === routeRevision ? e : null;
}

async function pane(e) {
  const previous = $("#pane");
  const el = previous.cloneNode(false);
  previous.replaceWith(el);
  const kind = tab;
  if (tab === "history") {
    const h = await api(`/api/engagements/${e.id}/history`);
    el.innerHTML = h.length ? `<table class="h-tabla"><tbody>${h.map((x) => `<tr><td class="muted when">${esc(momentText(x.ts))}</td><td class="wrap">${linkedText(x.summary)}</td></tr>`).join("")}</tbody></table>` : `<p class="muted">${esc(t("history_empty"))}</p>`;
    return;
  }
  if (tab === "changes") return changesPane(e, el);
  if (tab === "refs") return refsPane(e, el);
  if (tab === "deliverables") {
    const met = (d) => { const last = d.versions.at(-1)?.review; return d.criteria.length ? (last ? `${last.checked.length}/${d.criteria.length}` : `0/${d.criteria.length}`) : ""; };
    const open = e.deliverables.filter((d) => d.state !== "accepted"), left = open.reduce((sum, d) => sum + (d.hours || 0), 0);
    el.innerHTML = (e.deliverables.length ? `<div class="scroll"><table class="h-tabla"><thead><tr><th>${esc(t("deliverable"))}</th><th>${esc(t("status"))}</th><th>${esc(t("version"))}</th><th class="h-num">${esc(t("criteria"))}</th><th class="h-num">${esc(t("hours_f"))}</th><th class="h-num">${esc(t("due_f"))}</th></tr></thead><tbody>
      ${e.deliverables.map((d) => `<tr class="click" tabindex="-1" data-hoard-thing="hoard://drucker/deliverable/${pathId(d.id)}" data-hoard-type="document" data-hoard-title="${esc(d.name)}" data-proposal-path="deliverables/${pathId(d.id)}"><td><a href="#/revision/${pathId(d.id)}" data-proposal-path="deliverables/${pathId(d.id)}/name">${esc(d.name)}</a></td><td>${stateChip(d.state)}${d.versions.at(-1)?.returned?.status === "done" ? ` <span class="chip ok">${esc(t("returned"))}</span>` : ""}</td>
        <td>${d.versions.length ? "v" + d.latest + (d.to_deliver ? `, ${esc(t("to_deliver")).toLowerCase()} v${d.to_deliver}` : "") : `<span class="muted">${esc(t("no_ver"))}</span>`}</td><td class="h-num" data-proposal-path="deliverables/${pathId(d.id)}/criteria">${met(d)}</td>
        <td class="h-num" data-proposal-path="deliverables/${pathId(d.id)}/hours">${d.hours == null ? "" : number(d.hours) + " h"}</td><td class="h-num" data-proposal-path="deliverables/${pathId(d.id)}/due">${esc(dateText(d.due))}</td></tr>`).join("")}</tbody>
      ${left ? `<tfoot><tr><td colspan="4">${esc(t("left"))}</td><td class="h-num">${number(left)} h</td><td></td></tr></tfoot>` : ""}</table></div>` : "") +
      `<form id="split" class="foot-form"><h3>${esc(t("split"))}</h3><div id="parts"></div>
      <div class="bar"><button type="button" id="more">${esc(t("split_more"))}</button><button class="h-btn">${esc(t("split_save"))}</button></div></form>`;
    stageRows();
    const part = () => {
      const row = document.createElement("fieldset"); row.setAttribute("aria-label", t("deliverable"));
      row.className = "grid";
      row.innerHTML = `<label>${esc(t("name"))}<input name="name" required /></label><label>${esc(t("due_f"))}<input name="due" type="date" /></label>
        <label>${esc(t("hours_f"))}<input name="hours" type="number" min="0" step="any" /></label><label>${esc(t("kind"))}<input name="kind" placeholder="pdf, glb…" /></label><label class="wide">${esc(t("criteria_lines"))}<textarea name="criteria" rows="2"></textarea></label>`;
      $("#parts").append(row);
      return row;
    };
    part();
    $("#more").onclick = () => $("input", part()).focus();
    $("#split").onsubmit = guard(async (ev) => {
      ev.preventDefault();
      const deliverables = $$("fieldset", ev.target).map((row) => ({ name: $("[name=name]", row).value, due: $("[name=due]", row).value || null, kind: $("[name=kind]", row).value, hours: $("[name=hours]", row).value === "" ? null : Number($("[name=hours]", row).value), criteria: lines($("[name=criteria]", row).value) }));
      await api(`/api/engagements/${e.id}/deliverables`, "POST", { deliverables });
      toast(t("saved")); await fileView(e.id);
    });
    return;
  }
  const def = KINDS[kind], items = e.items[kind];
  const cell = (it, c) => {
    if (c === "source") return `<span class="chip ${it.source === "ledger" ? "ok" : "warn"}">${esc(t(it.source))}</span>`;
    if (c === "hours" && it.hours && typeof it.hours === "object") return esc(range(it.hours));
    if (c === "option") return it.option ? esc(t("o_" + it.option)) : "";
    const v = it[c];
    return ["status", "origin", "kind", "family", "part"].includes(c) && v ? esc(t("v_" + v)) : linkedText(v);
  };
  el.innerHTML = `<div class="scroll"><table class="h-tabla"><thead><tr>${def.cols.map((c) => `<th>${esc(t(FIELD_LABEL[c] || c))}</th>`).join("")}<th></th></tr></thead><tbody>
    ${items.map((it) => `<tr tabindex="-1" data-item-id="${esc(it.id)}" data-proposal-path="${kind}/${esc(it.id)}">${def.cols.map((c) => `<td class="${c === "amount" ? "h-num" : "wrap"}" data-proposal-path="${kind}/${esc(it.id)}/${c}">${cell(it, c)}</td>`).join("")}<td class="row-keys"><button class="h-btn h-btn-0 h-btn-s" data-edit="${esc(it.id)}">${esc(t("edit"))}</button> ${copyAddress("item", it.id)} <button class="h-btn h-btn-0 h-btn-x h-btn-s" data-rm="${esc(it.id)}">${esc(t("delete"))}</button></td></tr>`).join("") || `<tr><td colspan="${def.cols.length + 1}" class="muted">${esc(t("none"))}</td></tr>`}</tbody></table></div>
    <form id="itemf" class="foot-form grid"></form>`;
  const form = $("#itemf");
  const draw = (it = {}) => {
    form.innerHTML = def.fields.map(([k, type, list]) => {
      const lbl = esc(t(FIELD_LABEL[k] || k));
      const v = k === "ledger_id" ? it.ledger?.id : it[k];
      if (type === "select") return `<label>${lbl}<select name="${k}">${opts(list, v ?? list[0])}</select></label>`;
      return `<label>${lbl}<input name="${k}" type="${type}"${type === "number" ? ' min="0" step="any"' : ""} value="${esc(v ?? (k === "currency" ? e.currency : k === "units" ? "1" : ""))}" /></label>`;
    }).join("") + `<div class="bar"><input type="hidden" name="__id" value="${it.id || ""}" /><button class="h-btn h-btn-1">${esc(it.id ? t("save") : t("add"))}</button>${it.id ? `<button type="button" id="cx">${esc(t("cancel"))}</button>` : ""}</div>`;
    const cx = $("#cx", form); if (cx) cx.onclick = () => draw();
  };
  draw();
  form.onsubmit = guard(async (ev) => {
    ev.preventDefault();
    const f = new FormData(form), body = {}, itemId = f.get("__id");
    const NUM = ["amount", "hours", "units"];
    for (const [k, v] of f) { if (k === "__id") continue; if (v === "" && !itemId) continue; body[k] = NUM.includes(k) ? (v === "" ? null : Number(v)) : v === "" ? (k === "date" || k === "due" ? null : "") : v; }
    if (body.ledger_id !== undefined) { body.ledger = body.ledger_id ? { app: "ledger", id: body.ledger_id } : null; delete body.ledger_id; }
    await api(`/api/engagements/${e.id}/items/${kind}` + (itemId ? "/" + itemId : ""), itemId ? "PUT" : "POST", body);
    toast(t("saved")); await fileView(e.id);
  });
  $$("[data-edit]").forEach((b) => (b.onclick = () => { draw(items.find((i) => i.id === b.dataset.edit)); form.querySelector("input:not([type=hidden]), select")?.focus(); }));
  $$("[data-rm]").forEach((b) => (b.onclick = guard(async () => { await api(`/api/engagements/${e.id}/items/${b.dataset.rm}`, "DELETE"); await fileView(e.id); })));
}

// ---------- Órdenes de cambio (decisiones comerciales) y referencias vivas
async function changesPane(e, el) {
  const r = await api(`/api/engagements/${e.id}/change-orders`);
  const version = (label, v) => `<a href="#/version/${pathId(v.id)}">${esc(t(label))} ${v.n}</a> <span class="muted small">${esc(shortHash(v.sha256))}</span>`;
  const impact = (part) => {
    const state = part.status === "fixed" || part.status === "wontfix" ? "c_" + part.status : "impact_" + part.status;
    return `<div class="note-row" data-impact="${esc(part.status)}"><strong>${esc(part.name)}</strong>, ${esc(t(state).toLowerCase())}
      <div>${version("impact_initial", part.initial)}</div>
      ${part.fixed_in ? `<div>${version("fixed_in", part.fixed_in)}</div>` : ""}
      ${part.latest.id !== part.initial.id && part.latest.id !== part.fixed_in?.id ? `<div>${version("impact_latest", part.latest)}</div>` : ""}</div>`;
  };
  const row = (x) => `<tr><td>${linkedText(x.request)}<div><a href="#/item/${pathId(x.decision_id)}">${esc(t("impact_log"))}</a></div>
    ${(x.affected || []).map(impact).join("")}</td><td>${x.hours ? esc(range(x.hours)) : ""}</td><td>${x.money ? `${x.money.min}–${x.money.max} ${esc(x.money.currency)}` : ""}</td><td>${esc(x.date || "")}</td><td>${esc(x.who)}</td><td>${linkedText(x.why)}</td></tr>`;
  const head = `<thead><tr><th>${esc(t("request"))}</th><th>${esc(t("hours_f"))}</th><th>${esc(t("amount"))}</th><th>${esc(t("date"))}</th><th>${esc(t("who"))}</th><th>${esc(t("why"))}</th></tr></thead>`;
  const block = (title, rows) => rows.length ? `<h3>${esc(title)}</h3><div class="scroll"><table>${head}<tbody>${rows.map(row).join("")}</tbody></table></div>` : "";
  const T = r.totals;
  el.innerHTML = `<p class="muted small">${esc(t("co_intro"))}</p>
    <div class="${r.change_orders.length ? "okbox" : "muted"}">${esc(t("co_total"))}: ${T.count}, <span class="range">${range(T.hours)}</span>${Object.entries(T.money || {}).map(([c, m]) => `, ${number(m.min)}–${number(m.max)} ${esc(c)}`).join("")}${T.money_complete || !T.count ? "" : ` (${esc(t("co_partial"))})`}</div>
    ${block(t("co_accepted"), r.change_orders)}${block(t("co_included"), r.included)}${block(t("co_deferred"), r.deferred)}${block(t("co_specify"), r.to_specify)}${block(t("co_superseded"), r.superseded)}
    <div class="bar"><a href="/api/engagements/${e.id}/change-orders.md?lang=${lang}">${esc(t("co_download"))}</a></div>`;
}
async function refsPane(e, el) {
  el.innerHTML = `<p class="muted small">${esc(t("refs_intro"))}</p><p class="muted">${esc(t("loading"))}</p>`;
  const r = await api(`/api/engagements/${e.id}/refs`);
  const items = r.items || r.refs || [];
  const live = (l) => {
    if (l.state !== "ok") return "";
    const diff = l.matches_stored === false ? ` <span class="chip warn">${esc(t("refs_differs"))}</span>` : "";
    if (l.app === "people") return esc(l.name) + diff;
    if (l.app === "ledger") return `${esc([l.counterparty, l.amount, l.date].filter((x) => x != null).join(", "))}` + diff;
    return `${esc(l.title ?? "")} <span class="muted small">${esc(l.path ?? "")}</span> ${esc(shortHash(l.sha256))}`;
  };
  const chip = (l) => `<span class="chip ${l.state === "ok" ? "ok" : l.state === "unavailable" ? "warn" : "bad"}">${esc(l.state)}</span>`;
  el.innerHTML = `<p class="muted small">${esc(t("refs_intro"))}</p><div class="scroll"><table class="h-tabla"><thead><tr><th>${esc(t("refs_where"))}</th><th>${esc(t("refs_ref"))}</th><th>${esc(t("refs_state"))}</th><th>${esc(t("refs_now"))}</th></tr></thead><tbody>
    ${items.map((i) => `<tr><td>${esc(i.where?.kind ?? "")}: ${esc(i.where?.title ?? "")}</td><td>${esc(i.ref?.app ?? "")} ${esc(i.ref?.id ?? "")}</td><td>${chip(i.live)}</td><td>${live(i.live) || `<span class="muted small">${esc(i.live.detail || i.live.hint || "")}</span>`}</td></tr>`).join("") || `<tr><td colspan="4" class="muted">${esc(t("refs_none"))}</td></tr>`}</tbody></table></div>
    <div class="bar"><button id="refs-reload">${esc(t("refs_reload"))}</button></div>`;
  $("#refs-reload").onclick = guard(() => refsPane(e, el));
}

// ---------- Comparar alcance
async function compareView() {
  const picker = await engagementPicker(ctx.engagement, () => { $("#out").replaceChildren(); synonymsEditor().catch(fail); });
  frame({ title: esc(t("cmp_title")), keys: `${picker.html}<button type="button" id="ex">${esc(t("example"))}</button><button class="h-btn h-btn-1" form="cmp">${esc(t("compare"))}</button>`,
    body: `<form id="cmp" class="texts"><label>${esc(t("request"))}<textarea name="request" rows="7" required></textarea></label><label>${esc(t("agreement"))}<textarea name="agreement" rows="7"></textarea></label><label>${esc(t("initial"))}<textarea name="initial" rows="7"></textarea></label></form><div id="out"></div>`,
    details: `<div class="sheet"><h2>${esc(t("cmp_how"))}</h2><label class="h-dato"><span>${esc(t("mode"))}</span><select name="request_mode" form="cmp"><option value="delta">${esc(t("m_delta"))}</option><option value="full">${esc(t("m_full"))}</option></select></label>
  <label class="h-dato"><span>${esc(t("rate_min"))}</span><input name="rate_min" form="cmp" type="number" min="0" step="any" /></label><label class="h-dato"><span>${esc(t("rate_max"))}</span><input name="rate_max" form="cmp" type="number" min="0" step="any" /></label>
  <label class="h-dato"><span>${esc(t("currency"))}</span><input name="rate_cur" form="cmp" value="EUR" maxlength="3" /></label></div>
  <details id="syn"><summary>${esc(t("syn_title"))}</summary><div id="syn-body"></div></details><details id="bands"><summary>${esc(t("bands"))}</summary><div id="bands-body"></div></details>` });
  picker.bind();
  await bandsEditor();
  await synonymsEditor();
  const form = $("#cmp");
  $("#ex").onclick = guard(async () => { const ex = (await api("/api/example")).scope_compare; form.initial.value = ex.initial.join("\n"); form.agreement.value = ex.agreement.join("\n"); form.request.value = ex.request; form.dataset.ctx = JSON.stringify(ex.context); });
  form.onsubmit = guard(async (ev) => {
    ev.preventDefault();
    const body = { request: form.request.value, request_mode: form.request_mode.value, lang };
    if (form.initial.value.trim()) body.initial = form.initial.value;
    if (form.agreement.value.trim()) body.agreement = form.agreement.value;
    if (ctx.engagement) body.engagement_id = ctx.engagement;
    if (form.dataset.ctx) body.context = JSON.parse(form.dataset.ctx);
    if (form.rate_min.value && form.rate_max.value) body.hourly_rate = { min: Number(form.rate_min.value), max: Number(form.rate_max.value), currency: form.rate_cur.value.toUpperCase() };
    const result = await api("/api/scope/compare", "POST", body);
    const targets = body.engagement_id ? (await api(`/api/engagements/${body.engagement_id}/change-orders`)).review_targets : [];
    if (form.isConnected && (body.engagement_id || null) === ctx.engagement) renderCompare(result, targets || []);
  });
}
// Synonyms for matching: per engagement when one is picked, otherwise the shared list
async function synonymsEditor() {
  const mine = ctx.engagement ? await api(`/api/engagements/${ctx.engagement}/synonyms`) : null;
  const shared = (await api("/api/settings")).synonyms || [];
  const groups = mine ? mine.groups : shared;
  const toText = (g) => g.map((x) => x.join(" = ")).join("\n");
  $("#syn-body").innerHTML = `<p class="muted small">${esc(t("syn_intro"))}</p>
    <p class="small"><strong>${esc(mine ? t("syn_for_eng") : t("syn_shared"))}</strong></p>
    <textarea id="syn-text" rows="4" placeholder="informe = reporte">${esc(toText(groups))}</textarea>
    ${mine && shared.length ? `<p class="muted small">${esc(t("syn_shared"))}: ${esc(shared.map((x) => x.join(" = ")).join(", "))}</p>` : ""}
    <div class="bar"><button type="button" id="syn-save">${esc(t("save"))}</button></div>`;
  $("#syn-save").onclick = guard(async () => {
    const parsed = lines($("#syn-text").value).map((l) => l.split("=").map((x) => x.trim()).filter(Boolean)).filter((g) => g.length > 1);
    if (mine) await api(`/api/engagements/${ctx.engagement}/synonyms`, "PUT", { groups: parsed });
    else await api("/api/settings", "PUT", { synonyms: parsed });
    toast(t("saved")); await synonymsEditor();
  });
}
// Effort bands saved for every comparison (drucker_settings / PUT /api/settings {bands})
async function bandsEditor() {
  const st = await api("/api/settings");
  const rows = Object.entries(st.bands).flatMap(([fam, parts]) => Object.entries(parts).map(([part, [lo, hi]]) => {
    const custom = st.bands_custom?.[fam]?.[part];
    return `<tr data-fam="${esc(fam)}" data-part="${esc(part)}"><td>${esc(t("bf_" + fam))}</td><td>${esc(t("bp_" + part))}</td>
      <td><input type="number" min="0" step="any" class="lo" value="${esc(lo)}" aria-label="${esc(t("band_min"))}" /></td>
      <td><input type="number" min="0" step="any" class="hi" value="${esc(hi)}" aria-label="${esc(t("band_max"))}" /></td>
      <td class="muted small">${custom ? esc(t("band_custom")) : esc(t("band_default"))} (${st.default_bands[fam][part].join("–")})</td></tr>`;
  })).join("");
  $("#bands-body").innerHTML = `<p class="muted small">${esc(t("bands_intro"))}</p>
    <table class="h-tabla bands"><thead><tr><th>${esc(t("band_family"))}</th><th>${esc(t("band_part"))}</th><th>${esc(t("band_min"))}</th><th>${esc(t("band_max"))}</th><th></th></tr></thead><tbody>${rows}</tbody></table>
    <div class="bar"><button type="button" id="bands-save">${esc(t("save_bands"))}</button><button type="button" id="bands-reset">${esc(t("reset_bands"))}</button>
    <button type="button" id="bands-suggest">${esc(t("bands_suggest"))}</button></div><div id="bands-sug"></div>`;
  $("#bands-suggest").onclick = guard(async () => {
    const s = await api("/api/bands/suggest");
    const body = s.parts.map((x) => `<tr><td>${esc(t("bf_" + x.family))}, ${esc(t("bp_" + x.part))}</td><td class="num">${x.n} (${x.engagements})</td><td class="num"><strong>${x.proposed.join("–")}</strong></td><td class="num">${x.current.join("–")}</td>
      <td class="num">${x.mean} ± ${x.stdev} (${x.min}–${x.max})</td><td><span class="chip ${x.reliability === "ok" ? "ok" : "warn"}">${esc(t("rel_" + x.reliability))}</span> <span class="muted small">${esc(x.note || "")}</span></td></tr>`).join("");
    $("#bands-sug").innerHTML = s.parts.length ? `<p class="muted small">${esc(s.method)}</p><div class="scroll"><table class="h-tabla"><thead><tr><th>${esc(t("band_family"))}</th><th>${esc(t("sug_n"))}</th><th>${esc(t("sug_proposed"))}</th><th>${esc(t("sug_current"))}</th><th>${esc(t("sug_spread"))}</th><th></th></tr></thead><tbody>${body}</tbody></table></div>
      ${Object.keys(s.bands).length ? `<div class="bar"><button type="button" id="sug-apply" class="h-btn h-btn-1">${esc(t("sug_apply"))}</button></div>` : ""}` : `<p class="muted">${esc(t("sug_none"))}</p>`;
    const ap = $("#sug-apply");
    if (ap) ap.onclick = guard(async () => { await api("/api/settings", "PUT", { bands: s.bands }); toast(t("saved")); await bandsEditor(); });
  });
  $("#bands-save").onclick = guard(async () => {
    const bands = {};
    $$("#bands-body tr[data-fam]").forEach((tr) => {
      const { fam, part } = tr.dataset, pair = [Number($(".lo", tr).value), Number($(".hi", tr).value)];
      const def = st.default_bands[fam][part], custom = st.bands_custom?.[fam]?.[part];
      if (custom || pair[0] !== def[0] || pair[1] !== def[1]) (bands[fam] ||= {})[part] = pair;  // only what the owner changed
    });
    if (!Object.keys(bands).length) return toast(t("saved"));
    await api("/api/settings", "PUT", { bands }); toast(t("saved")); await bandsEditor();
  });
  $("#bands-reset").onclick = guard(async () => { await api("/api/settings", "PUT", { bands: {} }); toast(t("saved")); await bandsEditor(); });
}
function impactPicker(targets) {
  const choices = (rows, selected = []) => rows.map(v =>
    `<label><input type="checkbox" name="affected" value="${esc(v.version_id)}" ${selected.includes(v.version_id) ? "checked" : ""}>
    ${esc(v.name)}, v${v.n} <span class="muted small">${esc(shortHash(v.sha256))}</span></label>`).join("");
  const box = document.createElement("details");
  box.innerHTML = `<summary>${esc(t("impact_select"))}</summary>
    <p class="small">${esc(t("impact_help"))}</p><div data-choices>${choices(targets)}</div>
    <label>${esc(t("impact_reason"))}<input name="impact-why"></label>
    <p class="muted small">${esc(t("impact_refresh_help"))}</p>
    <button class="h-btn h-btn-s" type="button" data-refresh>${esc(t("impact_refresh"))}</button>`;
  $("[data-refresh]", box).onclick = guard(async () => {
    const current = await api(`/api/engagements/${ctx.engagement}/change-orders`);
    const selected = $$("[name=affected]:checked", box).map(input => input.value);
    $("[data-choices]", box).innerHTML = choices(current.review_targets, selected);
  });
  return box;
}

function renderCompare(r, targets) {
  const card = (i) => `<article class="card ${i.class}"><span class="chip ${i.class}">${esc(t("c_" + i.class))}</span> <strong>${esc(i.text)}</strong>
    <div class="muted small">${esc(i.reason)}${i.note ? " " + esc(i.note) : ""}</div>
    ${i.match ? `<div class="muted small">${esc(t("matches"))}: “${esc(i.match.text)}” (${i.match.score})</div>` : ""}
    ${i.effort && i.effort.kind !== "none" && i.effort.kind !== "removal" ? `<div>${esc(t("effort"))}: <span class="range">${i.effort.hours ? range(i.effort.hours) + money(i.effort.money) : esc(t("unestimated"))}</span> <span class="chip">${esc(t("k_" + i.effort.kind))}</span><div class="muted small">${esc(i.effort.reason)}</div></div>` : ""}
    ${i.alternatives ? `<div class="small"><strong>${esc(t("options"))}</strong><ul class="plain">${i.alternatives.map((a) => `<li><strong>${esc(a.label || t("o_" + a.option))}</strong>${a.option === i.recommended ? ` <span class="chip warn">${esc(t("advised"))}</span>` : ""} ${esc(a.summary)}${ctx.engagement ? ` <button type="button" class="h-btn h-btn-s" data-pick="${esc(i.id)}|${esc(a.option)}">${esc(t("pick"))}</button>` : ""}</li>`).join("")}${i.recommended === "clarify" ? `<li><strong>${esc(t("o_clarify"))}</strong> <span class="chip warn">${esc(t("advised"))}</span></li>` : ""}</ul></div>` : ""}</article>`;
  $("#out").innerHTML = `
    <div class="okbox">${esc(t("total"))}: <span class="range">${range(r.totals.hours)}</span>, ${esc(t("certain"))}: ${range(r.totals.certain_hours)}, ${esc(t("up_to"))} +${r.totals.uncertain_hours_max} ${esc(t("hours"))}${r.totals.unestimated_items ? `, <strong>+ ${r.totals.unestimated_items} ${esc(t("unestimated_items"))}</strong>` : ""}</div>
    ${ctx.engagement ? "" : `<p class="muted small">${esc(t("pick_needs_eng"))}</p>`}${r.items.map(card).join("")}${r.removed.map(card).join("")}<p class="muted small">${esc(r.method)}</p>`;
  for (const card of $$(".card", $("#out"))) {
    const pick = $('[data-pick$="|include"], [data-pick$="|change_order"]', card);
    if (pick && targets.length) pick.closest("ul").before(impactPicker(targets));
  }
  $$("[data-pick]", $("#out")).forEach((b) => (b.onclick = guard(async () => {
    const [iid, option] = b.dataset.pick.split("|");
    const item = r.items.find((x) => x.id === iid), alt = item.alternatives.find((a) => a.option === option);
    const none = option === "defer" || option === "specify";
    const card = b.closest(".card");
    const affected_versions = $$("[name=affected]:checked", card).map(input => input.value);
    if (none && affected_versions.length) throw new Error(t("impact_defer"));
    const why = $("[name=impact-why]", card)?.value || "";
    if (card.dataset.saving) return;
    card.dataset.saving = "true";
    let out;
    try {
      out = await api(`/api/engagements/${ctx.engagement}/decide`, "POST", { request: item.text, option, why, affected_versions,
        hours: none ? null : (alt.hours || (item.effort && item.effort.hours) || null), money: none ? null : (item.effort && item.effort.money) || null, lang });
    } finally { delete card.dataset.saving; }
    b.disabled = true; b.textContent = t("picked");
    toast(out.summary);
  })));
}

// ---------- Propuesta
// With a single open engagement there is nothing to choose.
async function settleEngagement() {
  if (ctx.engagement) return;
  const open = (await api("/api/engagements")).filter((e) => e.status !== "closed");
  if (open.length === 1) ctx.engagement = open[0].id;
}
async function proposalView() {
  await settleEngagement();
  const picker = await engagementPicker(ctx.engagement, () => proposalView().catch(fail));
  const st = await api("/api/settings");
  const tpls = (await api("/api/templates")).templates;
  frame({ title: esc(t("prop_title")), keys: `${picker.html}<button class="h-btn h-btn-1" id="gen">${esc(t("generate"))}</button>`,
    body: `<div id="out">${ctx.engagement ? "" : `<div class="h-vacio"><b>${esc(t("pick_first"))}</b></div>`}</div>`,
    details: `<div class="sheet"><label class="h-dato"><span>${esc(t("template"))}</span><select id="ptpl"><option value="">${esc(t("tpl_engagement"))}</option>${tpls.map((x) => `<option value="${x.type}">${esc(x.name)}</option>`).join("")}</select></label>
  <label class="h-dato"><span>${esc(t("lang"))}</span><select id="plang"><option value="es"${lang === "es" ? " selected" : ""}>Español</option><option value="en"${lang === "en" ? " selected" : ""}>English</option></select></label></div><div id="prop-side"></div>
  <div class="sheet"><label class="tall">${esc(t("denylist"))}<textarea id="deny" rows="4">${esc(st.denylist.join(", "))}</textarea></label><div class="bar"><button id="sd">${esc(t("save_denylist"))}</button></div></div>` });
  picker.bind();
  $("#sd").onclick = guard(async () => { await api("/api/settings", "PUT", { denylist: $("#deny").value.split(",").map((s) => s.trim()).filter(Boolean) }); toast(t("saved")); });
  $("#gen").onclick = () => { fail(new Error(t("pick_first"))); $("#eng").focus(); };
  if (!ctx.engagement) return;
  const run = guard(async () => {
    const l = $("#plang").value;
    const tpl = $("#ptpl").value;
    const q = `?lang=${l}${tpl ? "&template=" + tpl : ""}`;
    const d = await api(`/api/engagements/${ctx.engagement}/proposal`, "POST", { format: "json", lang: l, ...(tpl ? { template: tpl } : {}) });
    const secs = Object.keys(d.sections).filter((k) => d.sentences.some((s) => s.section === k));
    // The draft reads as the page the client gets; what backs each sentence is at its side.
    $("#out").innerHTML = `<article class="h-hoja paper" data-look="content"><h2>${esc(d.title)}</h2>${secs.map((k) => `<h3>${esc(d.sections[k])}</h3>${d.sentences.filter((s) => s.section === k).map((s) => `<p class="said ${s.tag}" title="${esc(t("t_" + s.tag))}${s.source ? ", " + esc(s.source.kind) : ""}"><span class="tag">${esc(t("t_" + s.tag))}</span>${linkedText(s.text)}</p>`).join("")}`).join("")}</article>`;
    $("#prop-side").innerHTML = `${d.violations.length ? `<div class="errbox"><strong>${esc(t("not_ready"))}</strong> ${[...new Set(d.violations.map((v) => v.term))].map(esc).join(", ")}<ul>${d.violations.map((v) => `<li class="small">«${esc(v.text)}»</li>`).join("")}</ul></div>` : `<p class="okbox">${esc(t("client_ready"))}</p>`}
      <dl class="figures">${Object.entries(d.counts).map(([k, v]) => `<dt>${esc(t("t_" + k))}</dt><dd>${v}</dd>`).join("")}</dl>
      ${d.violations.length ? "" : `<div class="bar"><a class="h-btn" href="/api/engagements/${ctx.engagement}/proposal.docx${q}">${esc(t("dl_docx"))}</a><a class="h-btn h-btn-0" href="/api/engagements/${ctx.engagement}/proposal.md${q}">${esc(t("dl_md"))}</a><a class="h-btn h-btn-0" href="/api/engagements/${ctx.engagement}/proposal.html${q}">${esc(t("dl_html"))}</a></div>`}
      <form id="fa" class="adder"><label>${esc(t("add_assumption"))}<input name="text" required /></label><button>${esc(t("add"))}</button></form>
      <form id="fq" class="adder"><label>${esc(t("add_question"))}<input name="text" required /></label><button>${esc(t("add"))}</button></form>`;
    for (const [fid, kind] of [["fa", "assumption"], ["fq", "question"]]) $("#" + fid).onsubmit = guard(async (ev) => { ev.preventDefault(); await api(`/api/engagements/${ctx.engagement}/items/${kind}`, "POST", { text: ev.target.text.value }); await run(); });
  });
  $("#gen").onclick = run; run();
}

// ---------- Revisión
async function pickDeliverable(onChange) {
  await settleEngagement();
  const picker = await engagementPicker(ctx.engagement, () => { ctx.deliverable = null; onChange(); });
  const engagement = ctx.engagement ? await api("/api/engagements/" + pathId(ctx.engagement)) : null;
  const dels = engagement?.deliverables || [];
  if (!dels.some((d) => d.id === ctx.deliverable)) ctx.deliverable = dels[0]?.id || null;
  const html = picker.html + `<label>${esc(t("pick_del"))}<select id="del"><option value="">${esc(t("pick_del"))}</option>${dels.map((d) => `<option value="${d.id}"${d.id === ctx.deliverable ? " selected" : ""}>${esc(d.name)}</option>`).join("")}</select></label>`;
  return { html, bind() { picker.bind(); $("#del").onchange = (e) => { ctx.deliverable = e.target.value || null; onChange(); }; }, engagement };
}
function addRelated(deliverable, engagement) {
  const section = $("#related");
  const element = document.createElement("hoard-related");
  const privateItem = !engagement || ["lead", "closed"].includes(engagement.status);
  section.toggleAttribute("data-private", privateItem);
  element.setAttribute("uri", "hoard://drucker/deliverable/" + pathId(deliverable.id));
  element.setAttribute("lang", lang);
  element.setAttribute("limit", "6");
  element.setAttribute("private-label", t("family_private"));

  let slow;
  element.addEventListener("hoard-related-state", ({ detail: { state } }) => {
    clearTimeout(slow);
    if (!element.isConnected) return;
    const jump = $("#related-jump");
    const count = state === "ready" ? element.data?.items?.length : 0;
    if (jump) jump.textContent = t("related_short") + (count ? " (" + count + ")" : "");
    const note = element.shadowRoot?.querySelector(".note");
    if (state === "unavailable" && note) {
      note.textContent = t(element.data?.reason === "memory_unavailable" ? "family_stopped" : "family_error");
    }
    if (state === "loading") {
      slow = setTimeout(() => {
        if (!element.isConnected || element.state !== "loading") return;
        const live = element.shadowRoot?.querySelector(".live");
        if (live) live.textContent = t("family_slow");
      }, 2000);
    }
  });

  // Route related results through the same resolver and window-opening flow as links in prose.
  const links = hoardLinks.enhance(element, { lang, describe: false });
  const open = (event) => {
    if (event.button > 1 || event.altKey || event.shiftKey) return;
    const link = event.composedPath().find((node) => node instanceof HTMLAnchorElement && node.dataset.uri);
    if (!link) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const item = element.data?.items?.find((entry) => entry.uri === link.dataset.uri);
    link.setAttribute("data-hoard-uri", link.dataset.uri);
    if (item?.locator) link.setAttribute("data-hoard-locator", item.locator);
    links.open(link, { tab: event.ctrlKey || event.metaKey || event.button === 1 });
  };
  element.addEventListener("click", open, true);
  element.addEventListener("auxclick", open, true);
  section.replaceChildren(element);
}

// Requested against received: every acceptance criterion with what each reviewed version met.
function criteriaCard(d) {
  const last = d.versions.at(-1);
  const mark = (v, c) => (v.review ? (v.review.checked.includes(c.id) ? `<span class="chip ok">${esc(t("met"))}</span>` : `<span class="chip bad">${esc(t("unmet"))}</span>`) : `<span class="muted">—</span>`);
  const reviewed = d.versions.filter((v) => v.review || v === last);
  const table = d.criteria.length && d.versions.length ? `<div class="scroll"><table id="matrix" class="h-tabla"><thead><tr><th>${esc(t("criterion"))}</th>${reviewed.map((v) => `<th>v${v.n}</th>`).join("")}</tr></thead><tbody>
    ${d.criteria.map((c) => `<tr><td>${esc(c.text)}</td>${reviewed.map((v) => `<td>${mark(v, c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
    : `<ul class="criteria">${d.criteria.map((c) => `<li>${esc(c.text)}</li>`).join("") || `<li class="muted">${esc(t("no_criteria"))}</li>`}</ul>`;
  const back = last?.returned;
  const review = last ? `<form id="rv" class="sheet"><fieldset><legend>${esc(t("check_version"))} v${last.n}</legend>
      ${d.criteria.map((c) => `<label class="check"><input type="checkbox" name="met" value="${esc(c.id)}"${last.review?.checked.includes(c.id) ? " checked" : ""} /> ${esc(c.text)}</label>`).join("")}</fieldset>
      <label class="tall">${esc(t("note"))}<textarea name="note" rows="2">${esc(last.review?.note || "")}</textarea></label>
      <div class="bar"><button class="h-btn h-btn-1" value="accepted">${esc(t("accept_version"))}</button><button value="changes">${esc(t("ask_changes"))}</button>
      ${d.basis && last.review ? `<button type="button" id="give-back">${esc(t(back?.status === "done" ? "return_again" : "return_result"))}</button>` : ""}</div></form>
      ${back ? `<p class="small" role="status"><span class="chip ${back.status === "done" ? "ok" : "warn"}">${esc(t(back.status === "done" ? "returned" : "return_failed"))}</span> ${back.result ? linkedText(back.result.uri + (back.result.locator ? "#" + back.result.locator : "")) : esc(back.code || "")}</p>` : ""}` : "";
  const brief = `<details><summary>${esc(t("edit_brief"))}</summary><form id="brief" class="sheet"><label class="h-dato"><span>${esc(t("name"))}</span><input name="name" value="${esc(d.name)}" required /></label><label class="h-dato"><span>${esc(t("due_f"))}</span><input name="due" type="date" value="${esc(d.due || "")}" /></label>
    <label class="h-dato"><span>${esc(t("hours_f"))}</span><input name="hours" type="number" min="0" step="any" value="${d.hours ?? ""}" /></label><label class="tall">${esc(t("criteria_lines"))}<textarea name="criteria" rows="5">${esc(d.criteria.map((c) => c.text).join("\n"))}</textarea></label>
    <div class="bar"><button class="h-btn">${esc(t("save"))}</button><button type="button" class="h-btn h-btn-0 h-btn-x" id="del-del">${esc(t("delete"))}</button></div></form></details>`;
  return { table: `<h2 class="band" id="brief-title">${esc(t("requested"))}</h2>${table}`, review, brief };
}
function bindCriteria(d, last, draw) {
  $("#brief").onsubmit = guard(async (ev) => {
    ev.preventDefault();
    const f = ev.target;
    await draw(await api("/api/deliverables/" + pathId(d.id), "PATCH", { name: f.name.value, due: f.due.value || null, hours: f.hours.value === "" ? null : Number(f.hours.value), criteria: lines(f.criteria.value) }));
    toast(t("saved"));
  });
  $("#del-del").onclick = guard(async () => {
    if (!confirm(t("delete") + "?")) return;
    await api("/api/deliverables/" + pathId(d.id), "DELETE");
    ctx.deliverable = null;
    location.hash = "#/encargos/" + pathId(d.engagement_id);
  });
  const form = $("#rv");
  if (form) form.onsubmit = guard(async (ev) => {
    ev.preventDefault();
    await draw(await api(`/api/versions/${pathId(last.id)}/review`, "POST", { outcome: ev.submitter?.value || "accepted", checked: $$("[name=met]:checked", form).map((i) => i.value), note: form.note.value }));
    toast(t("saved"));
  });
  const back = $("#give-back");
  if (back) back.onclick = guard(async () => {
    back.disabled = true;
    try {
      const desk = await api(`/api/versions/${pathId(last.id)}/return`, "POST");
      await draw(desk);
      const sent = desk.versions.at(-1).returned;
      toast(t(sent.status === "done" ? "returned" : "return_failed"), sent.status !== "done");
    } finally { back.disabled = false; }
  });
}

async function reviewView(initial = null, revision = routeRevision) {
  const pick = await pickDeliverable(() => {
    if (ctx.deliverable) {
      location.hash = "#/revision/" + pathId(ctx.deliverable);
    } else {
      history.replaceState(null, "", "#/revision");
      reviewView().catch(fail);
    }
  });
  if (revision !== routeRevision) return false;
  frame({ title: esc(t("rev_title")), id: "deliverable-title", keys: `${pick.html}<span id="desk-keys"></span>`, body: `<div id="desk">${ctx.deliverable ? "" : `<div class="h-vacio"><b>${esc(t(ctx.engagement ? "no_deliverables" : "pick_first"))}</b></div>`}</div>`,
    details: ctx.deliverable ? `<div id="desk-side"></div><div id="related" tabindex="-1"></div>` : "" });
  pick.bind();
  if (!ctx.deliverable) return true;
  const desk = $("#desk");
  const draw = async (d) => {
    d = d || (await api("/api/deliverables/" + pathId(ctx.deliverable)));
    if (!desk.isConnected || revision !== routeRevision) return false;
    const vopts = d.versions.map((v) => `<option value="${v.id}">v${v.n}</option>`).join("");
    const latest = d.versions.at(-1);
    const parts = criteriaCard(d);
    $("#deliverable-title").textContent = d.name;
    $(".about", main).innerHTML = `${stateChip(d.state)} ${d.due ? esc(dateText(d.due)) : ""}`;
    $("#desk-keys").innerHTML = copyAddress("deliverable", d.id);
    $("#desk-side").innerHTML = `${parts.review}<div id="basis">${basisCard(d.basis)}</div>${parts.brief}<button class="h-btn h-btn-0 h-btn-s" type="button" id="related-jump" hidden>${esc(t("related_short"))}</button>`;
    desk.innerHTML = `${d.warnings.map((w) => `<div class="warnbox">${esc(w)}</div>`).join("")}${d.ready_to_deliver ? `<div class="okbox">${esc(t("ready_deliver"))}</div>` : ""}
    ${parts.table}
    <h2 class="band">${esc(t("versions_t"))}</h2><div class="scroll"><table class="h-tabla"><thead><tr><th>v</th><th>${esc(t("file_ref"))}</th><th>SHA-256</th><th>${esc(t("note"))}</th><th></th></tr></thead><tbody>
    ${d.versions.map((v) => `<tr tabindex="-1" data-version-id="${esc(v.id)}"><td>v${v.n}</td><td>${linkedText(v.file_ref.ref || (v.file_ref.atlas ? "hoard://atlas/file/" + (v.file_ref.atlas.id || v.file_ref.atlas) : ""))}</td><td class="muted" title="${esc(v.sha256 || "")}">${esc(shortHash(v.sha256))}</td><td>${linkedText(v.note)}</td>
      <td class="row-keys">${d.to_deliver === v.n ? `<span class="chip ok">${esc(t("to_deliver"))}</span>` : `<button class="h-btn h-btn-0 h-btn-s" data-deliver="${v.n}">${esc(t("mark_deliver"))}</button>`} <a class="h-btn h-btn-0 h-btn-s" href="#/paquete/${pathId(v.id)}">${esc(t("pkg_from"))}</a> ${copyAddress("version", v.id)}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">${esc(t("none"))}</td></tr>`}</tbody></table></div>
    <form id="av" class="foot-form bar"><label>${esc(t("file_ref"))}<input name="file_ref" required /></label><label>${esc(t("sha"))}<input name="sha256" /></label><label>${esc(t("note"))}<input name="note" /></label><button class="h-btn">${esc(t("add_version"))}</button></form>
    <h2 class="band">${esc(t("comments"))}</h2>
    ${d.comments.map((c) => `<div class="note-row"><p class="meta"><span class="chip ${c.status}">${esc(t("c_" + c.status))}</span> ${c.stale ? `<span class="chip stale">${esc(t("stale"))}</span>` : ""} <strong>v${c.version}</strong>
      ${c.anchor ? `<span class="chip">${esc(t("a_" + c.anchor.kind))}: ${esc(typeof c.anchor.value === "object" ? JSON.stringify(c.anchor.value) : c.anchor.value)}</span>` : ""} ${esc(c.author)}</p>
      <div>${linkedText(c.text)}</div><div class="muted small">${linkedText(c.note)}</div>
      <div class="bar">${c.status === "open" ? `<label>${esc(t("fixed_in"))}<select data-fx="${c.id}">${d.versions.filter((v) => v.n > c.version).map((v) => `<option value="${v.n}">v${v.n}</option>`).join("")}</select></label><button class="h-btn h-btn-s" data-fix="${c.id}">${esc(t("mark_fixed"))}</button><button class="h-btn h-btn-0 h-btn-s" data-wont="${c.id}">${esc(t("wont"))}</button>` : `<button class="h-btn h-btn-0 h-btn-s" data-reopen="${c.id}">${esc(t("reopen"))}</button>`}</div></div>`).join("") || `<p class="muted">${esc(t("none"))}</p>`}
    ${d.versions.length ? `<form id="ac" class="foot-form grid"><label>${esc(t("on_version"))}<select name="version_id">${vopts}</select></label><label>${esc(t("author"))}<input name="author" /></label>
      <label>${esc(t("anchor"))}<select name="anchor_kind"><option value="">${esc(t("a_none"))}</option>${["page", "region", "time", "object"].map((k) => `<option value="${k}">${esc(t("a_" + k))}</option>`).join("")}</select></label><label>${esc(t("anchor_value"))}<input name="anchor_value" placeholder="3, 12.5-18, B7" /></label>
      <label class="wide">${esc(t("text"))}<textarea name="text" required></textarea></label><div><button class="h-btn">${esc(t("add_comment"))}</button></div></form>` : ""}`;
    bindBasis(d.engagement_id);
    bindCriteria(d, latest, draw);
    $("#related-jump").onclick = () => focusAt($("#related"));
    const existing = $("#related hoard-related");
    if (!existing) addRelated(d, pick.engagement);
    else if (existing.data?.items?.length) $("#related-jump").textContent = t("related_short") + " (" + existing.data.items.length + ")";
    $("#av").onsubmit = guard(async (ev) => { ev.preventDefault(); const b = formBody(ev.target); await draw(await api(`/api/deliverables/${d.id}/versions`, "POST", b)); });
    $$("[data-deliver]").forEach((b) => (b.onclick = guard(async () => draw(await api(`/api/deliverables/${d.id}/deliver`, "POST", { version: Number(b.dataset.deliver) })))));
    const patch = (id, body) => api("/api/comments/" + id, "PATCH", body).then(draw);
    $$("[data-fix]").forEach((b) => (b.onclick = guard(async () => patch(b.dataset.fix, { status: "fixed", fixed_in: Number($(`[data-fx="${b.dataset.fix}"]`).value) }))));
    $$("[data-wont]").forEach((b) => (b.onclick = guard(async () => patch(b.dataset.wont, { status: "wontfix" }))));
    $$("[data-reopen]").forEach((b) => (b.onclick = guard(async () => patch(b.dataset.reopen, { status: "open" }))));
    const ac = $("#ac");
    if (ac) ac.onsubmit = guard(async (ev) => {
      ev.preventDefault();
      const f = ac, body = { text: f.text.value, author: f.author.value };
      const k = f.anchor_kind.value, raw = f.anchor_value.value.trim();
      if (k && raw) {
        let value = raw;
        if (k === "page" && /^\d+$/.test(raw)) value = Number(raw);
        if (k === "region") value = raw.split(",").map(Number);
        if (k === "time") { const [a, b] = raw.split("-").map(Number); value = { start: a, end: b ?? a }; }
        body.anchor = { kind: k, value };
      }
      await draw(await api(`/api/versions/${f.version_id.value}/comments`, "POST", body));
    });
    return true;
  };
  return await draw(initial);
}

// ---------- Paquete
async function packageView(chosen = null, revision = routeRevision) {
  const pick = await pickDeliverable(() => packageView().catch(fail));
  if (revision !== routeRevision) return;
  frame({ title: esc(t("pkg_title")), keys: `${pick.html}<button type="button" id="vf" disabled>${esc(t("verify"))}</button><button class="h-btn h-btn-1" id="bd" form="pf" disabled>${esc(t("build"))}</button>`,
    body: `<div id="pk"><div class="h-vacio"><b>${esc(t(ctx.engagement ? "no_deliverables" : "pick_first"))}</b></div></div>`, details: `<h2>${esc(t("checks"))}</h2><div id="res"><p class="muted small">${esc(t("not_checked"))}</p></div>` });
  pick.bind();
  const d = pick.engagement?.deliverables.find((x) => x.id === ctx.deliverable);
  if (!d) return;
  $("#pk").innerHTML = `<form id="pf" class="texts two"><label class="wide">${esc(t("version"))}<select name="version">${d.versions.map((v) => `<option value="${v.n}"${v.n === (chosen || d.to_deliver || d.latest) ? " selected" : ""}>v${v.n}</option>`).join("")}</select></label>
    <label>${esc(t("editable"))}<textarea rows="5" name="editable"></textarea></label><label>${esc(t("exports"))}<textarea rows="5" name="exports"></textarea><span class="muted small">${esc(t("pkg_atlas_hint"))}</span></label>
    <label>${esc(t("examples"))}<textarea rows="5" name="examples"></textarea></label><label>${esc(t("sources"))}<textarea rows="5" name="sources"></textarea></label>
    <label>${esc(t("instructions"))}<textarea rows="5" name="instructions"></textarea></label><label>${esc(t("limitations"))}<textarea rows="5" name="limitations"></textarea></label></form>`;
  $("#vf").disabled = $("#bd").disabled = !d.versions.length;
  if (!d.versions.length) toast(t("no_ver"));
  const spec = () => {
    const f = $("#pf"), s = { instructions: f.instructions.value, limitations: lines(f.limitations.value) };
    if (lines(f.editable.value).length) s.editable_files = lines(f.editable.value);
    s.exports = lines(f.exports.value); s.examples = lines(f.examples.value);
    s.data_sources = lines(f.sources.value).map((l) => { const [name, ok = ""] = l.split("|").map((x) => x.trim()); return { name, authorised: /^(si|sí|yes|true|1)$/i.test(ok) }; });
    return { version: Number(f.version.value), spec: s };
  };
  const show = (r, built) => {
    $("#res").innerHTML = `<div class="${r.ready ? "okbox" : "errbox"}"><strong>${esc(r.ready ? t("pkg_ready") : t("pkg_failed"))}</strong>
      ${built && r.zip_path ? ` <a href="/api/packages/${r.id}/zip">${esc(t("download_zip"))}</a>` : ""}</div>
      <ul class="checks">${r.checks.map((c) => `<li class="${c.ok ? "ok" : "bad"}">${esc(c.label)}<span class="muted small">${esc(c.detail)}</span></li>`).join("")}</ul>`;
  };
  $("#vf").onclick = guard(async () => show(await api(`/api/deliverables/${d.id}/package/verify`, "POST", spec()), false));
  $("#pf").onsubmit = guard(async (ev) => { ev.preventDefault(); show(await api(`/api/deliverables/${d.id}/package`, "POST", spec()), true); });
}

document.addEventListener("hoard-proposal-applied", () => route());
document.addEventListener("hoard-proposal-select", ({ detail }) => {
  const [section] = (detail?.change?.path || "").split("/");
  if (section in KINDS || section === "deliverables") $(`[data-tab="${section}"]`)?.click();
});
const command = (id, es, en, run, extra = {}) => ({ id, title: { es, en }, run, ...extra });
const goto = (hash) => () => { location.hash = hash; };
window.hoardGestures = Object.assign(window.hoardGestures || {}, {
  ctrlK: true,
  actions: (things) => {
    const own = things.length === 1 && things[0].app === "drucker" ? things[0] : null;
    const about = own?.kind === "engagement" ? own.id : ctx.engagement;
    const from = (page) => () => { ctx.engagement = about; location.hash = "#/" + page; };
    return [
      ...(about ? [command("cmp", "Comparar una petición nueva con lo acordado", "Compare a new request with what was agreed", from("comparar"), { icon: "chart" }), command("prop", "Redactar la propuesta", "Draft the proposal", from("propuesta"), { icon: "document" })] : []),
      ...(own?.kind === "deliverable" ? [command("review", "Revisar este entregable", "Review this deliverable", goto("#/revision/" + pathId(own.id)), { icon: "ok" })] : []),
      command("tray", "Ver lo que hay por atender", "See what needs attention", goto("#/encargos"), { icon: "deadline", keywords: "pendiente tray" }),
      command("new", "Abrir un encargo nuevo", "Open a new engagement", () => { ctx.engagement = null; location.hash = "#/encargos"; setTimeout(() => { if (matchMedia("(max-width: 760px)").matches) panel("inspector"); $("#new input")?.focus(); }, 400); }, { icon: "plus" }),
    ];
  },
  open: (thing) => { const page = { engagement: "encargos", deliverable: "revision", item: "item", version: "version" }[thing.kind]; if (thing.app !== "drucker" || !page) return false; location.hash = `#/${page}/${pathId(thing.id)}`; },
});

// The family copilot reads what is on screen, never a DOM guess.
window.hoardCopilot = {
  context: async () => ({
    active_objects: [ctx.engagement && { object_id: ctx.engagement, kind: "engagement" }, ctx.deliverable && { object_id: ctx.deliverable, kind: "deliverable" }].filter(Boolean),
    editor: { kind: "engagement_office", page: ctx.page, tab },
  }),
  onTurnEnd: () => route(),
};
route();
