// Statistika (CEO): tanlangan sana oralig'i bo'yicha batafsil tahlil — hammasi /api/reports/stats dan.
// Sana filtri barcha bloklarga ta'sir qiladi; oldingi teng davr bilan solishtiriladi.
import { $, $$, api, colChart, daysAgo, delta, errorBox, esc, fail, icon, locName, money, perDay, qty, skeleton, som, state, today } from "../core.js";

let root, group = "", productId = 0, stockFilter = "bad", last = null;
const Q = [["1", "Bugun"], ["7", "7 kun"], ["30", "30 kun"], ["m", "Shu oy"], ["pm", "O'tgan oy"], ["90", "90 kun"]];

export default {
  async render(el, { actions }) {
    root = el;
    actions.innerHTML = `<button class="btn" id="xl">${icon("excel")} <span class="hide-m">Excel</span></button>`;
    $("#xl", actions).onclick = exportXlsx;
    el.innerHTML = `<div class="card pad stack filters">
        <div class="seg scroll" id="qd">${Q.map(([d, n]) => `<button data-d="${d}" class="${d === "30" ? "on" : ""}">${n}</button>`).join("")}</div>
        <div class="row nowrap"><input class="input" type="date" id="d1" value="${daysAgo(29)}"><span class="muted">—</span><input class="input" type="date" id="d2" value="${today()}"></div>
        <div class="row"><span class="muted">Guruhlash:</span><div class="seg" id="gr"><button data-g="">Avto</button><button data-g="day">Kun</button><button data-g="week">Hafta</button><button data-g="month">Oy</button></div></div>
      </div><div id="out" class="mt"></div>`;
    $$("#qd button", el).forEach((b) => (b.onclick = () => {
      const d = b.dataset.d, now = new Date();
      if (d === "m") { $("#d1", el).value = today().slice(0, 8) + "01"; $("#d2", el).value = today(); }
      else if (d === "pm") {
        const a = new Date(now.getFullYear(), now.getMonth() - 1, 1), z = new Date(now.getFullYear(), now.getMonth(), 0);
        $("#d1", el).value = a.toLocaleDateString("sv-SE"); $("#d2", el).value = z.toLocaleDateString("sv-SE");
      } else { $("#d1", el).value = daysAgo(Number(d) - 1); $("#d2", el).value = today(); }
      $$("#qd button", el).forEach((x) => x.classList.toggle("on", x === b));
      load();
    }));
    ["#d1", "#d2"].forEach((s) => ($(s, el).onchange = () => { $$("#qd button", el).forEach((x) => x.classList.remove("on")); load(); }));
    const setG = () => $$("#gr button", el).forEach((b) => b.classList.toggle("on", b.dataset.g === group));
    $$("#gr button", el).forEach((b) => (b.onclick = () => { group = b.dataset.g; setG(); load(); }));
    setG();
    await load();
  },
};

async function load() {
  const out = $("#out", root);
  const d1 = $("#d1", root).value, d2 = $("#d2", root).value;
  if (!d1 || !d2 || d1 > d2) { out.innerHTML = errorBox("Sana oralig'ini to'g'ri tanlang"); $("[data-retry]", out).onclick = load; return; }
  out.innerHTML = skeleton(4) + `<div class="mt">${skeleton(2)}</div>`;
  try {
    last = await api(`/api/reports/stats?date_from=${d1}&date_to=${d2}&location=${state.loc}&group=${group}${productId ? "&product_id=" + productId : ""}`);
  } catch (e) { out.innerHTML = errorBox(e); $("[data-retry]", out).onclick = load; return; }
  draw();
}

const GN = { day: "kunlik", week: "haftalik", month: "oylik" };
const fmtD = (s) => s.slice(8, 10) + "." + s.slice(5, 7) + "." + s.slice(0, 4);

function draw() {
  const r = last, s = r.summary, c = r.change, out = $("#out", root);
  const prevHint = `oldingi ${r.days} kunga`;
  const k = (title, val, ch, sub, cls = "") => `<div class="card stat kpi"><div class="lbl">${title}</div><div class="val ${cls}">${val}</div>
    ${sub ? `<div class="sub">${sub}</div>` : ""}<div class="kpi-d">${delta(ch, prevHint)}</div></div>`;
  const ST = { out: ["bad", "Tugagan"], low: ["warn", "Kam qolgan"], fast: ["warn", "Tez tugayapti"], ok: ["ok", "Yetarli"] };
  const stockRows = r.stock.filter((x) => stockFilter === "all" || x.status !== "ok")
    .sort((a, b) => ["out", "low", "fast", "ok"].indexOf(a.status) - ["out", "low", "fast", "ok"].indexOf(b.status) || b.velocity - a.velocity);
  const prods = r.stock.slice().sort((a, b) => a.name.localeCompare(b.name));
  out.innerHTML = `
    <p class="muted period-l">${locName(state.loc)} · ${fmtD(r.from)} — ${fmtD(r.to)} (${r.days} kun) · ${GN[r.group]} ko'rinish</p>
    <div class="grid g4">
      ${k("Savdo", som(s.revenue), c.revenue, `oldingi davr: ${money(r.prev.revenue)}`)}
      ${k("Cheklar soni", s.count, c.count, `kuniga o'rtacha ${String(Math.round((s.count / r.days) * 10) / 10).replace(".", ",")}`)}
      ${k("O'rtacha chek", som(s.avg_check), c.avg_check, "")}
      ${k("Foyda", som(s.profit), c.profit, `tannarx ${money(s.cost)}${s.discount ? " · chegirma " + money(s.discount) : ""}`)}
    </div>
    <div class="grid g4 mt mini">
      <div class="card stat"><div class="lbl">${icon("cash")} Naqd</div><div class="val sm">${money(s.cash)}</div></div>
      <div class="card stat"><div class="lbl">${icon("card")} Karta</div><div class="val sm">${money(s.card)}</div>${s.transfer || s.other ? `<div class="sub">+ o'tkazma ${money(s.transfer)} · boshqa ${money(s.other)}</div>` : ""}</div>
      <div class="card stat"><div class="lbl">${icon("debt")} Qarzga berildi</div><div class="val sm" style="color:var(--bad)">${money(s.debt)}</div>
        <div class="sub">qaytarildi ${money(s.debt_paid ?? s.debt_paid_cash + s.debt_paid_card)}</div></div>
      <div class="card stat"><div class="lbl">${icon("scale")} Sotilgan go'sht</div><div class="val sm">${qty(s.kg_sold, "kg")}</div><div class="sub">${delta(c.kg_sold)}</div></div>
    </div>
    ${r.expenses ? `<div class="grid g4 mt mini">
      <a class="card stat" href="#/expenses"><div class="lbl">${icon("wallet")} Xarajatlar</div><div class="val sm" style="color:var(--bad)">${money(r.expenses.cash_out)}</div>
        <div class="sub">avans ${money(r.expenses.advance)} · oylik ${money(r.expenses.salary)}</div></a>
      <div class="card stat"><div class="lbl">Boshqa xarajat</div><div class="val sm">${money(r.expenses.other)}</div><div class="sub">ushlab qolindi ${money(r.expenses.deduct)}</div></div>
      <div class="card stat"><div class="lbl">Sof foyda</div><div class="val sm" style="color:${r.net < 0 ? "var(--bad)" : "var(--ok)"}">${money(r.net)}</div>
        <div class="sub">foyda − xarajat · oldingi ${money(r.prev_net)}</div></div>
      <div class="card stat"><div class="lbl">Sof foyda ulushi</div><div class="val sm">${s.revenue ? Math.round((r.net / s.revenue) * 1000) / 10 : 0}%</div><div class="sub">savdoga nisbatan</div></div>
    </div>` : ""}

    <div class="card mt"><div class="card-h"><h3>Savdo dinamikasi</h3><span class="sp"></span>${delta(r.growth, { day: "oldingi kunga", week: "oldingi haftaga", month: "oldingi oyga" }[r.group])}</div>
      <div class="cpad">${colChart(r.series, { group: r.group })}</div></div>

    <div class="grid g2 mt">
      <div class="card"><div class="card-h"><h3>TOP 10 tovar</h3></div>
        ${r.top.length ? `<div class="rank-list">${r.top.map((x) => `<div class="rank-row">
            <span class="rk ${x.rank <= 3 ? "r" + x.rank : ""}">${x.rank}</span>
            <div class="rk-main"><b>${esc(x.name)}${rankMove(x)}</b><div class="rk-bar"><i style="width:${Math.max(2, x.share)}%"></i></div>
              <span class="faint">${qty(x.qty, x.unit)} · kuniga ${perDay(x.velocity, x.unit)}</span></div>
            <div class="rk-sum"><b>${money(x.total)}</b><span class="faint">${String(x.share).replace(".", ",")}%</span></div></div>`).join("")}</div>`
          : `<div class="empty">${icon("receipt")}Bu davrda sotuv yo'q</div>`}</div>
      <div class="card"><div class="card-h"><h3>Eng kam sotilganlar</h3></div>
        ${r.least.length ? `<div class="table-wrap"><table class="t"><thead><tr><th>Tovar</th><th class="num">Miqdor</th><th class="num">Summa</th></tr></thead><tbody>
          ${r.least.map((x) => `<tr><td>${esc(x.name)}${x.total ? "" : ' <span class="badge bad">sotilmadi</span>'}</td><td class="num">${qty(x.qty, x.unit)}</td><td class="num">${money(x.total)}</td></tr>`).join("")}</tbody></table></div>`
          : `<div class="empty">Tovar yo'q</div>`}</div>
    </div>

    <div class="card mt"><div class="card-h"><h3>Mahsulot bo'yicha dinamika</h3><span class="sp"></span>
        <select class="input" id="pp" style="width:auto;max-width:100%"><option value="0">— tovarni tanlang —</option>${prods.map((p) => `<option value="${p.id}" ${p.id === productId ? "selected" : ""}>${esc(p.name)}</option>`).join("")}</select></div>
      <div class="cpad">${r.product ? (() => {
        const ps = r.product.series, tq = ps.reduce((a, b) => a + b.qty, 0), tt = ps.reduce((a, b) => a + b.total, 0);
        return `<div class="row" style="gap:18px;margin-bottom:8px"><span>Sotildi: <b>${qty(tq, r.product.unit)}</b></span><span>Summa: <b>${som(tt)}</b></span><span class="muted">kuniga ${perDay(tq / r.days, r.product.unit)}</span></div>
          ${colChart(ps, { key: "qty", group: r.group, unit: r.product.unit === "kg" ? "kg" : "dona", fmt: (v) => String(Math.round(v * 1000) / 1000).replace(".", ",") })}`;
      })() : `<div class="empty">Tovarni tanlang — shu davrdagi sotuvlari ${GN[r.group]} grafikda ko'rinadi</div>`}</div></div>

    <div class="card mt"><div class="card-h"><h3>Ombor qoldiqlari tahlili</h3><span class="sp"></span>
        <div class="seg" id="sf"><button data-f="bad">Muammoli</button><button data-f="all">Hammasi</button></div></div>
      ${stockRows.length ? `<div class="table-wrap"><table class="t"><thead><tr><th>Tovar</th><th class="num">Qoldiq</th><th class="num">Sotildi</th><th class="num">Kuniga</th><th class="num">Yetadi</th><th>Holat</th></tr></thead><tbody>
        ${stockRows.map((x) => `<tr><td><b>${esc(x.name)}</b></td><td class="num">${qty(x.stock, x.unit)}</td><td class="num">${qty(x.sold, x.unit)}</td><td class="num muted">${perDay(x.velocity, x.unit)}</td>
          <td class="num">${x.days_left != null ? `~${String(x.days_left).replace(".", ",")} kun` : "—"}</td><td><span class="badge ${ST[x.status][0]}">${ST[x.status][1]}</span></td></tr>`).join("")}</tbody></table></div>`
        : `<div class="empty">${icon("check")}Muammoli tovar yo'q — hammasi yetarli</div>`}</div>

    <div class="grid g2 mt">
      <div class="card"><div class="card-h"><h3>Sotuvchilar</h3></div>
        ${r.by_user.length ? `<div class="table-wrap"><table class="t"><tbody>${r.by_user.map((u) => `<tr><td>${esc(u.name)}</td><td class="num muted">${u.count} chek</td><td class="num"><b>${money(u.total)}</b></td></tr>`).join("")}</tbody></table></div>` : '<div class="empty">Ma\'lumot yo\'q</div>'}</div>
      <div class="card"><div class="card-h"><h3>Kunlik to'lovlar</h3></div>
        <div class="table-wrap" style="max-height:320px"><table class="t"><thead><tr><th>Kun</th><th class="num">Naqd</th><th class="num">Karta</th><th class="num">Qarz</th></tr></thead><tbody>
        ${r.by_day.slice().reverse().filter((d) => d.total).map((d) => `<tr><td>${d.date.slice(8)}.${d.date.slice(5, 7)}</td><td class="num">${money(d.cash)}</td><td class="num">${money(d.card)}</td><td class="num">${money(d.debt)}</td></tr>`).join("") || '<tr><td colspan="4" class="muted">Sotuv yo\'q</td></tr>'}</tbody></table></div></div>
    </div>`;
  $("#pp", out).onchange = (e) => { productId = Number(e.target.value); load(); };
  $$("#sf button", out).forEach((b) => { b.classList.toggle("on", b.dataset.f === stockFilter); b.onclick = () => { stockFilter = b.dataset.f; draw(); }; });
}

function rankMove(x) {
  if (!x.prev_rank) return ' <span class="mv new" title="Oldingi davrda sotilmagan">yangi</span>';
  const d = x.prev_rank - x.rank;
  return d > 0 ? ` <span class="mv up" title="Oldingi davrda ${x.prev_rank}-o'rin">▲${d}</span>` : d < 0 ? ` <span class="mv down" title="Oldingi davrda ${x.prev_rank}-o'rin">▼${-d}</span>` : "";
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
