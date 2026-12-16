// Xarajatlar: xodimga avans / oylik, oylikdan ushlab qolish, boshqa xarajatlar (ijara, svet, transport ...)
import { $, $$, api, daysAgo, dt, esc, fail, formData, h, icon, isAdmin, locName, modal, money, moneyInput, parseNum, som, state, toast, today, confirmBox } from "../core.js";

const KINDS = [
  ["advance", "Avans", "oylikdan bir qism berildi"],
  ["salary", "Oylik", "oylik to'liq berildi"],
  ["deduct", "Ushlab qolish", "oylikdan ushlab qolindi (kamomad, jarima, qarz)"],
  ["other", "Boshqa xarajat", "ijara, svet, transport ..."],
];
const BADGE = { advance: "warn", salary: "info", deduct: "bad", other: "" };
let root, last = null;

export default {
  async render(el, { actions }) {
    root = el;
    actions.innerHTML = `<button class="btn primary" id="add">${icon("plus")} Xarajat: ${locName(state.loc)}</button>`;
    $("#add", actions).onclick = () => addDialog();
    el.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
        <input class="input" type="date" id="d1" style="width:auto" value="${monthStart()}"><span class="muted">—</span>
        <input class="input" type="date" id="d2" style="width:auto" value="${today()}">
        <div class="seg" id="qd"><button data-q="t">Bugun</button><button data-q="m" class="on">Shu oy</button><button data-q="pm">O'tgan oy</button><button data-q="30">30 kun</button></div>
        <select class="input" id="k" style="width:auto"><option value="">Barcha turlar</option>${KINDS.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
      </div>
      <div class="grid g4" id="tot" style="padding:14px 18px"></div>
      <div id="wk"></div>
      <div class="table-wrap" id="list"></div></div>`;
    $$("#qd button", el).forEach((b) => (b.onclick = () => {
      const q = b.dataset.q, d = new Date();
      if (q === "t") { $("#d1", el).value = today(); $("#d2", el).value = today(); }
      if (q === "m") { $("#d1", el).value = monthStart(); $("#d2", el).value = today(); }
      if (q === "30") { $("#d1", el).value = daysAgo(29); $("#d2", el).value = today(); }
      if (q === "pm") {
        const a = new Date(d.getFullYear(), d.getMonth() - 1, 1), z = new Date(d.getFullYear(), d.getMonth(), 0);
        $("#d1", el).value = a.toLocaleDateString("sv-SE"); $("#d2", el).value = z.toLocaleDateString("sv-SE");
      }
      $$("#qd button", el).forEach((x) => x.classList.toggle("on", x === b));
      load();
    }));
    ["#d1", "#d2", "#k"].forEach((s) => ($(s, el).onchange = load));
    await load();
  },
};

function monthStart() { const d = new Date(); return new Date(d.getFullYear(), d.getMonth(), 1).toLocaleDateString("sv-SE"); }

async function load() {
  const p = new URLSearchParams({ date_from: $("#d1", root).value, date_to: $("#d2", root).value, kind: $("#k", root).value, location: state.loc });
  try { last = await api("/api/expenses?" + p); } catch (e) { $("#list", root).innerHTML = `<div class="empty">${icon("alert")}${esc(e.message)}</div>`; return; }
  const r = last, b = r.by_kind;
  $("#tot", root).innerHTML = `<div class="stat card"><div class="lbl">${icon("wallet")} Kassadan chiqdi</div><div class="val" style="color:var(--bad)">${som(r.cash_out)}</div><div class="sub">${r.items.length} ta yozuv</div></div>
    <div class="stat card"><div class="lbl">Avans + oylik</div><div class="val">${som(b.advance + b.salary)}</div><div class="sub">avans ${money(b.advance)} · oylik ${money(b.salary)}</div></div>
    <div class="stat card"><div class="lbl">Ushlab qolindi</div><div class="val">${som(b.deduct)}</div><div class="sub">kassaga ta'sir qilmaydi</div></div>
    <div class="stat card"><div class="lbl">Boshqa xarajatlar</div><div class="val">${som(b.other)}</div></div>`;
  $("#wk", root).innerHTML = r.workers.length ? `<div style="padding:0 18px 12px"><div class="muted" style="margin-bottom:6px"><b>Xodimlar bo'yicha</b> (tanlangan davr)</div>
    <div class="table-wrap"><table class="t"><thead><tr><th>Xodim</th><th class="num">Avans</th><th class="num">Oylik</th><th class="num">Ushlab qolindi</th><th class="num">Jami qo'liga</th></tr></thead><tbody>
    ${r.workers.map((w) => `<tr><td><b>${esc(w.worker)}</b></td><td class="num">${money(w.advance)}</td><td class="num">${money(w.salary)}</td><td class="num">${w.deduct ? money(w.deduct) : ""}</td><td class="num"><b>${money(w.advance + w.salary)}</b></td></tr>`).join("")}
    </tbody></table></div></div>` : "";
  $("#list", root).innerHTML = r.items.length ? `<table class="t"><thead><tr><th>Sana</th><th>Turi</th><th>Kimga / nimaga</th><th class="num">Summa</th><th class="hide-m">Izoh</th><th class="hide-m">Kiritdi</th><th></th></tr></thead><tbody>
    ${r.items.map((e) => `<tr><td>${dt(e.created_at)}</td><td><span class="badge ${BADGE[e.kind] || ""}">${esc(e.kind_text)}</span>${e.location === "sklad" ? ' <span class="badge loc-sklad">Sklad</span>' : ""}</td>
      <td><b>${esc(e.worker || e.category || "—")}</b></td><td class="num"><b>${e.kind === "deduct" ? "−" : ""}${money(e.amount)}</b></td>
      <td class="hide-m muted">${esc(e.note)}</td><td class="hide-m faint">${esc(e.user)}</td>
      <td>${canDel(e) ? `<button class="btn ghost sm icon" data-del="${e.id}" title="O'chirish">${icon("trash")}</button>` : ""}</td></tr>`).join("")}</tbody></table>`
    : `<div class="empty">${icon("wallet")}Bu davrda xarajat yo'q</div>`;
  $$("[data-del]", root).forEach((btn) => (btn.onclick = async () => {
    if (!(await confirmBox("Bu yozuv o'chirilsinmi?", { ok: "O'chirish", danger: true }))) return;
    try { await api("/api/expenses/" + btn.dataset.del, { method: "DELETE" }); toast("O'chirildi", "ok"); load(); } catch (e) { fail(e); }
  }));
}

function canDel(e) {
  if (state.readOnly) return false;
  if (isAdmin()) return true;
  return e.user_id === state.user.id && Date.now() - new Date(e.created_at).getTime() < 24 * 3600 * 1000;
}

function addDialog() {
  const names = last ? last.names : [], cats = last ? last.categories : [];
  const body = h(`<form class="stack">
    <div class="seg scroll" id="kd">${KINDS.map(([k, n], i) => `<button type="button" data-k="${k}" class="${i ? "" : "on"}">${n}</button>`).join("")}</div>
    <div class="muted" id="kh">${KINDS[0][2]}</div>
    <div class="field" id="fw"><label>Xodim</label><input class="input" name="worker" list="wl" autocomplete="off" placeholder="Ismi"><datalist id="wl">${names.map((n) => `<option value="${esc(n)}">`).join("")}</datalist></div>
    <div class="field hidden" id="fc"><label>Nimaga</label><input class="input" name="category" list="cl" autocomplete="off" placeholder="Masalan: Ijara"><datalist id="cl">${cats.map((n) => `<option value="${esc(n)}">`).join("")}</datalist></div>
    <div class="field"><label>Summa (so'm)</label><input class="input big" name="amount" data-money required></div>
    <div class="field"><label>Izoh</label><input class="input" name="note" placeholder="ixtiyoriy"></div>
    <div class="muted">Joy: <span class="badge loc-${state.loc}">${locName(state.loc)}</span></div></form>`);
  let kind = "advance";
  const m = modal({ title: "Xarajat kiritish", body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>Saqlash</button>` });
  moneyInput(body.amount);
  $$("#kd button", body).forEach((b) => (b.onclick = () => {
    kind = b.dataset.k;
    $$("#kd button", body).forEach((x) => x.classList.toggle("on", x === b));
    $("#kh", body).textContent = KINDS.find((x) => x[0] === kind)[2];
    $("#fw", body).classList.toggle("hidden", kind === "other");
    $("#fc", body).classList.toggle("hidden", kind !== "other");
    (kind === "other" ? body.category : body.worker).focus();
  }));
  const ok = async () => {
    const d = formData(body);
    try {
      await api("/api/expenses", { method: "POST", body: { kind, worker: d.worker, category: d.category, amount: parseNum(body.amount.value), note: d.note, location: state.loc } });
      m.close(); toast("Saqlandi", "ok"); load();
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
  setTimeout(() => body.worker.focus(), 50);
}
