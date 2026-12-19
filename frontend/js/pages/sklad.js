// Sotuvchining «Sklad» bo'limi: skladdagi tovarlar, do'konga berish, yarim tayyor mahsulot uchun tovar berish.
// Kirim (skladga tovar kiritish) — administratorda. Tannarx ko'rinmaydi.
import { $, $$, api, daysAgo, dt, errorBox, esc, icon, qty, skeleton, state, stk, today } from "../core.js";
import { produceDialog, transferDialog } from "./products.js";

let root, tab = "stock", items = [];

export default {
  async render(el, { actions }) {
    root = el;
    actions.innerHTML = `<button class="btn" id="mk">${icon("meat")} Yarim tayyorga berish</button><button class="btn primary" id="tr">${icon("out")} Do'konga berish</button>`;
    $("#mk", actions).onclick = () => produceDialog(null, () => { tab = "hist"; draw(); },
      { loc: "sklad", outLoc: "shop", chooseOut: true, title: "Yarim tayyor mahsulot uchun skladdan berish" });
    $("#tr", actions).onclick = () => pick();
    el.innerHTML = `<div class="tabs"><button data-t="stock">${icon("box")} Skladdagi tovarlar</button><button data-t="hist">${icon("history")} Berilganlar tarixi</button></div><div id="tb"></div>`;
    $$(".tabs button", el).forEach((b) => (b.onclick = () => { tab = b.dataset.t; draw(); }));
    await draw();
  },
};

async function draw() {
  $$(".tabs button", root).forEach((b) => b.classList.toggle("on", b.dataset.t === tab));
  const box = $("#tb", root);
  box.innerHTML = `<div class="card">${skeleton(3)}</div>`;
  try {
    tab === "stock" ? await drawStock(box) : await drawHist(box);
  } catch (e) { box.innerHTML = errorBox(e); }
}

async function drawStock(box) {
  items = (await api("/api/products?location=sklad")).filter((p) => !p.semi || stk(p, "sklad") > 0);
  box.innerHTML = `<div class="card"><div class="card-h"><div class="input-wrap" style="max-width:320px">${icon("search")}<input class="input" id="q" placeholder="Tovarni qidiring"></div>
      <span class="sp"></span><span class="muted">${items.length} ta tovar</span></div><div class="table-wrap" id="l"></div></div>`;
  const list = () => {
    const s = $("#q", box).value.trim().toLowerCase();
    const rows = items.filter((p) => !s || p.name.toLowerCase().includes(s) || String(p.plu) === s);
    $("#l", box).innerHTML = rows.length ? `<table class="t"><thead><tr><th>Tovar</th><th class="num">Skladda</th><th class="num">Do'konda</th><th></th></tr></thead><tbody>
      ${rows.map((p) => `<tr><td><b>${esc(p.name)}</b>${p.semi ? ' <span class="badge">yarim tayyor</span>' : ""}</td>
        <td class="num"><b>${qty(stk(p, "sklad"), p.unit)}</b></td><td class="num muted">${qty(stk(p, "shop"), p.unit)}</td>
        <td class="num" style="white-space:nowrap"><button class="btn sm" data-tr="${p.id}" ${stk(p, "sklad") > 0 ? "" : "disabled"}>${icon("out")}<span class="hide-m"> Do'konga</span></button></td></tr>`).join("")}</tbody></table>`
      : `<div class="empty">${icon("box")}Skladda tovar yo'q</div>`;
    $$("[data-tr]", box).forEach((b) => (b.onclick = () => give(items.find((x) => x.id === Number(b.dataset.tr)))));
  };
  $("#q", box).oninput = list;
  list();
}

function give(p) {
  transferDialog(p, () => draw(), { fixedFrom: "sklad" });
}

async function pick() {
  if (!items.length) items = await api("/api/products?location=sklad");
  const { modal, h } = await import("../core.js");
  const body = h(`<div class="stack"><div class="input-wrap">${icon("search")}<input class="input" id="s" placeholder="Tovarni qidiring"></div><div id="l" style="max-height:55vh;overflow:auto"></div></div>`);
  const m = modal({ title: "Do'konga berish: tovarni tanlang", body });
  const drawL = () => {
    const s = $("#s", body).value.toLowerCase();
    $("#l", body).innerHTML = `<table class="t"><tbody>${items.filter((p) => stk(p, "sklad") > 0 && (!s || p.name.toLowerCase().includes(s) || String(p.plu) === s))
      .map((p) => `<tr class="click" data-id="${p.id}"><td><b>${esc(p.name)}</b></td><td class="num">skladda ${qty(stk(p, "sklad"), p.unit)}</td></tr>`).join("")
      || `<tr><td class="muted">Skladda tovar yo'q</td></tr>`}</tbody></table>`;
    $$("tr[data-id]", body).forEach((tr) => (tr.onclick = () => { m.close(); give(items.find((x) => x.id === Number(tr.dataset.id))); }));
  };
  $("#s", body).oninput = drawL;
  $("#s", body).onkeydown = (e) => { if (e.key === "Enter") $("tr[data-id]", body)?.click(); };
  drawL();
}

async function drawHist(box) {
  const p = new URLSearchParams({ date_from: daysAgo(29), date_to: today(), location: "sklad", limit: 1000 });
  const rows = (await api("/api/stock/moves?" + p)).filter((m) => ["transfer", "produce", "produce_void"].includes(m.kind));
  box.innerHTML = `<div class="card"><div class="card-h"><b>Oxirgi 30 kun</b><span class="sp"></span><span class="muted">${rows.length} ta yozuv</span></div>
    <div class="table-wrap">${rows.length ? `<table class="t"><thead><tr><th>Sana</th><th>Tovar</th><th>Nima</th><th class="num">Miqdor</th><th class="hide-m">Izoh</th><th class="hide-m">Kim</th></tr></thead><tbody>
      ${rows.map((m) => `<tr><td>${dt(m.created_at)}</td><td><b>${esc(m.product)}</b></td><td><span class="badge ${m.kind === "transfer" ? "info" : "warn"}">${esc(m.kind_text)}</span></td>
        <td class="num"><b>${qty(Math.abs(m.qty), m.unit)}</b></td><td class="hide-m muted">${esc([m.receiver ? "olib ketdi: " + m.receiver : "", m.note].filter(Boolean).join(" · "))}</td>
        <td class="hide-m faint">${esc(m.user)}</td></tr>`).join("")}</tbody></table>` : `<div class="empty">${icon("history")}Hali skladdan hech narsa berilmagan</div>`}</div></div>`;
}
