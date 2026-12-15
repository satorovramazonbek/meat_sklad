import { $, $$, api, barChart, daysAgo, esc, fail, icon, money, qty, som, state, today } from "../core.js";

let root;
export default {
  async render(el, { actions }) {
    root = el;
    actions.innerHTML = `<button class="btn" id="xl">${icon("excel")} Excel</button>`;
    $("#xl", actions).onclick = exportXlsx;
    el.innerHTML = `<div class="card pad row">
        <input class="input" type="date" id="d1" style="width:auto" value="${daysAgo(6)}"><span class="muted">—</span><input class="input" type="date" id="d2" style="width:auto" value="${today()}">
        <div class="seg" id="qd"><button data-d="1">Bugun</button><button data-d="7" class="on">7 kun</button><button data-d="30">30 kun</button><button data-d="m">Shu oy</button></div></div>
      <div id="out" class="mt"></div>`;
    $$("#qd button", el).forEach((b) => (b.onclick = () => {
      const d = b.dataset.d;
      $("#d1", el).value = d === "m" ? today().slice(0, 8) + "01" : daysAgo(Number(d) - 1);
      $("#d2", el).value = today();
      $$("#qd button", el).forEach((x) => x.classList.toggle("on", x === b));
      load();
    }));
    ["#d1", "#d2"].forEach((s) => ($(s, el).onchange = load));
    await load();
  },
};

async function load() {
  const r = await api(`/api/reports/summary?date_from=${$("#d1", root).value}&date_to=${$("#d2", root).value}&location=${state.loc}`);
  const s = r.summary;
  $("#out", root).innerHTML = `
    <div class="grid g4">
      <div class="card stat"><div class="lbl"><span class="ic">${icon("chart")}</span>Savdo</div><div class="val">${som(s.revenue)}</div><div class="sub">${s.count} ta chek · o'rtacha ${money(s.avg_check)}</div></div>
      <div class="card stat"><div class="lbl"><span class="ic info">${icon("wallet")}</span>Foyda</div><div class="val">${som(s.profit)}</div><div class="sub">tannarx ${money(s.cost)}${s.discount ? " · chegirma " + money(s.discount) : ""}</div></div>
      <div class="card stat"><div class="lbl"><span class="ic ok">${icon("cash")}</span>Kassaga tushum</div><div class="val">${som(s.cash_in + s.card_in)}</div>
        <div class="sub">Naqd ${money(s.cash_in)} · Karta ${money(s.card_in)}</div></div>
      <div class="card stat"><div class="lbl"><span class="ic bad">${icon("debt")}</span>Qarzga berildi</div><div class="val" style="color:var(--bad)">${som(s.debt)}</div>
        <div class="sub">qaytarildi: ${money(s.debt_paid_cash + s.debt_paid_card)} · jami qarz ${money(r.total_debt)}</div></div>
    </div>
    <div class="grid g3 mt">
      <div class="card stat"><div class="lbl">${icon("cash")} Sotuvda naqd</div><div class="val">${money(s.cash)}</div></div>
      <div class="card stat"><div class="lbl">${icon("card")} Sotuvda karta</div><div class="val">${money(s.card)}</div></div>
      <div class="card stat"><div class="lbl">${icon("scale")} Sotilgan go'sht</div><div class="val">${qty(s.kg_sold, "kg")}</div></div>
    </div>
    <div class="card mt"><div class="card-h"><h3>Kunlar bo'yicha</h3></div><div style="padding:10px 14px">${barChart(r.by_day)}</div></div>
    <div class="grid g-side mt">
      <div class="card"><div class="card-h"><h3>Tovarlar bo'yicha</h3></div><div class="table-wrap">
        ${r.by_product.length ? `<table class="t"><thead><tr><th>Tovar</th><th class="num">Miqdor</th><th class="num">Summa</th><th class="num">Foyda</th></tr></thead><tbody>
        ${r.by_product.map((p) => `<tr><td>${esc(p.name)}</td><td class="num">${qty(p.qty, p.unit)}</td><td class="num"><b>${money(p.total)}</b></td><td class="num" style="color:${p.profit >= 0 ? "var(--ok)" : "var(--bad)"}">${money(p.profit)}</td></tr>`).join("")}</tbody></table>`
        : '<div class="empty">Ma\'lumot yo\'q</div>'}</div></div>
      <div class="card"><div class="card-h"><h3>Sotuvchilar</h3></div>
        ${r.by_user.length ? `<div class="table-wrap"><table class="t"><tbody>${r.by_user.map((u) => `<tr><td>${esc(u.name)}</td><td class="num muted">${u.count} chek</td><td class="num"><b>${money(u.total)}</b></td></tr>`).join("")}</tbody></table></div>` : '<div class="empty">—</div>'}
        <div class="card-h" style="border-top:1px solid var(--border)"><h3>Kunlik jadval</h3></div><div class="table-wrap" style="max-height:320px"><table class="t"><thead><tr><th>Kun</th><th class="num">Naqd</th><th class="num">Karta</th><th class="num">Qarz</th></tr></thead><tbody>
        ${r.by_day.slice().reverse().map((d) => `<tr><td>${d.date.slice(8)}.${d.date.slice(5, 7)}</td><td class="num">${money(d.cash)}</td><td class="num">${money(d.card)}</td><td class="num">${money(d.debt)}</td></tr>`).join("")}</tbody></table></div></div>
    </div>`;
}

async function exportXlsx() {
  try {
    const res = await api(`/api/reports/export.xlsx?date_from=${$("#d1", root).value}&date_to=${$("#d2", root).value}`, { raw: true });
    const blob = await res.blob();
    const name = `hisobot_${$("#d1", root).value}_${$("#d2", root).value}.xlsx`;
    if (window.pywebview && window.pywebview.api.save_file) {
      const b64 = await new Promise((ok) => { const fr = new FileReader(); fr.onload = () => ok(fr.result.split(",")[1]); fr.readAsDataURL(blob); });
      const r = await window.pywebview.api.save_file(name, b64);
      if (r && r.path) (await import("../core.js")).toast("Saqlandi: " + r.path, "ok");
      return;
    }
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob); a.download = name; a.click();
  } catch (e) { fail(e); }
}
