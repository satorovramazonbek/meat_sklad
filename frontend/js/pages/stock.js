import { $, $$, api, giveMode, isKeeper, oneLoc, shopOnly, daysAgo, dt, esc, fail, icon, locName, money, qty, state, stk, today } from "../core.js";
import { produceDialog, stockDialog, transferDialog } from "./products.js";

let root;
export default {
  async render(el, { actions }) {
    root = el;
    const kp = isKeeper();   // omborchi: faqat kirim (do'kon yoki sklad — yuqoridagi tugmadan tanlanadi)
    actions.innerHTML = kp ? `<button class="btn" id="mk">${icon("meat")} Tayyorlash</button><button class="btn primary" id="in">${icon("in")} Kirim: ${locName(state.loc)}</button>` : `${shopOnly() ? "" : giveMode() ? `<button class="btn" id="tr">${icon("out")} Do'konga berish</button>` : `<button class="btn" id="tr">${icon("refresh")} Ko'chirish</button>`}<button class="btn" id="mk">${icon("meat")} Tayyorlash</button><button class="btn primary" id="in">${icon("in")} Kirim: ${locName(state.loc)}</button>`;
    if ($("#mk", actions)) $("#mk", actions).onclick = () => produceDialog(null, () => { $("#k", root).value = "produce"; load(); });
    $("#in", actions).onclick = () => pick("in");
    if ($("#tr", actions)) $("#tr", actions).onclick = () => pick("transfer");
    el.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
      <input class="input" type="date" id="d1" style="width:auto" value="${daysAgo(29)}"><span class="muted">—</span><input class="input" type="date" id="d2" style="width:auto" value="${today()}">
      <select class="input" id="k" style="width:auto"><option value="">Barcha harakatlar</option><option value="in" selected>Kirim</option><option value="writeoff">Hisobdan chiqarish</option>
        <option value="adjust">Inventarizatsiya</option><option value="transfer">${giveMode() ? "Do'konga berilgan" : "Ko'chirish"}</option><option value="produce">Tayyorlash (kotlet va h.k.)</option><option value="produce_void">Tayyorlash bekor qilingan</option><option value="sale">Sotuv</option><option value="void">Bekor qilingan sotuv</option></select>
      <span class="sp"></span>${kp ? "" : `<button class="btn" id="wo">${icon("minus")} Hisobdan chiqarish</button>`}</div>
      <div id="sum" style="padding:12px 18px" class="muted"></div><div class="table-wrap" id="list"></div></div>`;
    ["#d1", "#d2", "#k"].forEach((s) => ($(s, el).onchange = load));
    if ($("#wo", el)) $("#wo", el).onclick = () => pick("writeoff");
    await load();
  },
};

async function load() {
  const p = new URLSearchParams({ date_from: $("#d1", root).value, date_to: $("#d2", root).value, kind: $("#k", root).value, location: state.loc, limit: 2000 });
  const rows = await api("/api/stock/moves?" + p);
  const kg = rows.filter((r) => r.unit === "kg").reduce((s, r) => s + r.qty, 0);
  $("#sum", root).innerHTML = `${rows.length} ta yozuv · jami ${qty(Math.abs(kg), "kg")} · summa <b>${money(rows.reduce((s, r) => s + r.sum, 0))}</b> so'm (tannarxda)`;
  $("#list", root).innerHTML = rows.length ? `<table class="t"><thead><tr><th>Sana</th><th>Tovar</th><th>Turi</th><th class="num">Miqdor</th><th class="num hide-m">Tannarx</th>
    <th class="num hide-m">Summa</th><th class="hide-m">Yetkazuvchi / izoh</th><th class="hide-m">Kim</th></tr></thead><tbody>
    ${rows.map((m) => `<tr><td>${dt(m.created_at)}</td><td><b>${esc(m.product)}</b></td><td><span class="badge ${m.qty > 0 ? "ok" : m.kind === "sale" ? "info" : "warn"}">${m.kind_text}</span></td>
      <td class="num"><b>${m.qty > 0 ? "+" : ""}${qty(m.qty, m.unit)}</b></td><td class="num hide-m">${money(m.cost_price)}</td><td class="num hide-m">${money(m.sum)}</td>
      <td class="hide-m muted">${[m.kind === "transfer" && m.receiver ? "olib ketdi: " + m.receiver : m.supplier, m.note, m.sale_no ? "Chek № " + m.sale_no : ""].filter(Boolean).map(esc).join(" · ")}</td><td class="hide-m faint">${esc(m.user)}</td></tr>`).join("")}</tbody></table>`
    : `<div class="empty">${icon("in")}Yozuv yo'q</div>`;
}

async function pick(kind) {
  const { modal, h } = await import("../core.js");
  const products = await api("/api/products");
  const body = h(`<div class="stack"><div class="input-wrap">${icon("search")}<input class="input" id="s" placeholder="Tovarni qidiring"></div><div id="l" style="max-height:55vh;overflow:auto"></div></div>`);
  const m = modal({ title: { in: `Kirim (${locName(state.loc)}): tovarni tanlang`, writeoff: `Hisobdan chiqarish (${locName(state.loc)}): tovarni tanlang`,
    transfer: giveMode() ? "Do'konga berish: tovarni tanlang" : "Ko'chirish: tovarni tanlang" }[kind], body });
  const draw = () => {
    const s = $("#s", body).value.toLowerCase();
    $("#l", body).innerHTML = `<table class="t"><tbody>${products.filter((p) => !s || p.name.toLowerCase().includes(s) || String(p.plu) === s)
      .map((p) => `<tr class="click" data-id="${p.id}"><td><b>${esc(p.name)}</b></td><td class="num">${locName(oneLoc() || state.loc).toLowerCase()}da ${qty(stk(p, oneLoc() || state.loc), p.unit)}</td></tr>`).join("")}</tbody></table>`;
    $$("tr[data-id]", body).forEach((tr) => (tr.onclick = () => {
      m.close();
      const p = products.find((x) => x.id === Number(tr.dataset.id));
      const show = () => { const k = root && $("#k", root); if (k && k.value && k.value !== kind) k.value = kind; load(); };   // yozuv darrov ko'rinsin
      kind === "transfer" ? transferDialog(p, show) : stockDialog(p, kind, show);
    }));
  };
  $("#s", body).oninput = draw;
  $("#s", body).onkeydown = (e) => { if (e.key === "Enter") $("tr[data-id]", body)?.click(); };
  draw();
}
