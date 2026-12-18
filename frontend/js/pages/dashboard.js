// Bosh sahifa (CEO dashboard): biznesning hozirgi holati — savdo, TOP tovarlar, ombor, dinamika.
// Hammasi /api/reports/overview dan (haqiqiy baza), tanlangan joy (do'kon / sklad) bo'yicha.
import { $, $$, api, colChart, delta, errorBox, esc, icon, isAdmin, locName, money, oneLoc, perDay, qty, shortNum, skeleton, som, state } from "../core.js";

let chartGroup = localStorage.getItem("dashChart") || "day";

export default {
  async render(el, { actions }) {
    actions.innerHTML = `<button class="btn icon" id="rf" title="Yangilash">${icon("refresh")}</button>`;
    $("#rf", actions).onclick = () => this.render(el, { actions });
    el.innerHTML = skeleton(4) + `<div class="mt">${skeleton(2)}</div>`;
    let o, both = "", devs = null;
    try {
      [o, devs] = await Promise.all([api("/api/reports/overview?location=" + state.loc),
        isAdmin() ? api("/api/sync/devices").catch(() => null) : null]);
      // Egasi uchun: ikkala joy bugun — har biri alohida kartada (bosilsa o'sha joyga o'tadi)
      if (isAdmin() && !oneLoc() && !state.user.location) {
        const other = state.loc === "shop" ? "sklad" : "shop";
        const ot = (await api("/api/reports/overview?location=" + other)).periods.today;
        const card = (l, t) => `<button type="button" class="card stat loc-card ${l === state.loc ? "on" : ""}" data-l="${l}">
          <div class="lbl"><span class="badge loc-${l}">${locName(l)}</span> bugun</div><div class="val">${som(t.revenue)}</div>
          <div class="sub">${t.count} ta chek${t.profit != null ? ` · foyda ${money(t.profit)}` : ""}</div></button>`;
        both = `<div class="grid g2 loc-cards">${["shop", "sklad"].map((l) => card(l, l === state.loc ? o.periods.today : ot)).join("")}</div>`;
      }
    } catch (e) {
      el.innerHTML = errorBox(e);
      $("[data-retry]", el).onclick = () => this.render(el, { actions });
      return;
    }
    const P = o.periods, admin = isAdmin();
    const kpi = (title, p, hint, ic) => `<div class="card stat kpi">
      <div class="lbl"><span class="ic ${ic}">${icon("chart")}</span>${title}</div>
      <div class="val">${som(p.revenue)}</div>
      <div class="sub">${p.count} ta chek · o'rtacha ${money(p.avg_check)}</div>
      <div class="kpi-d">${delta(p.change.revenue, hint)}</div></div>`;
    const st = o.stock;
    el.innerHTML = `${both}
      <h2 class="sec-h">${icon("chart")} Savdo <span class="faint">· ${locName(state.loc)}</span></h2>
      <div class="grid g4">
        ${kpi("Bugun", P.today, "kechaga nisbatan", "")}
        ${kpi("Kecha", P.yesterday, "oldingi kunga", "info")}
        ${kpi("Shu hafta", P.week, "o'tgan haftaning shu kunlariga", "ok")}
        ${kpi("Shu oy", P.month, "o'tgan oyning shu kunlariga", "warn")}
      </div>
      <div class="grid g4 mt mini dash-mini">
        ${admin ? `<div class="card stat"><div class="lbl">Bugungi foyda</div><div class="val">${som(P.today.profit)}</div><div class="sub">${delta(P.today.change.profit, "kechaga")}</div></div>
          <div class="card stat"><div class="lbl">Oylik foyda</div><div class="val">${som(P.month.profit)}</div><div class="sub">${delta(P.month.change.profit, "o'tgan oyga")}</div></div>
          <a class="card stat" href="#/expenses"><div class="lbl">Shu oy xarajat</div><div class="val sm" style="color:var(--bad)">${money(P.month.expenses || 0)}</div><div class="sub">sof foyda <b>${money(P.month.net ?? P.month.profit)}</b></div></a>` : ""}
        <div class="card stat"><div class="lbl">Bugun kassaga</div><div class="val sm">${money(P.today.cash_in ?? P.today.cash)} <span class="faint">naqd</span></div>
          <div class="sub">karta ${money(P.today.card_in ?? P.today.card)}${P.today.transfer || P.today.other ? ` · o'tkazma/boshqa ${money((P.today.transfer || 0) + (P.today.other || 0))}` : ""} · qarzga ${money(P.today.debt)}${P.today.debt_paid ? ` · qarzdan qaytdi ${money(P.today.debt_paid)}` : ""}${P.today.refund_cash || P.today.refund_card ? ` · qaytarib berildi ${money((P.today.refund_cash || 0) + (P.today.refund_card || 0))}` : ""}</div></div>
        <a class="card stat" href="#/customers"><div class="lbl">Xaridorlar qarzi</div><div class="val" style="color:var(--bad)">${som(o.total_debt)}</div><div class="sub">batafsil →</div></a>
        ${P.today.returns ? `<a class="card stat" href="#/sales"><div class="lbl">${icon("refresh")} Bugun qaytarildi</div><div class="val sm" style="color:var(--bad)">${money(P.today.returns)}</div>
          <div class="sub">${P.today.returns_count} ta · sotuv ${money(P.today.gross)} → sof ${money(P.today.revenue)}</div></a>` : ""}
        ${devCard(devs)}
      </div>

      <div class="card mt">
        <div class="card-h"><h3>Savdo dinamikasi</h3><span class="sp"></span>
          <div class="seg" id="cg"><button data-g="day">Kunlik</button><button data-g="week">Haftalik</button><button data-g="month">Oylik</button></div></div>
        <div class="cpad" id="chart"></div>
      </div>

      <div class="grid g-side mt">
        <div class="card"><div class="card-h"><h3>TOP 10 tovar</h3><span class="faint">oxirgi 30 kun</span></div>
          ${o.top.length ? `<div class="rank-list">${o.top.map((x) => `<div class="rank-row">
              <span class="rk ${x.rank <= 3 ? "r" + x.rank : ""}">${x.rank}</span>
              <div class="rk-main"><b>${esc(x.name)}</b><div class="rk-bar"><i style="width:${Math.max(2, x.share)}%"></i></div>
                <span class="faint">${qty(x.qty, x.unit)} · kuniga ${perDay(x.velocity, x.unit)}</span></div>
              <div class="rk-sum"><b>${money(x.total)}</b><span class="faint">${String(x.share).replace(".", ",")}%</span></div></div>`).join("")}</div>`
            : `<div class="empty">${icon("receipt")}30 kunda sotuv yo'q</div>`}
        </div>
        <div class="card"><div class="card-h"><h3>Ombor</h3><a class="btn sm" href="#/products">Tovarlar</a></div>
          <div class="stock-sum">
            <div><span class="faint">Tovarlar</span><b>${st.products}</b></div>
            <div><span class="faint">Qoldiq</span><b>${qty(st.kg, "kg")}${st.pcs ? ` · ${money(st.pcs)} dona` : ""}</b></div>
            ${admin ? `<div><span class="faint">Qiymati (tannarx)</span><b>${shortNum(st.value)} so'm</b></div>` : ""}
          </div>
          <div class="stock-flags">
            <span class="flag bad">${icon("alert")} Tugagan: <b>${st.out_count}</b></span>
            <span class="flag warn">Kam qolgan: <b>${st.low_count}</b></span>
            <span class="flag warn">Tez tugayapti: <b>${st.fast_count}</b></span>
          </div>
          ${alertList("Tugagan", st.out, "bad", (x) => "qoldiq 0")}
          ${alertList("Kam qolgan", st.low, "warn", (x) => `${qty(x.stock, x.unit)} <span class="faint">/ min ${qty(x.min_stock, x.unit)}</span>`)}
          ${alertList("Tez sotilyapti, zaxira kamaymoqda", st.fast, "warn", (x) => `${qty(x.stock, x.unit)} · <b>~${String(x.days_left).replace(".", ",")} kunga</b>`)}
          ${!st.out_count && !st.low_count && !st.fast_count ? `<div class="empty">${icon("check")}Hamma tovar yetarli</div>` : ""}
        </div>
      </div>`;
    const drawChart = () => {
      const c = o.charts[chartGroup];
      $$("#cg button", el).forEach((b) => b.classList.toggle("on", b.dataset.g === chartGroup));
      const hint = { day: "kechaga nisbatan", week: "o'tgan haftaga", month: "o'tgan oyga" }[chartGroup];
      $("#chart", el).innerHTML = `<div class="row" style="justify-content:space-between;margin-bottom:8px">
          <span class="muted">${{ day: "Oxirgi 30 kun", week: "Oxirgi 12 hafta", month: "Oxirgi 12 oy" }[chartGroup]} · jami <b>${som(c.rows.reduce((s, r) => s + r.total, 0))}</b></span>
          ${delta(c.growth, hint)}</div>${colChart(c.rows, { group: chartGroup })}`;
    };
    $$("#cg button", el).forEach((b) => (b.onclick = () => { chartGroup = b.dataset.g; localStorage.setItem("dashChart", chartGroup); drawChart(); }));
    drawChart();
    $$(".loc-card", el).forEach((b) => (b.onclick = () => { if (b.dataset.l !== state.loc) document.querySelector(`#locsw button[data-l="${b.dataset.l}"]`)?.click(); }));
  },
};

// Do'kon kompyuteri (exe) server bilan oxirgi qachon bog'langan — ulanmay qolsa CEO darrov ko'rsin
function devCard(d) {
  if (!d) return "";
  const ago = (iso) => { const m = Math.round((Date.now() - new Date(iso)) / 60000); return m < 1 ? "hozir" : m < 60 ? `${m} daqiqa oldin` : m < 1440 ? `${Math.round(m / 60)} soat oldin` : `${Math.round(m / 1440)} kun oldin`; };
  if (d.self) {   // kompyuterning o'zi
    const ok = d.self.last_ok && !d.self.last_error;
    return `<a class="card stat" href="#/events"><div class="lbl">${icon("refresh")} Server bilan aloqa</div>
      <div class="val sm" style="color:${ok ? "var(--ok)" : "var(--bad)"}">${d.self.last_ok ? ago(d.self.last_ok) : "ulanmagan"}</div>
      <div class="sub">${d.self.last_error ? esc(d.self.last_error).slice(0, 80) : "jurnal →"}</div></a>`;
  }
  const x = (d.items || []).filter((i) => i.device_id !== "eski-versiya")[0] || (d.items || [])[0];
  if (!x) return `<div class="card stat"><div class="lbl">${icon("alert")} Do'kon kompyuteri</div><div class="val sm" style="color:var(--bad)">ulanmagan</div><div class="sub">exe hali serverga ulanmagan</div></div>`;
  const late = Date.now() - new Date(x.last_seen) > 3 * 3600 * 1000;
  return `<a class="card stat" href="#/events"><div class="lbl">${icon(late ? "alert" : "check")} Do'kon kompyuteri</div>
    <div class="val sm" style="color:${late ? "var(--bad)" : "var(--ok)"}">${ago(x.last_seen)}</div>
    <div class="sub">oxirgi aloqa · v${esc(x.version || "?")}${(d.items || []).length > 1 ? ` · ${d.items.length} qurilma` : ""}</div></a>`;
}

function alertList(title, rows, cls, right) {
  if (!rows.length) return "";
  return `<div class="alert-list ${cls}"><div class="al-h">${esc(title)}</div>${rows.map((x) =>
    `<div class="al-row"><span>${esc(x.name)}</span><span class="num">${right(x)}</span></div>`).join("")}</div>`;
}
