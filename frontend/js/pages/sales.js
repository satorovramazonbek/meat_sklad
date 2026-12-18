import { $, $$, api, canEdit, locName, state, confirmBox, daysAgo, dt, esc, fail, h, icon, isAdmin, modal, money, promptBox, qty, som, today, toast } from "../core.js";
import { printLabels, printReceipt } from "../print.js";
import { openCustomer } from "./customers.js";

let root, timer;
const PAY = [["", "Barcha to'lovlar"], ["cash", "Naqd"], ["card", "Karta"], ["transfer", "Bank o'tkazmasi"], ["other", "Boshqa (Click, Payme)"],
  ["debt", "Qarzga"], ["mixed", "Aralash to'lov"]];
const payParts = (s) => [["Naqd", s.paid_cash, "ok"], ["Karta", s.paid_card, "info"], ["O'tkazma", s.paid_transfer, "info"],
  ["Boshqa", s.paid_other, "info"], ["Qarz", s.debt, "bad"]].filter((x) => x[1]);

export default {
  async render(el) {
    root = el;
    el.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
        <input class="input" type="date" id="d1" style="width:auto" value="${today()}"><span class="muted">—</span>
        <input class="input" type="date" id="d2" style="width:auto" value="${today()}">
        <div class="seg" id="qd"><button data-d="0" class="on">Bugun</button><button data-d="1">Kecha</button><button data-d="7">7 kun</button><button data-d="30">30 kun</button></div>
        <select class="input" id="st" style="width:auto"><option value="">Barcha cheklar</option><option value="done">Bajarilgan</option><option value="void">Bekor qilingan / qaytarilgan</option></select>
        <select class="input" id="pay" style="width:auto">${PAY.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
        <select class="input" id="usr" style="width:auto"><option value="">Barcha kassirlar</option></select>
        <select class="input" id="prd" style="width:auto;max-width:200px"><option value="">Barcha mahsulotlar</option></select>
        <span class="sp"></span><div class="input-wrap" style="width:150px">${icon("search")}<input class="input" id="q" placeholder="Chek №"></div></div>
      <div class="grid g4" id="tot" style="padding:14px 18px"></div>
      <div class="table-wrap" id="list"></div></div>`;
    $$("#qd button", el).forEach((b) => (b.onclick = () => {
      const d = Number(b.dataset.d);
      $("#d1", el).value = daysAgo(d === 1 ? 1 : d ? d - 1 : 0); $("#d2", el).value = d === 1 ? daysAgo(1) : today();
      $$("#qd button", el).forEach((x) => x.classList.toggle("on", x === b));
      load();
    }));
    ["#d1", "#d2", "#st", "#pay", "#usr", "#prd"].forEach((s) => ($(s, el).onchange = load));
    $("#q", el).onkeydown = (e) => { if (e.key === "Enter") load(); };
    api("/api/products?all=true").then((ps) => {
      $("#prd", el).insertAdjacentHTML("beforeend", ps.map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join(""));
    }).catch(() => {});
    await load();
    // real vaqt: kompyuterdan yangi sotuvlar sinxron bo'lishi bilan ro'yxat yangilanadi
    clearInterval(timer);
    timer = setInterval(() => {
      if (!root?.isConnected) return clearInterval(timer);
      if (!document.hidden && !document.querySelector(".overlay") && $("#d2", root).value >= today()) load().catch(() => {});
    }, 30000);
  },
};

async function load() {
  const p = new URLSearchParams({ date_from: $("#d1", root).value, date_to: $("#d2", root).value, q: $("#q", root).value.trim(),
    status: $("#st", root).value, pay: $("#pay", root).value, user_id: $("#usr", root).value, product_id: $("#prd", root).value, location: state.loc });
  for (const [k, v] of [...p]) if (!v) p.delete(k);
  const r = await api("/api/sales?" + p);
  const t = r.totals, us = $("#usr", root);
  if (us.options.length === 1) us.insertAdjacentHTML("beforeend", r.cashiers.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join(""));
  const xo = t.transfer + t.other;
  $("#tot", root).innerHTML = `<div class="stat card"><div class="lbl">Tushum · ${t.count} chek</div><div class="val">${som(t.total)}</div>${t.discount ? `<div class="sub">chegirma ${money(t.discount)}</div>` : ""}</div>
    <div class="stat card"><div class="lbl">${icon("cash")} Naqd</div><div class="val">${som(t.cash)}</div>${t.debt_paid_by.cash ? `<div class="sub">+ qarzdan ${money(t.debt_paid_by.cash)}</div>` : ""}</div>
    <div class="stat card"><div class="lbl">${icon("card")} Karta</div><div class="val">${som(t.card)}</div>${t.debt_paid_by.card ? `<div class="sub">+ qarzdan ${money(t.debt_paid_by.card)}</div>` : ""}</div>
    <div class="stat card"><div class="lbl">${icon("wallet")} O'tkazma va boshqa</div><div class="val">${som(xo)}</div><div class="sub">o'tkazma ${money(t.transfer)} · boshqa ${money(t.other)}</div></div>
    <div class="stat card"><div class="lbl">${icon("debt")} Qarzga sotildi</div><div class="val" style="color:var(--bad)">${som(t.debt)}</div></div>
    <div class="stat card"><div class="lbl">${icon("check")} Qaytarilgan qarz</div><div class="val" style="color:var(--ok)">${som(t.debt_paid)}</div><div class="sub">shu davrda</div></div>
    <div class="stat card"><div class="lbl">${icon("alert")} Jami qarzdorlik</div><div class="val" style="color:var(--bad)">${som(t.total_debt)}</div><div class="sub">hozirgi holat</div></div>
    <div class="stat card"><div class="lbl">${icon("ban")} Bekor / qaytarilgan</div><div class="val">${t.void_count} · ${t.returns_count}</div><div class="sub">bekor ${money(t.void_total)} · qaytdi ${money(t.returns)}</div></div>`;
  const box = $("#list", root);
  if (!r.items.length) { box.innerHTML = `<div class="empty">${icon("receipt")}Bu davrda sotuv yo'q</div>`; return; }
  box.innerHTML = `<table class="t"><thead><tr><th>Chek</th><th>Vaqt</th><th class="hide-m">Tovarlar</th><th class="hide-m">Xaridor</th>
    <th class="num">Jami</th><th class="hide-m">To'lov</th><th class="num">Qarz</th><th class="hide-m">Kassir</th></tr></thead><tbody>
    ${r.items.map((s) => `<tr class="click ${s.status === "void" ? "void" : ""}" data-id="${s.id}"><td style="white-space:nowrap"><b>№ ${esc(s.no)}</b>${s.location === "sklad" ? ' <span class="badge loc-sklad">Sklad</span>' : ""}</td><td>${dt(s.created_at)}</td>
      <td class="hide-m muted" style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(s.items_text)}</td>
      <td class="hide-m">${s.customer ? (s.customer_kind === "person" ? "👤 " : "🏢 ") + esc(s.customer) : ""}</td><td class="num"><b>${money(s.total)}</b>${s.status === "void" ? '<div><span class="badge bad">bekor</span></div>' : ""}</td>
      <td class="hide-m" style="font-size:.85rem">${payParts(s).filter((x) => x[0] !== "Qarz").map((x) => `${x[0]} ${money(x[1])}`).join("<br>")}</td>
      <td class="num">${s.debt ? `<span class="badge bad">${money(s.debt)}</span>${s.debt_left != null ? `<div class="faint" style="font-size:.78rem">${s.debt_left ? "qoldi " + money(s.debt_left) : "to'langan"}</div>` : ""}` : ""}</td>
      <td class="hide-m faint">${esc(s.user)}</td></tr>`).join("")}</tbody></table>`;
  $$("tr[data-id]", box).forEach((tr) => (tr.onclick = () => openSale(Number(tr.dataset.id))));
}

export async function openSale(id) {
  const s = await api(`/api/sales/${id}`);
  const body = h(`<div class="stack">
    <div class="row" style="flex-wrap:wrap"><span class="badge loc-${s.location}">${esc(s.shop_name || "")} · ${locName(s.location)}</span>
      <span class="muted">${dt(s.created_at)} · kassir: <b>${esc(s.user)}</b>${s.username ? ` (${esc(s.username)})` : ""}</span>${s.status === "void" ? `<span class="badge bad">Bekor qilingan ${dt(s.voided_at)}</span>` : ""}
      ${s.customer ? `<a href="javascript:void 0" id="cu" class="badge pri">${icon("users")} ${esc(s.customer)}${s.customer_phone ? " · " + esc(s.customer_phone) : ""}</a>` : ""}</div>
    <table class="t"><thead><tr><th>Tovar</th><th class="num">Miqdor</th><th class="num">Narx</th><th class="num">Summa</th></tr></thead><tbody>
      ${s.items.map((i) => { const rq = (s.returned_qty || {})[i.id] || 0;
        return `<tr><td>${esc(i.name)}${rq ? ` <span class="badge warn">qaytarildi ${qty(rq, i.unit)}</span>` : ""}</td><td class="num">${qty(i.qty, i.unit)}</td><td class="num">${money(i.price)}</td><td class="num"><b>${money(i.total)}</b></td></tr>`; }).join("")}</tbody></table>
    ${(s.returns || []).length ? `<div class="card pad" style="box-shadow:none;border:1px dashed var(--line)"><b>${icon("refresh")} Qaytarishlar</b>
      ${s.returns.map((r) => `<div style="margin-top:6px"><b>№ ${esc(r.no)}</b> · <span class="muted">${dt(r.created_at)} · ${esc(r.user)}</span>
        <div class="muted" style="font-size:.9rem">${r.items.map((i) => `${esc(i.name)} ${qty(i.qty, i.unit)} = ${money(i.total)}`).join(" · ")}</div>
        <div style="font-size:.9rem">qaytgan summa <b>${money(r.total)}</b>${r.debt_reduce ? ` · qarzdan ayirildi ${money(r.debt_reduce)}` : ""}${r.refund_cash ? ` · naqd qaytarildi ${money(r.refund_cash)}` : ""}${r.refund_card ? ` · kartaga ${money(r.refund_card)}` : ""}
          <span class="faint">· ${esc(r.reason)}</span></div></div>`).join("")}</div>` : ""}
    <dl class="kv" style="max-width:360px;margin-left:auto">
      ${s.discount ? `<dt>Jami</dt><dd>${money(s.subtotal)}</dd><dt>Chegirma</dt><dd>−${money(s.discount)}</dd>` : ""}
      <dt><b>To'lov</b></dt><dd style="font-size:1.2rem">${som(s.total)}</dd>
      ${payParts(s).filter((x) => x[0] !== "Qarz").map((x) => `<dt>${x[0]}</dt><dd>${money(x[1])}</dd>`).join("") || "<dt>To'langan</dt><dd>0</dd>"}
      <dt>Qarzga</dt><dd style="color:var(--bad)">${money(s.debt)}</dd>
      ${s.debt && s.debt_left != null ? `<dt>Shu chek qarzidan to'landi</dt><dd>${money(s.debt_paid)}</dd>${s.debt_returned ? `<dt>Qaytarish bilan ayirildi</dt><dd>${money(s.debt_returned)}</dd>` : ""}<dt>Shu chekdan qolgan qarz</dt><dd><b>${money(s.debt_left)}</b></dd>` : ""}
      ${s.returned_total ? `<dt>Qaytarilgan</dt><dd style="color:var(--bad)">−${money(s.returned_total)}</dd>` : ""}
      ${s.customer ? `<dt>Xaridorning umumiy qarzi</dt><dd>${money(s.customer_debt)}</dd>` : ""}</dl>
    ${s.note ? `<div class="muted">Izoh: ${esc(s.note)}</div>` : ""}
    <div class="faint" style="font-size:.75rem">ID: ${esc(s.uid || "")}</div></div>`);
  const m = modal({ title: `Chek № ${s.no} · ${locName(s.location)}`, body, size: "wide",
    foot: `${canEdit() && s.status === "done" ? `${(s.returns || []).length ? "" : `<button class="btn danger" data-v>${icon("ban")} Bekor qilish</button>`}
        <button class="btn" data-r>${icon("refresh")} Qaytarish</button><span class="sp"></span>` : ""}
      <button class="btn w" data-l>${icon("barcode")} Yorliqlar</button><button class="btn primary w" data-p>${icon("printer")} Chekni chop etish</button>` });
  $("[data-p]", m.el).onclick = () => printReceipt(id).then(() => toast("Chop etildi", "ok")).catch(fail);
  $("[data-l]", m.el).onclick = () => printLabels(s.items.filter((i) => i.product_id).map((i) => ({ product_id: i.product_id, qty: i.qty, copies: 1 }))).then(() => toast("Yorliqlar chop etildi", "ok")).catch(fail);
  if ($("#cu", body)) $("#cu", body).onclick = () => { m.close(); openCustomer(s.customer_id); };
  const rb = $("[data-r]", m.el);
  if (rb) rb.onclick = () => returnDialog(s, () => { m.close(); openSale(id); if (root?.isConnected) load(); });
  const v = $("[data-v]", m.el);
  if (v) v.onclick = async () => {
    if (!(await confirmBox(`Chek № ${s.no} bekor qilinsinmi? Tovar omborga qaytadi${s.debt ? ", qarz yozuvi ham bekor bo'ladi" : ""}.`, { danger: true, ok: "Bekor qilish" }))) return;
    const reason = (await promptBox("Sababi (ixtiyoriy)", "")) || "";
    try { await api(`/api/sales/${s.id}/void`, { method: "POST", body: { reason } }); m.close(); toast("Chek bekor qilindi", "ok"); if (root?.isConnected) load(); } catch (e) { fail(e); }
  };
}

// Mahsulot qaytarish: chekdagi tovarlarning bir qismi yoki hammasi. Pul avval shu chek qarzidan ayiriladi.
function returnDialog(s, done) {
  const rows = s.items.map((i) => ({ i, left: Math.max(0, i.qty - ((s.returned_qty || {})[i.id] || 0)) })).filter((x) => x.left > 0);
  if (!rows.length) return toast("Bu chekdagi hamma mahsulot qaytarilgan", "warn");
  const k = s.subtotal ? s.total / s.subtotal : 1;
  const body = h(`<div class="stack">
    <div class="muted">Qaytariladigan miqdorni kiriting (chegirma hisobga olinadi). Tovar ${esc(locName(s.location)).toLowerCase()}ga qaytadi.</div>
    <table class="t"><thead><tr><th>Tovar</th><th class="num">Sotilgan</th><th class="num">Qaytarish mumkin</th><th class="num" style="width:140px">Qaytariladi</th></tr></thead><tbody>
      ${rows.map(({ i, left }) => `<tr><td><b>${esc(i.name)}</b><div class="faint">${money(i.price)} / ${i.unit === "kg" ? "kg" : "dona"}</div></td>
        <td class="num">${qty(i.qty, i.unit)}</td><td class="num">${qty(left, i.unit)}</td>
        <td class="num"><div class="row" style="gap:4px;justify-content:flex-end"><input class="input" data-q="${i.id}" data-max="${left}" inputmode="decimal" placeholder="0" style="width:90px;text-align:right">
          <button type="button" class="btn sm ghost" data-all="${i.id}" title="Hammasi">${icon("check")}</button></div></td></tr>`).join("")}</tbody></table>
    <div class="field"><label>Pul qanday qaytariladi</label><div class="seg" id="rf"><button type="button" data-v="cash" class="on">Naqd</button><button type="button" data-v="card">Karta</button></div></div>
    <div class="field"><label>Sababi</label><input class="input" id="rs" placeholder="masalan: sifatsiz, ortiqcha tortilgan"></div>
    <div class="card pad" style="box-shadow:none" id="sum"></div></div>`);
  const m = modal({ title: `Qaytarish — chek № ${s.no}`, body, size: "wide",
    foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>${icon("check")} Qaytarishni tasdiqlash</button>` });
  let refund = "cash";
  const num = (v) => Number(String(v || "").replace(/\s/g, "").replace(",", ".")) || 0;
  const calc = () => {
    let tot = 0;
    $$("[data-q]", body).forEach((inp) => {
      const it = s.items.find((x) => x.id === Number(inp.dataset.q));
      const q = Math.min(num(inp.value), Number(inp.dataset.max));
      tot += Math.round((it.total * q / it.qty) * k);
    });
    const debtLeft = s.debt_left || 0, fromDebt = Math.min(tot, debtLeft);
    $("#sum", body).innerHTML = `Qaytgan summa: <b>${som(tot)}</b>${fromDebt ? `<br>Qarzdan ayiriladi: <b>${som(fromDebt)}</b>` : ""}
      ${tot - fromDebt ? `<br>Xaridorga ${refund === "cash" ? "naqd" : "kartaga"} qaytariladi: <b>${som(tot - fromDebt)}</b>` : ""}`;
    return tot;
  };
  $$("[data-q]", body).forEach((i) => i.addEventListener("input", calc));
  $$("[data-all]", body).forEach((b) => (b.onclick = () => { const i = $(`[data-q="${b.dataset.all}"]`, body); i.value = String(i.dataset.max).replace(".", ","); calc(); }));
  $$("#rf button", body).forEach((b) => (b.onclick = () => { refund = b.dataset.v; $$("#rf button", body).forEach((x) => x.classList.toggle("on", x === b)); calc(); }));
  calc();
  $("[data-c]", m.el).onclick = m.close;
  $("[data-ok]", m.el).onclick = async () => {
    const items = $$("[data-q]", body).map((i) => ({ sale_item_id: Number(i.dataset.q), qty: num(i.value) })).filter((x) => x.qty > 0);
    if (!items.length) return fail(new Error("Qaytariladigan miqdorni kiriting"));
    if (!$("#rs", body).value.trim()) return fail(new Error("Qaytarish sababini yozing"));
    try {
      const r = await api(`/api/sales/${s.id}/return`, { method: "POST", body: { items, refund, reason: $("#rs", body).value.trim() } });
      m.close();
      const x = r.return;
      toast(`Qaytarildi: ${som(x.total)}${x.debt_reduce ? ` · qarzdan ${som(x.debt_reduce)}` : ""}${x.refund_cash ? ` · naqd ${som(x.refund_cash)} bering` : ""}${x.refund_card ? ` · kartaga ${som(x.refund_card)}` : ""}`, "ok");
      done();
    } catch (e) { fail(e); }
  };
}
