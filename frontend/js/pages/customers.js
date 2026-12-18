// Xaridorlar (hamkorlar: restoran, kafe...) va qarzlar tarixi.
import { withNumpad } from "../touch.js";
import { $, $$, api, canEdit, confirmBox, dt, esc, fail, formData, h, icon, isAdmin, modal, money, moneyInput, parseNum, promptBox, qty, som, state, toast } from "../core.js";
import { printReceipt } from "../print.js";

let root, onlyDebtors = false;

export default {
  async render(el, { actions }) {
    root = el;
    actions.innerHTML = `<button class="btn primary w" id="add">${icon("plus")} <span class="hide-m">Yangi xaridor</span></button>`;
    $("#add", actions).onclick = () => editCustomer(null, () => load());
    el.innerHTML = `<div class="grid g3" id="stats"></div>
      <div class="card mt"><div class="card-h">
        <div class="input-wrap sp" style="max-width:380px">${icon("search")}<input class="input" id="q" placeholder="Nom yoki telefon"></div>
        <div class="seg"><button data-d="0" class="on">Hammasi</button><button data-d="1">Qarzdorlar</button></div></div>
        <div class="table-wrap" id="list"></div></div>`;
    let t;
    $("#q", el).oninput = () => { clearTimeout(t); t = setTimeout(load, 250); };
    $$(".seg button", el).forEach((b) => (b.onclick = () => {
      onlyDebtors = b.dataset.d === "1";
      $$(".seg button", el).forEach((x) => x.classList.toggle("on", x === b));
      load();
    }));
    const id = new URLSearchParams(location.hash.split("?")[1] || "").get("id");
    await load();
    if (id) openCustomer(Number(id));
  },
};

async function load() {
  if (!root || !root.isConnected || !$("#q", root)) return;
  const r = await api(`/api/customers?only_debtors=${onlyDebtors}&q=${encodeURIComponent($("#q", root).value)}`);
  const debtors = r.items.filter((c) => c.balance > 0);
  $("#stats", root).innerHTML = `
    <div class="card stat"><div class="lbl"><span class="ic">${icon("users")}</span>Xaridorlar</div><div class="val">${r.items.length}</div></div>
    <div class="card stat"><div class="lbl"><span class="ic bad">${icon("debt")}</span>Umumiy qarz</div><div class="val" style="color:var(--bad)">${som(r.total_debt)}</div></div>
    <div class="card stat"><div class="lbl"><span class="ic warn">${icon("alert")}</span>Qarzdorlar</div><div class="val">${debtors.length}</div></div>`;
  const list = $("#list", root);
  if (!r.items.length) { list.innerHTML = `<div class="empty">${icon("users")}Xaridor yo'q</div>`; return; }
  list.innerHTML = `<table class="t"><thead><tr><th>Xaridor</th><th class="hide-m">Telefon</th><th class="num hide-m">Xaridlar</th>
    <th class="num hide-m">Jami olgan</th><th class="num hide-m">Oxirgi xarid</th><th class="num">Qarz</th></tr></thead><tbody>
    ${r.items.map((c) => `<tr class="click" data-id="${c.id}"><td><b>${esc(c.name)}</b> <span class="badge ${c.kind === "person" ? "" : "info"}">${c.kind === "person" ? "oddiy" : "firma"}</span>${c.address ? `<div class="faint">${esc(c.address)}</div>` : ""}</td>
      <td class="hide-m">${esc(c.phone)}</td><td class="num hide-m">${c.sales_count}</td><td class="num hide-m">${money(c.total)}</td>
      <td class="num hide-m">${dt(c.last_sale)}</td>
      <td class="num">${c.balance > 0 ? `<span class="badge bad">${money(c.balance)}</span>` : '<span class="badge ok">yo\'q</span>'}</td></tr>`).join("")}
    </tbody></table>`;
  $$("tr[data-id]", list).forEach((tr) => (tr.onclick = () => openCustomer(Number(tr.dataset.id))));
}

export function editCustomer(c, done) {
  const body = h(`<form class="stack">
    <div class="seg full" id="kind"><button type="button" data-k="firm">🏢 Firma / hamkor</button><button type="button" data-k="person">👤 Oddiy xaridor</button></div>
    <div class="field"><label>Nomi (firma yoki ism)</label><input class="input" name="name" required value="${esc(c?.name || "")}"></div>
    <div class="grid g2"><div class="field"><label>Telefon</label><input class="input" name="phone" value="${esc(c?.phone || "+998 ")}"></div>
    <div class="field"><label>Manzil</label><input class="input" name="address" value="${esc(c?.address || "")}"></div></div>
    <div class="field"><label>Izoh</label><input class="input" name="note" value="${esc(c?.note || "")}"></div>
    ${c ? `<label class="check"><input type="checkbox" name="is_active" ${c.is_active ? "checked" : ""}> Faol</label>` : ""}</form>`);
  const m = modal({ title: c ? "Xaridorni tahrirlash" : "Yangi xaridor", body,
    foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>Saqlash</button>` });
  let kind = c?.kind || "firm";
  const setKind = (k) => { kind = k; $$("#kind button", body).forEach((b) => b.classList.toggle("on", b.dataset.k === k)); };
  $$("#kind button", body).forEach((b) => (b.onclick = () => setKind(b.dataset.k)));
  setKind(kind);
  const save = async () => {
    const d = formData(body);
    d.kind = kind;
    if (d.phone.trim() === "+998") d.phone = "";
    if (!c) d.is_active = true;
    try {
      const r = await api(c ? `/api/customers/${c.id}` : "/api/customers", { method: c ? "PUT" : "POST", body: d });
      m.close(); toast("Saqlandi", "ok"); done && done(r);
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = save;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); save(); };
}

// Kassa uchun: xaridor tanlash oynasi
export function pickCustomer() {
  return new Promise(async (resolve) => {
    let chosen = null;
    const body = h(`<div class="stack"><div class="row nowrap"><div class="input-wrap sp">${icon("search")}<input class="input" id="s" placeholder="Qidirish"></div>
      <button class="btn" id="new">${icon("plus")} Yangi</button></div><div id="l" style="max-height:52vh;overflow:auto"></div></div>`);
    const m = modal({ title: "Xaridorni tanlang", body, onClose: () => resolve(chosen) });
    let items = [], sel = 0;
    const draw = () => {
      const s = $("#s", body).value.trim().toLowerCase();
      const list = items.filter((c) => !s || c.name.toLowerCase().includes(s) || c.phone.includes(s));
      sel = Math.min(sel, Math.max(0, list.length - 1));
      $("#l", body).innerHTML = list.length ? `<div class="dropdown" style="position:static;box-shadow:none;max-height:none">${list.map((c, i) =>
        `<div data-i="${i}" class="${i === sel ? "on" : ""}"><span><b>${esc(c.name)}</b> <span class="faint">${esc(c.phone)}</span></span>
         ${c.balance > 0 ? `<span class="badge bad">qarz ${money(c.balance)}</span>` : ""}</div>`).join("")}</div>`
        : '<div class="empty">Topilmadi</div>';
      $$("[data-i]", body).forEach((d) => (d.onclick = () => { chosen = list[Number(d.dataset.i)]; m.close(); }));
      return list;
    };
    $("#s", body).oninput = () => { sel = 0; draw(); };
    $("#s", body).onkeydown = (e) => {
      const list = draw();
      if (e.key === "ArrowDown") { sel = Math.min(sel + 1, list.length - 1); draw(); e.preventDefault(); }
      if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); draw(); e.preventDefault(); }
      if (e.key === "Enter" && list[sel]) { chosen = list[sel]; m.close(); }
    };
    $("#new", body).onclick = () => editCustomer(null, (c) => { chosen = c; m.close(); });
    items = (await api("/api/customers")).items;
    draw();
  });
}

// Xaridor kartasi: har bir xarid — naqd / karta / qarz, to'lovlar, vaqt bilan
export async function openCustomer(id) {
  const body = h(`<div class="empty">Yuklanmoqda…</div>`);
  const m = modal({ title: "Xaridor", body, size: "xwide" });
  const draw = async () => {
    const { customer: c, events } = await api(`/api/customers/${id}`);
    $(".modal-h h2", m.el).textContent = c.name;
    body.className = "stack";
    body.innerHTML = `
      <div class="row"><span class="muted">${icon("phone")} ${esc(c.phone || "—")}</span>${c.address ? `<span class="muted">${esc(c.address)}</span>` : ""}
        <span class="sp"></span>${canEdit() ? `<button class="btn sm" id="ed">${icon("edit")} Tahrirlash</button>` : ""}
        <button class="btn primary w" id="pay" ${c.balance > 0 ? "" : "disabled"}>${icon("wallet")} Qarzni to'lash</button></div>
      <div class="grid g4">
        <div class="card stat"><div class="lbl">Jami xarid</div><div class="val">${money(c.total)}</div><div class="sub">${c.sales_count} ta chek</div></div>
        <div class="card stat"><div class="lbl">${icon("cash")} Naqd · ${icon("card")} Karta</div><div class="val" style="font-size:1.15rem">${money(c.cash)} · ${money(c.card)}</div>${c.transfer || c.other ? `<div class="sub">o'tkazma ${money(c.transfer)} · boshqa ${money(c.other)}</div>` : ""}<div class="sub">xarid paytida to'langan</div></div>
        <div class="card stat"><div class="lbl">Qarzga olgan / to'lagan</div><div class="val" style="font-size:1.15rem">${money(c.debt_taken)} / ${money(c.paid)}</div></div>
        <div class="card stat"><div class="lbl">Hozirgi qarz</div><div class="val" style="color:${c.balance > 0 ? "var(--bad)" : "var(--ok)"}">${som(c.balance)}</div></div>
      </div>
      <div class="card ledger">${events.length ? events.map((e) => e.type === "return" ? `
        <div class="ev ${e.status === "void" ? "void" : ""}"><div class="dot">${icon("refresh")}</div>
          <div><div><b>Qaytarish № ${esc(e.no)}</b> · <span class="muted">${dt(e.at)}</span></div>
            <div class="muted" style="font-size:.9rem">${e.items.map((i) => `${esc(i.name)} ${qty(i.qty, i.unit)}`).join(" · ")}</div>
            <div class="parts"><span class="badge warn">Qaytdi ${money(e.total)}</span>${e.debt_reduce ? `<span class="badge ok">Qarzdan −${money(e.debt_reduce)}</span>` : ""}
              ${e.refund ? `<span class="badge">Pul qaytarildi ${money(e.refund)}</span>` : ""}<span class="muted">${esc(e.reason)}</span><span class="faint" style="font-size:.85rem">${esc(e.user)}</span></div></div>
          <div class="bal"><div class="faint" style="font-size:.8rem">qarz qoldig'i</div><b>${money(e.balance)}</b>${e.debt_reduce ? `<div style="color:var(--ok);font-weight:700">−${money(e.debt_reduce)}</div>` : ""}</div></div>` : e.type === "sale" ? `
        <div class="ev ${e.status === "void" ? "void" : ""}"><div class="dot">${icon("receipt")}</div>
          <div><div><b>Chek № ${esc(e.no || e.id)}</b> · <span class="muted">${dt(e.at)}</span> ${e.status === "void" ? '<span class="badge">bekor qilingan</span>' : ""}</div>
            <div class="muted" style="font-size:.9rem">${e.items.map((i) => `${esc(i.name)} ${qty(i.qty, i.unit)} × ${money(i.price)}`).join(" · ")}</div>
            <div class="parts"><span class="badge">Jami ${money(e.total)}</span>${e.cash ? `<span class="badge ok">Naqd ${money(e.cash)}</span>` : ""}
              ${e.card ? `<span class="badge info">Karta ${money(e.card)}</span>` : ""}${e.transfer ? `<span class="badge info">O'tkazma ${money(e.transfer)}</span>` : ""}${e.other ? `<span class="badge info">Boshqa ${money(e.other)}</span>` : ""}
              ${e.debt ? `<span class="badge bad">Qarz ${money(e.debt)}</span>${e.status === "done" ? `<span class="badge ${e.debt_left ? "warn" : "ok"}">${e.debt_left ? `to'landi ${money(e.debt_paid)} · qoldi ${money(e.debt_left)}` : "qarz yopilgan"}</span>` : ""}` : ""}
              ${e.discount ? `<span class="badge warn">Chegirma ${money(e.discount)}</span>` : ""}<span class="faint" style="font-size:.85rem">${esc(e.user)}</span>
              <button class="btn sm ghost w" data-p="${e.id}">${icon("printer")}</button></div></div>
          <div class="bal"><div class="faint" style="font-size:.8rem">qarz qoldig'i</div><b>${money(e.balance)}</b></div></div>` : `
        <div class="ev pay ${e.status === "void" ? "void" : ""}"><div class="dot">${icon("wallet")}</div>
          <div><div><b>Qarz to'lovi</b> · <span class="muted">${dt(e.at)}</span>${e.status === "void" ? ` <span class="badge bad">bekor qilingan</span>` : ""}</div>
            <div class="parts">${e.cash ? `<span class="badge ok">Naqd ${money(e.cash)}</span>` : ""}${e.card ? `<span class="badge info">Karta ${money(e.card)}</span>` : ""}
              ${e.transfer ? `<span class="badge info">O'tkazma ${money(e.transfer)}</span>` : ""}${e.other ? `<span class="badge info">Boshqa ${money(e.other)}</span>` : ""}
              ${e.note ? `<span class="muted">${esc(e.note)}</span>` : ""}<span class="faint" style="font-size:.85rem">${esc(e.user)}</span>
              ${e.status === "void" ? `<span class="faint" style="font-size:.85rem">bekor: ${dt(e.voided_at)}${e.void_reason ? " · " + esc(e.void_reason) : ""}</span>` : ""}
              ${isAdmin() && e.status !== "void" ? `<button class="btn sm ghost" data-del="${e.id}" title="Bekor qilish">${icon("ban")}</button>` : ""}</div></div>
          <div class="bal"><div class="faint" style="font-size:.8rem">qarz qoldig'i</div><b>${money(e.balance)}</b><div style="color:${e.status === "void" ? "var(--muted);text-decoration:line-through" : "var(--ok)"};font-weight:700">−${money(e.amount)}</div></div></div>`).join("")
        : `<div class="empty">${icon("history")}Hali xarid yo'q</div>`}</div>`;
    if ($("#ed", body)) $("#ed", body).onclick = () => editCustomer(c, () => { draw(); load(); });
    $("#pay", body).onclick = () => payDebt(c, () => { draw(); load(); });
    $$("[data-p]", body).forEach((b) => (b.onclick = () => printReceipt(Number(b.dataset.p)).catch(fail)));
    $$("[data-del]", body).forEach((b) => (b.onclick = async () => {
      const reason = await promptBox("To'lov bekor qilinsin — sababi (yozuv tarixda qoladi, qarz qayta tiklanadi)");
      if (!reason) return;
      await api(`/api/customers/${id}/payments/${b.dataset.del}/void`, { method: "POST", body: { reason } }).catch(fail);
      draw(); load();
    }));
  };
  draw().catch(fail);
}

function payDebt(c, done) {
  const body = h(`<div class="stack"><div class="muted">Hozirgi qarz: <b style="color:var(--bad)">${som(c.balance)}</b></div>
    <div class="grid g2"><div class="field"><label>${icon("cash")} Naqd</label><input class="input big" id="cash"></div>
    <div class="field"><label>${icon("card")} Karta</label><input class="input big" id="card"></div>
    <div class="field"><label>${icon("wallet")} Bank o'tkazmasi</label><input class="input" id="trf"></div>
    <div class="field"><label>${icon("phone")} Boshqa (Click, Payme)</label><input class="input" id="oth"></div></div>
    <div class="row"><button class="btn sm" id="all">To'liq naqd</button><button class="btn sm" id="allc">To'liq karta</button></div>
    <div class="field"><label>Izoh</label><input class="input" id="note"></div>
    <div class="muted" id="left"></div></div>`);
  const m = modal({ title: `${c.name}: qarz to'lovi`, body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>${icon("check")} Qabul qilish</button>` });
  const cash = moneyInput($("#cash", body)), card = moneyInput($("#card", body)), trf = moneyInput($("#trf", body)), oth = moneyInput($("#oth", body));
  const all = [cash, card, trf, oth], sum = () => all.reduce((a, i) => a + parseNum(i.value), 0);
  const upd = () => { $("#left", body).innerHTML = `To'lovdan keyin qoladi: <b>${som(c.balance - sum())}</b>`; };
  all.forEach((i) => i.addEventListener("input", upd));
  $("#all", body).onclick = () => { all.forEach((i) => (i.value = "")); cash.value = money(c.balance); upd(); };
  $("#allc", body).onclick = () => { all.forEach((i) => (i.value = "")); card.value = money(c.balance); upd(); };
  upd();
  const ok = async () => {
    try {
      await api(`/api/customers/${c.id}/payments`, { method: "POST", body: { cash: parseNum(cash.value), card: parseNum(card.value), transfer: parseNum(trf.value), other: parseNum(oth.value), note: $("#note", body).value, location: state.loc } });
      m.close(); toast("To'lov qabul qilindi", "ok"); done();
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); ok(); } });
  withNumpad(m, "#cash, #card, #trf, #oth", ok);
}
