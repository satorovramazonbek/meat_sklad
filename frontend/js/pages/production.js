// Ishlab chiqarish: yarim tayyor mahsulotlar (kotlet, qiyma ... — faqat dona), tayyorlash, tarix, tannarx va foyda
import { $, $$, api, canEdit, canIntake, daysAgo, dt, esc, errorBox, fail, icon, isAdmin, locName, modal, money, promptBox, qty, skeleton, som, state, today, toast } from "../core.js";
import { editProduct, produceDialog } from "./products.js";

const TABS = [["semi", "Yarim tayyor mahsulotlar"], ["history", "Tarix"], ["report", "Tannarx va foyda"]];
let root, tab = localStorage.getItem("prodTab") || "semi";

export default {
  async render(el, { actions }) {
    root = el;
    actions.innerHTML = canIntake() ? `<button class="btn" id="ns">${icon("plus")} <span class="hide-m">Yarim tayyor</span></button>
      <button class="btn primary" id="mk">${icon("meat")} Tayyorlash</button>` : "";
    if ($("#ns", actions)) $("#ns", actions).onclick = () => editProduct(null, "", { semi: true, done: draw });
    if ($("#mk", actions)) $("#mk", actions).onclick = () => produceDialog(null, () => { tab = "history"; draw(); });
    if (!TABS.some(([k]) => k === tab)) tab = "semi";
    await draw();
  },
};

async function draw() {
  root.innerHTML = `<div class="seg scroll mb" id="tabs" style="margin-bottom:14px">${TABS.map(([k, n]) => `<button data-t="${k}" class="${tab === k ? "on" : ""}">${n}</button>`).join("")}</div><div id="tb"></div>`;
  $$("#tabs button", root).forEach((b) => (b.onclick = () => { tab = b.dataset.t; localStorage.setItem("prodTab", tab); draw(); }));
  const box = $("#tb", root);
  box.innerHTML = skeleton(3);
  try {
    await ({ semi, history, report })[tab](box);
  } catch (e) {
    box.innerHTML = errorBox(e);
    const r = $("[data-retry]", box); if (r) r.onclick = draw;
  }
}

// ---------- 1. Yarim tayyor mahsulotlar va ularning qoldig'i ----------
async function semi(box) {
  const list = await api("/api/products?semi=true&all=true");
  const loc = state.loc;
  if (!list.length) {
    box.innerHTML = `<div class="card pad stack" style="align-items:flex-start"><h3 style="margin:0">${icon("meat")} Yarim tayyor mahsulot hali yo'q</h3>
      <p class="muted" style="margin:0">Kotlet, qiyma va boshqa go'shtdan tayyorlanadigan mahsulotlarni shu yerda oldindan yarating:
        nomi, kategoriya, shtrix-kod va <b>sotuv narxi</b> (1 dona). Keyin «Tayyorlash» bilan do'kondagi go'shtdan tayyorlaysiz.</p>
      ${canIntake() ? `<button class="btn primary" id="first">${icon("plus")} Yarim tayyor mahsulot yaratish</button>` : ""}</div>`;
    if ($("#first", box)) $("#first", box).onclick = () => editProduct(null, "", { semi: true, done: draw });
    return;
  }
  const admin = isAdmin();
  box.innerHTML = `<div class="card"><div class="table-wrap"><table class="t"><thead><tr><th>Mahsulot</th><th class="hide-m">Kategoriya</th>
      <th class="hide-m">Shtrix-kod</th><th class="num">Sotuv narxi</th>${admin ? '<th class="num">Tannarx</th>' : ""}<th class="num">Qoldiq: ${locName(loc).toLowerCase()}</th><th class="hide-m">Holati</th><th></th></tr></thead><tbody>
    ${list.map((p) => {
      const s = loc === "sklad" ? p.wh_stock : p.stock;
      return `<tr class="${p.is_active ? "" : "void"}"><td><b>${esc(p.name)}</b><div class="faint">PLU ${p.plu}</div></td><td class="hide-m muted">${esc(p.category || "—")}</td>
        <td class="hide-m muted">${esc(p.barcode || "—")}</td><td class="num"><b>${money(p.price)}</b><span class="faint">/dona</span></td>
        ${admin ? `<td class="num muted">${money(p.cost_price)}${p.cost_price ? `<div class="faint" style="font-size:.78rem">foyda ${money(p.price - p.cost_price)}</div>` : ""}</td>` : ""}
        <td class="num"><span class="badge ${s <= 0 ? "bad" : s <= p.min_stock ? "warn" : "ok"}">${qty(s, "dona")}</span></td>
        <td class="hide-m">${p.is_active ? '<span class="badge ok">faol</span>' : '<span class="badge">faol emas</span>'}</td>
        <td class="num" style="white-space:nowrap">${canIntake() && p.is_active ? `<button class="btn sm" data-mk="${p.id}" title="Tayyorlash">${icon("meat")}<span class="hide-m"> Tayyorlash</span></button>` : ""}
          ${canEdit() ? `<button class="btn sm ghost" data-ed="${p.id}" title="Tahrirlash">${icon("edit")}</button>` : ""}</td></tr>`;
    }).join("")}</tbody></table></div>
    <p class="faint" style="margin:0;padding:10px 18px;font-size:.85rem">Yarim tayyor mahsulot faqat dona bilan sotiladi. Sotuv narxi shu yerda belgilanadi va tayyorlashda o'zgarmaydi;
      tannarx — har tayyorlashda sarflangan go'sht qiymatidan (o'rtacha).</p></div>`;
  $$("[data-mk]", box).forEach((b) => (b.onclick = () => produceDialog(list.find((x) => x.id === Number(b.dataset.mk)), () => { tab = "history"; draw(); })));
  $$("[data-ed]", box).forEach((b) => (b.onclick = () => editProduct(list.find((x) => x.id === Number(b.dataset.ed)), "", { done: draw })));
}

// ---------- 2. Ishlab chiqarish tarixi ----------
let hf = { d1: null, d2: null, status: "" };
async function history(box) {
  hf.d1 = hf.d1 || daysAgo(29); hf.d2 = hf.d2 || today();
  const p = new URLSearchParams({ date_from: hf.d1, date_to: hf.d2, status: hf.status, location: state.loc });
  const r = await api("/api/productions?" + p);
  const admin = isAdmin();
  box.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
      <input class="input" type="date" id="d1" style="width:auto" value="${hf.d1}"><span class="muted">—</span><input class="input" type="date" id="d2" style="width:auto" value="${hf.d2}">
      <select class="input" id="stt" style="width:auto"><option value="">Hammasi</option><option value="done" ${hf.status === "done" ? "selected" : ""}>Bajarilgan</option><option value="void" ${hf.status === "void" ? "selected" : ""}>Bekor qilingan</option></select>
      <span class="sp"></span><span class="muted">${r.totals.count} ta · ${qty(r.totals.qty, "dona")}${admin ? ` · tannarx ${som(r.totals.cost)}` : ""}</span></div>
    <div class="table-wrap">${r.items.length ? `<table class="t"><thead><tr><th>№</th><th>Sana</th><th>Mahsulot</th><th class="num">Dona</th><th class="hide-m">Xom ashyo</th>
      ${admin ? '<th class="num hide-m">Umumiy tannarx</th><th class="num">1 dona</th>' : ""}<th class="hide-m">Kim</th></tr></thead><tbody>
      ${r.items.map((x) => `<tr class="click ${x.status === "void" ? "void" : ""}" data-id="${x.id}"><td><b>${esc(x.no)}</b>${x.status === "void" ? ' <span class="badge bad">bekor</span>' : ""}</td>
        <td>${dt(x.created_at)}</td><td><b>${esc(x.output)}</b></td><td class="num"><b>+${qty(x.output_qty, "dona")}</b></td>
        <td class="hide-m muted" style="max-width:280px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(x.inputs_text)}</td>
        ${admin ? `<td class="num hide-m">${money(x.total_cost)}</td><td class="num">${money(x.unit_cost)}</td>` : ""}<td class="hide-m faint">${esc(x.user)}</td></tr>`).join("")}
      </tbody></table>` : `<div class="empty">${icon("meat")}Bu davrda tayyorlash bo'lmagan</div>`}</div></div>`;
  $("#d1", box).onchange = (e) => { hf.d1 = e.target.value; draw(); };
  $("#d2", box).onchange = (e) => { hf.d2 = e.target.value; draw(); };
  $("#stt", box).onchange = (e) => { hf.status = e.target.value; draw(); };
  $$("tr[data-id]", box).forEach((tr) => (tr.onclick = () => openProduction(Number(tr.dataset.id))));
}

// ---------- 3. Operatsiya tafsilotlari (va bekor qilish — faqat egasi) ----------
export async function openProduction(id) {
  let d;
  try { d = await api("/api/productions/" + id); } catch (e) { return fail(e); }
  const admin = isAdmin();
  const body = `<div class="stack">
    <div class="row" style="flex-wrap:wrap;gap:8px"><span class="badge ${d.status === "void" ? "bad" : "ok"}">${d.status === "void" ? "Bekor qilingan" : "Bajarilgan"}</span>
      <span class="badge loc-${d.location}">${locName(d.location)}</span><span class="muted">${dt(d.created_at)} · ${esc(d.user)}</span></div>
    <div class="grid g3">
      <div class="card stat"><div class="lbl">Tayyorlandi</div><div class="val sm">${esc(d.output)}</div><div class="sub"><b>+${qty(d.output_qty, "dona")}</b></div></div>
      ${admin ? `<div class="card stat"><div class="lbl">Umumiy tannarx</div><div class="val sm">${som(d.total_cost)}</div><div class="sub">1 dona: <b>${money(d.unit_cost)}</b></div></div>
      <div class="card stat"><div class="lbl">Sotuv narxi</div><div class="val sm">${som(d.price)}</div><div class="sub">1 donadagi foyda: <b style="color:${d.profit_per_unit < 0 ? "var(--bad)" : "var(--ok)"}">${money(d.profit_per_unit)}</b></div></div>` : ""}
    </div>
    <div class="card"><div class="card-h"><h3>Ishlatilgan xom ashyo</h3></div><div class="table-wrap"><table class="t"><thead><tr><th>Xom ashyo</th><th class="num">Miqdor</th>
      ${admin ? '<th class="num">Tannarx (1 kg/dona)</th><th class="num">Summa</th>' : ""}</tr></thead><tbody>
      ${d.inputs.map((i) => `<tr><td><b>${esc(i.name)}</b></td><td class="num">${qty(i.qty, i.unit)}</td>${admin ? `<td class="num">${money(i.cost_price)}</td><td class="num"><b>${money(i.sum)}</b></td>` : ""}</tr>`).join("")}
      </tbody></table></div></div>
    ${d.note ? `<div class="muted">Izoh: ${esc(d.note)}</div>` : ""}
    ${d.status === "void" ? `<div class="card pad" style="box-shadow:none;border:2px solid var(--bad)"><b>Bekor qilingan:</b> ${dt(d.voided_at)} · ${esc(d.void_user)}<br><span class="muted">Sabab: ${esc(d.void_reason)}</span></div>` : ""}
    <details><summary class="muted" style="cursor:pointer">Ombor harakatlari (${d.moves.length})</summary><div class="table-wrap"><table class="t"><tbody>
      ${d.moves.map((m) => `<tr><td>${dt(m.created_at)}</td><td>${esc(m.name)}</td><td class="num"><b>${m.qty > 0 ? "+" : ""}${qty(m.qty, m.unit)}</b></td><td class="muted hide-m">${esc(m.note)}</td><td class="faint hide-m">${esc(m.user)}</td></tr>`).join("")}
    </tbody></table></div></details></div>`;
  const m = modal({ title: `Ishlab chiqarish № ${d.no}`, body, size: "wide",
    foot: admin && d.status === "done" && !state.readOnly ? `<button class="btn danger" data-v>${icon("ban")} Bekor qilish</button><span class="sp"></span><button class="btn" data-c>Yopish</button>` : `<button class="btn" data-c>Yopish</button>` });
  $("[data-c]", m.el).onclick = m.close;
  const v = $("[data-v]", m.el);
  if (v) v.onclick = async () => {
    const reason = await promptBox("Bekor qilish sababi (go'sht qaytadi, kotlet ayiriladi)");
    if (!reason) return;
    try {
      await api(`/api/productions/${d.id}/void`, { method: "POST", body: { reason } });
      toast("Bekor qilindi: xom ashyo qaytdi", "ok"); m.close(); if (root && tab === "history") draw();
    } catch (e) { fail(e); }
  };
}

// ---------- 4. Tannarx va foyda hisoboti ----------
let rf = { d1: null, d2: null };
async function report(box) {
  rf.d1 = rf.d1 || daysAgo(29); rf.d2 = rf.d2 || today();
  const r = await api("/api/productions/report?" + new URLSearchParams({ date_from: rf.d1, date_to: rf.d2, location: state.loc }));
  const admin = isAdmin(), t = r.totals;
  box.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
      <input class="input" type="date" id="d1" style="width:auto" value="${rf.d1}"><span class="muted">—</span><input class="input" type="date" id="d2" style="width:auto" value="${rf.d2}"></div>
    <div class="grid g4" style="padding:14px 18px">
      <div class="card stat"><div class="lbl">Tayyorlandi</div><div class="val sm">${qty(t.made_qty, "dona")}</div><div class="sub">xom ashyo ${money(t.made_cost)}</div></div>
      <div class="card stat"><div class="lbl">Sotildi</div><div class="val sm">${qty(t.sold_qty, "dona")}</div></div>
      <div class="card stat"><div class="lbl">Tushum</div><div class="val sm">${money(t.revenue)}</div></div>
      ${admin ? `<div class="card stat"><div class="lbl">Yalpi foyda</div><div class="val sm" style="color:${t.profit < 0 ? "var(--bad)" : "var(--ok)"}">${money(t.profit)}</div><div class="sub">tushum − sotilganlar tannarxi</div></div>` : ""}
    </div>
    <div class="table-wrap">${r.items.length ? `<table class="t"><thead><tr><th>Mahsulot</th><th class="num">Tayyorlandi</th><th class="num">1 dona tannarx</th><th class="num">Sotuv narxi</th>
      ${admin ? '<th class="num">1 donadan foyda</th>' : ""}<th class="num">Sotildi</th><th class="num hide-m">Tushum</th>${admin ? '<th class="num">Foyda</th>' : ""}<th class="num">Qoldiq</th></tr></thead><tbody>
      ${r.items.map((x) => `<tr><td><b>${esc(x.name)}</b>${x.is_active ? "" : ' <span class="badge">faol emas</span>'}</td><td class="num">${qty(x.made_qty, "dona")}<div class="faint" style="font-size:.78rem">${x.made_count} marta</div></td>
        <td class="num">${money(x.avg_unit_cost)}</td><td class="num">${money(x.price)}</td>
        ${admin ? `<td class="num" style="color:${x.margin_per_unit < 0 ? "var(--bad)" : "inherit"}">${money(x.margin_per_unit)}</td>` : ""}
        <td class="num">${qty(x.sold_qty, "dona")}</td><td class="num hide-m">${money(x.revenue)}</td>${admin ? `<td class="num"><b>${money(x.profit)}</b></td>` : ""}
        <td class="num"><span class="badge ${x.stock <= 0 ? "bad" : "ok"}">${qty(x.stock, "dona")}</span></td></tr>`).join("")}
      </tbody></table>` : `<div class="empty">${icon("chart")}Yarim tayyor mahsulot yo'q</div>`}</div>
    <p class="faint" style="margin:0;padding:10px 18px;font-size:.85rem">1 dona tannarx — shu davrdagi tayyorlashlar bo'yicha o'rtacha (go'sht qiymati ÷ dona). Foyda — sotilgan donalar tushumi minus ularning tannarxi.</p></div>`;
  $("#d1", box).onchange = (e) => { rf.d1 = e.target.value; draw(); };
  $("#d2", box).onchange = (e) => { rf.d2 = e.target.value; draw(); };
}
