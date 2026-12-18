// Operatsiyalar jurnali (CEO): har bir biznes amali — qachon, kim, qayerda; serverga yuborildimi, Telegramga ketdimi.
import { $, $$, api, daysAgo, dt, errorBox, esc, icon, locName, modal, money, skeleton, som, state, today } from "../core.js";

let root, f = { d1: null, d2: null, kind: "", status: "", q: "" };
const GROUPS = [["", "Barcha operatsiyalar"], ["sale.", "Sotuv, bekor, qaytarish"], ["debt.", "Qarz to'lovlari"], ["stock.", "Kirim, chiqim, ko'chirish"],
  ["production.", "Ishlab chiqarish"], ["product.", "Tovar va narx"], ["expense.", "Xarajatlar"]];
const SYNC = { sent: ["ok", "serverda"], queued: ["warn", "navbatda"], received: ["ok", "kompyuterdan keldi"], server: ["info", "serverda yaratilgan"], from_server: ["info", "serverdan keldi"] };
const TG = { sent: ["ok", "yuborildi"], queued: ["warn", "navbatda"], error: ["bad", "xato"], server: ["", "server yuboradi"], pc: ["", "kompyuter yuboradi"] };
const b = (m, k) => { const [c, t] = m[k] || ["", k]; return `<span class="badge ${c}">${t}</span>`; };

export default {
  async render(el) {
    root = el;
    f.d1 = f.d1 || daysAgo(6); f.d2 = f.d2 || today();
    el.innerHTML = `<div id="q"></div><div class="card"><div class="card-h" style="flex-wrap:wrap">
        <input class="input" type="date" id="d1" style="width:auto" value="${f.d1}"><span class="muted">—</span><input class="input" type="date" id="d2" style="width:auto" value="${f.d2}">
        <select class="input" id="k" style="width:auto">${GROUPS.map(([k, n]) => `<option value="${k}" ${f.kind === k ? "selected" : ""}>${n}</option>`).join("")}</select>
        <select class="input" id="st" style="width:auto"><option value="">Har qanday holat</option><option value="queued" ${f.status === "queued" ? "selected" : ""}>Navbatda (yuborilmagan)</option>
          <option value="tg_error" ${f.status === "tg_error" ? "selected" : ""}>Telegram xatosi</option></select>
        <span class="sp"></span><div class="input-wrap" style="width:200px">${icon("search")}<input class="input" id="s" placeholder="Qidirish yoki event ID" value="${esc(f.q)}"></div></div>
      <div class="table-wrap" id="list">${skeleton(2)}</div></div>`;
    $("#d1", el).onchange = (e) => { f.d1 = e.target.value; load(); };
    $("#d2", el).onchange = (e) => { f.d2 = e.target.value; load(); };
    $("#k", el).onchange = (e) => { f.kind = e.target.value; load(); };
    $("#st", el).onchange = (e) => { f.status = e.target.value; load(); };
    $("#s", el).onkeydown = (e) => { if (e.key === "Enter") { f.q = e.target.value.trim(); load(); } };
    await load();
  },
};

async function load() {
  const box = $("#list", root);
  let r;
  try {
    r = await api("/api/events?" + new URLSearchParams({ date_from: f.d1, date_to: f.d2, kind: f.kind, status: f.status, q: f.q, location: "" }));
  } catch (e) { box.innerHTML = errorBox(e); return; }
  const Q = r.queue;
  $("#q", root).innerHTML = Q ? `<div class="grid g4 mb" style="margin-bottom:14px">
      <div class="card stat"><div class="lbl">${icon("refresh")} Server bilan sinxron</div><div class="val sm">${Q.connected ? (Q.sync_error ? '<span style="color:var(--bad)">xato</span>' : "ulangan") : '<span style="color:var(--bad)">ulanmagan</span>'}</div>
        <div class="sub">${Q.last_sync_ok ? "oxirgi: " + dt(Q.last_sync_ok) : "hali sinxron bo'lmagan"}${Q.sync_error ? `<br><span style="color:var(--bad)">${esc(Q.sync_error)}</span>` : ""}</div></div>
      <div class="card stat"><div class="lbl">Serverga yuborilmagan</div><div class="val sm" style="color:${Q.sync_pending ? "var(--warn)" : "var(--ok)"}">${Q.sync_pending} ta</div><div class="sub">internet kelganda o'zi ketadi</div></div>
      <div class="card stat"><div class="lbl">Telegram navbati</div><div class="val sm" style="color:${Q.tg_pending ? "var(--warn)" : "var(--ok)"}">${Q.tg_pending} ta</div><div class="sub">${Q.tg_error ? `<span style="color:var(--bad)">${esc(Q.tg_error)}</span>` : "xato yo'q"}</div></div>
      <div class="card stat"><div class="lbl">Solishtirish (server bilan)</div><div class="val sm">${Q.reconciled_at ? dt(Q.reconciled_at) : "—"}</div>
        <div class="sub">${Q.reconcile ? `${Q.reconcile.checked} ta tekshirildi · qayta yuborildi ${Q.reconcile.resent}` : "soatiga bir marta"} · qurilma ${esc(Q.device_id || "")}</div></div></div>` : "";
  if (!r.items.length) { box.innerHTML = `<div class="empty">${icon("history")}Bu davrda operatsiya yo'q</div>`; return; }
  box.innerHTML = `<table class="t"><thead><tr><th>Vaqt</th><th>Operatsiya</th><th class="hide-m">Joy</th><th class="num">Summa</th><th class="hide-m">Kim</th>
      <th>Sinxron</th><th>Telegram</th></tr></thead><tbody>
    ${r.items.map((e) => `<tr class="click" data-id="${e.id}"><td style="white-space:nowrap">${dt(e.created_at)}</td>
      <td><b>${esc(e.title)}</b><div class="faint" style="font-size:.78rem">${esc(e.kind_name)}</div></td>
      <td class="hide-m"><span class="badge loc-${e.location}">${locName(e.location)}</span></td><td class="num">${e.amount ? money(e.amount) : ""}</td>
      <td class="hide-m faint">${esc(e.user)}</td><td>${b(SYNC, e.sync)}</td><td>${b(TG, e.tg)}</td></tr>`).join("")}</tbody></table>`;
  $$("tr[data-id]", box).forEach((tr) => (tr.onclick = () => openEvent(Number(tr.dataset.id))));
}

async function openEvent(id) {
  const e = await api("/api/events/" + id);
  const body = `<div class="stack">
    <dl class="kv"><dt>Event ID</dt><dd style="font-family:monospace;font-size:.85rem">${esc(e.uid)}</dd><dt>Turi</dt><dd>${esc(e.kind)} — ${esc(e.kind_name)}</dd>
      <dt>Vaqt</dt><dd>${dt(e.created_at)}</dd><dt>Joy</dt><dd>${locName(e.location)}</dd><dt>Kim</dt><dd>${esc(e.user || "—")}</dd>
      <dt>Qurilma</dt><dd>${esc(e.device || "—")}</dd>${e.amount ? `<dt>Summa</dt><dd>${som(e.amount)}</dd>` : ""}
      <dt>Sinxron</dt><dd>${b(SYNC, e.sync)}</dd><dt>Telegram</dt><dd>${b(TG, e.tg)}${e.tg_at ? " " + dt(e.tg_at) : ""}${e.tg_error ? `<div style="color:var(--bad)">${esc(e.tg_error)} (urinish: ${e.tg_tries})</div>` : ""}</dd></dl>
    <details open><summary class="muted" style="cursor:pointer">Operatsiya ma'lumotlari (JSON)</summary>
      <pre style="white-space:pre-wrap;font-size:.8rem;background:var(--bg-2, #f6f4f1);padding:10px;border-radius:8px;max-height:50vh;overflow:auto">${esc(JSON.stringify(e.data, null, 2))}</pre></details></div>`;
  const m = modal({ title: e.title, body, size: "wide", foot: `<button class="btn" data-c>Yopish</button>` });
  $("[data-c]", m.el).onclick = m.close;
}
