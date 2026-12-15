import { $, $$, api, canEdit, locName, state, confirmBox, daysAgo, dt, esc, fail, h, icon, isAdmin, modal, money, promptBox, qty, som, today, toast } from "../core.js";
import { printLabels, printReceipt } from "../print.js";
import { openCustomer } from "./customers.js";

let root;

export default {
  async render(el) {
    root = el;
    el.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
        <input class="input" type="date" id="d1" style="width:auto" value="${today()}"><span class="muted">—</span>
        <input class="input" type="date" id="d2" style="width:auto" value="${today()}">
        <div class="seg" id="qd"><button data-d="0" class="on">Bugun</button><button data-d="1">Kecha</button><button data-d="7">7 kun</button><button data-d="30">30 kun</button></div>
        <select class="input" id="st" style="width:auto"><option value="">Hammasi</option><option value="debt">Qarzli</option><option value="void">Bekor qilingan</option></select>
        <span class="sp"></span><div class="input-wrap" style="width:180px">${icon("search")}<input class="input" id="q" placeholder="Chek №"></div></div>
      <div class="grid g4" id="tot" style="padding:14px 18px"></div>
      <div class="table-wrap" id="list"></div></div>`;
    $$("#qd button", el).forEach((b) => (b.onclick = () => {
      const d = Number(b.dataset.d);
      $("#d1", el).value = daysAgo(d === 1 ? 1 : d ? d - 1 : 0); $("#d2", el).value = d === 1 ? daysAgo(1) : today();
      $$("#qd button", el).forEach((x) => x.classList.toggle("on", x === b));
      load();
    }));
    ["#d1", "#d2", "#st"].forEach((s) => ($(s, el).onchange = load));
    $("#q", el).onkeydown = (e) => { if (e.key === "Enter") load(); };
    await load();
  },
};

async function load() {
  const st = $("#st", root).value;
  const p = new URLSearchParams({ date_from: $("#d1", root).value, date_to: $("#d2", root).value, q: $("#q", root).value.trim() });
  if (st === "debt") p.set("only_debt", "true");
  if (st === "void") p.set("status", "void");
  p.set("location", state.loc);
  const r = await api("/api/sales?" + p);
  const t = r.totals;
  $("#tot", root).innerHTML = `<div class="stat card"><div class="lbl">Savdo · ${t.count} chek</div><div class="val">${som(t.total)}</div></div>
    <div class="stat card"><div class="lbl">${icon("cash")} Naqd</div><div class="val">${som(t.cash)}</div></div>
    <div class="stat card"><div class="lbl">${icon("card")} Karta</div><div class="val">${som(t.card)}</div></div>
    <div class="stat card"><div class="lbl">${icon("debt")} Qarzga</div><div class="val" style="color:var(--bad)">${som(t.debt)}</div></div>`;
  const box = $("#list", root);
  if (!r.items.length) { box.innerHTML = `<div class="empty">${icon("receipt")}Bu davrda sotuv yo'q</div>`; return; }
  box.innerHTML = `<table class="t"><thead><tr><th>Chek</th><th>Vaqt</th><th class="hide-m">Tovarlar</th><th class="hide-m">Xaridor</th>
    <th class="num">Jami</th><th class="num hide-m">Naqd</th><th class="num hide-m">Karta</th><th class="num">Qarz</th><th class="hide-m">Sotuvchi</th></tr></thead><tbody>
    ${r.items.map((s) => `<tr class="click ${s.status === "void" ? "void" : ""}" data-id="${s.id}"><td style="white-space:nowrap"><b>№ ${esc(s.no)}</b>${s.location === "sklad" ? ' <span class="badge loc-sklad">Sklad</span>' : ""}</td><td>${dt(s.created_at)}</td>
      <td class="hide-m muted" style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(s.items_text)}</td>
      <td class="hide-m">${s.customer ? (s.customer_kind === "person" ? "👤 " : "🏢 ") + esc(s.customer) : ""}</td><td class="num"><b>${money(s.total)}</b></td><td class="num hide-m">${s.paid_cash ? money(s.paid_cash) : ""}</td>
      <td class="num hide-m">${s.paid_card ? money(s.paid_card) : ""}</td><td class="num">${s.debt ? `<span class="badge bad">${money(s.debt)}</span>` : ""}</td>
      <td class="hide-m faint">${esc(s.user)}</td></tr>`).join("")}</tbody></table>`;
  $$("tr[data-id]", box).forEach((tr) => (tr.onclick = () => openSale(Number(tr.dataset.id))));
}

export async function openSale(id) {
  const s = await api(`/api/sales/${id}`);
  const body = h(`<div class="stack">
    <div class="row"><span class="muted">${dt(s.created_at)} · ${esc(s.user)}</span>${s.status === "void" ? `<span class="badge bad">Bekor qilingan ${dt(s.voided_at)}</span>` : ""}
      ${s.customer ? `<a href="javascript:void 0" id="cu" class="badge pri">${icon("users")} ${esc(s.customer)}</a>` : ""}</div>
    <table class="t"><thead><tr><th>Tovar</th><th class="num">Miqdor</th><th class="num">Narx</th><th class="num">Summa</th></tr></thead><tbody>
      ${s.items.map((i) => `<tr><td>${esc(i.name)}</td><td class="num">${qty(i.qty, i.unit)}</td><td class="num">${money(i.price)}</td><td class="num"><b>${money(i.total)}</b></td></tr>`).join("")}</tbody></table>
    <dl class="kv" style="max-width:360px;margin-left:auto">
      ${s.discount ? `<dt>Jami</dt><dd>${money(s.subtotal)}</dd><dt>Chegirma</dt><dd>−${money(s.discount)}</dd>` : ""}
      <dt><b>To'lov</b></dt><dd style="font-size:1.2rem">${som(s.total)}</dd>
      <dt>Naqd</dt><dd>${money(s.paid_cash)}</dd><dt>Karta</dt><dd>${money(s.paid_card)}</dd>
      <dt>Qarzga</dt><dd style="color:var(--bad)">${money(s.debt)}</dd>
      ${s.customer ? `<dt>Xaridorning umumiy qarzi</dt><dd>${money(s.customer_debt)}</dd>` : ""}</dl>
    ${s.note ? `<div class="muted">Izoh: ${esc(s.note)}</div>` : ""}</div>`);
  const m = modal({ title: `Chek № ${s.no} · ${locName(s.location)}`, body, size: "wide",
    foot: `${canEdit() && s.status === "done" ? `<button class="btn danger" data-v>${icon("ban")} Bekor qilish</button><span class="sp"></span>` : ""}
      <button class="btn w" data-l>${icon("barcode")} Yorliqlar</button><button class="btn primary w" data-p>${icon("printer")} Chekni chop etish</button>` });
  $("[data-p]", m.el).onclick = () => printReceipt(id).then(() => toast("Chop etildi", "ok")).catch(fail);
  $("[data-l]", m.el).onclick = () => printLabels(s.items.filter((i) => i.product_id).map((i) => ({ product_id: i.product_id, qty: i.qty, copies: 1 }))).then(() => toast("Yorliqlar chop etildi", "ok")).catch(fail);
  if ($("#cu", body)) $("#cu", body).onclick = () => { m.close(); openCustomer(s.customer_id); };
  const v = $("[data-v]", m.el);
  if (v) v.onclick = async () => {
    if (!(await confirmBox(`Chek № ${s.no} bekor qilinsinmi? Tovar omborga qaytadi${s.debt ? ", qarz yozuvi ham bekor bo'ladi" : ""}.`, { danger: true, ok: "Bekor qilish" }))) return;
    const reason = (await promptBox("Sababi (ixtiyoriy)", "")) || "";
    try { await api(`/api/sales/${s.id}/void`, { method: "POST", body: { reason } }); m.close(); toast("Chek bekor qilindi", "ok"); if (root?.isConnected) load(); } catch (e) { fail(e); }
  };
}
