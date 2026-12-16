import { $, $$, api, barChart, esc, icon, isAdmin, locName, money, oneLoc, qty, som, state } from "../core.js";

export default {
  async render(el, { actions }) {
    actions.innerHTML = `<button class="btn" id="rf">${icon("refresh")}</button>`;
    $("#rf", actions).onclick = () => this.render(el, { actions });
    const d = await api("/api/reports/dashboard?days=14&location=" + state.loc);
    const t = d.today, y = d.yesterday;
    // Egasi uchun: bugun ikkala joy — har biri o'z kartasida (aralashmaydi); bosilsa o'sha joyga o'tadi
    let both = "";
    if (isAdmin() && !oneLoc() && !state.user.location) {
      const other = state.loc === "shop" ? "sklad" : "shop";
      const o = (await api("/api/reports/dashboard?days=1&location=" + other)).today;
      const card = (l, s) => `<button type="button" class="card stat loc-card ${l === state.loc ? "on" : ""}" data-l="${l}" style="text-align:left;cursor:pointer">
        <div class="lbl"><span class="badge loc-${l}">${locName(l)}</span> bugun</div><div class="val">${som(s.revenue)}</div>
        <div class="sub">${s.count} ta chek · foyda ${money(s.profit)} · ${qty(s.kg_sold, "kg")}</div></button>`;
      both = `<div class="grid g2" style="margin-bottom:var(--s4)">${["shop", "sklad"].map((l) => card(l, l === state.loc ? t : o)).join("")}</div>`;
    }
    const diff = y.revenue ? Math.round(((t.revenue - y.revenue) / y.revenue) * 100) : null;
    const split = (a, b, c) => { const s = a + b + c || 1; return `<div class="pay-split"><i style="width:${(a / s) * 100}%;background:var(--ok)"></i><i style="width:${(b / s) * 100}%;background:var(--info)"></i><i style="width:${(c / s) * 100}%;background:var(--bad)"></i></div>`; };
    el.innerHTML = `${both}
      <div class="grid g4">
        <div class="card stat"><div class="lbl"><span class="ic">${icon("chart")}</span>Bugungi savdo</div><div class="val">${som(t.revenue)}</div>
          <div class="sub">${t.count} ta chek${diff !== null ? ` · kechaga nisbatan <b style="color:${diff >= 0 ? "var(--ok)" : "var(--bad)"}">${diff >= 0 ? "+" : ""}${diff}%</b>` : ""}</div>
          ${split(t.cash, t.card, t.debt)}
          <div class="legend"><span><b style="background:var(--ok)"></b>Naqd ${money(t.cash)}</span><span><b style="background:var(--info)"></b>Karta ${money(t.card)}</span><span><b style="background:var(--bad)"></b>Qarz ${money(t.debt)}</span></div></div>
        <div class="card stat"><div class="lbl"><span class="ic ok">${icon("cash")}</span>Kassaga tushdi (bugun)</div><div class="val">${som(t.cash_in + t.card_in)}</div>
          <div class="sub">Naqd ${money(t.cash_in)} · Karta ${money(t.card_in)}</div>
          <div class="sub">shundan qarz to'lovlari: ${money(t.debt_paid_cash + t.debt_paid_card)}</div></div>
        ${isAdmin() ? `<div class="card stat"><div class="lbl"><span class="ic info">${icon("wallet")}</span>Bugungi foyda</div><div class="val">${som(t.profit)}</div>
          <div class="sub">Sotilgan: ${qty(t.kg_sold, "kg")} · o'rtacha chek ${money(t.avg_check)}</div></div>`
        : `<div class="card stat"><div class="lbl"><span class="ic info">${icon("scale")}</span>Sotilgan go'sht</div><div class="val">${qty(t.kg_sold, "kg")}</div><div class="sub">o'rtacha chek ${money(t.avg_check)}</div></div>`}
        <a class="card stat" href="#/customers" style="text-decoration:none;color:inherit"><div class="lbl"><span class="ic bad">${icon("debt")}</span>Xaridorlar qarzi</div>
          <div class="val" style="color:var(--bad)">${som(d.total_debt)}</div><div class="sub">Ombor: ${qty(d.stock_kg, "kg")}${isAdmin() ? " · " + money(d.stock_value) + " so'm" : ""}</div></a>
      </div>
      <div class="grid g-side mt">
        <div class="card"><div class="card-h"><h3>Oxirgi 14 kun savdosi</h3></div><div style="padding:10px 14px">${barChart(d.chart)}</div></div>
        <div class="card"><div class="card-h"><h3>Bugun eng ko'p sotilgan</h3></div>
          ${d.top.length ? `<table class="t"><tbody>${d.top.map((r) => `<tr><td>${esc(r.name)}</td><td class="num muted">${qty(r.qty, r.unit)}</td><td class="num"><b>${money(r.total)}</b></td></tr>`).join("")}</tbody></table>`
            : `<div class="empty">${icon("receipt")}Bugun hali sotuv yo'q</div>`}</div>
      </div>
      <div class="card mt"><div class="card-h"><h3>${icon("alert")} Kam qolgan tovarlar</h3><a class="btn sm" href="#/products">Tovarlar</a></div>
        ${d.low.length ? `<table class="t"><tbody>${d.low.map((p) => `<tr><td>${esc(p.name)}</td><td class="num"><span class="badge ${p.stock <= 0 ? "bad" : "warn"}">${p.stock <= 0 ? "tugagan" : qty(p.stock, p.unit)}</span></td><td class="num faint hide-m">${Number(p.min_stock) > 0 ? "minimal: " + qty(p.min_stock, p.unit) : ""}</td></tr>`).join("")}</tbody></table>`
          : `<div class="empty">${icon("check")}Hammasi yetarli</div>`}</div>`;
    $$(".loc-card", el).forEach((b) => (b.onclick = () => { if (b.dataset.l !== state.loc) document.querySelector(`#locsw button[data-l="${b.dataset.l}"]`)?.click(); }));
  },
};
