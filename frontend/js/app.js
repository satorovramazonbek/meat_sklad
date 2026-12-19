import { $, $$, api, applyTheme, canIntake, canStock, dt, esc, fail, h, icon, isAdmin, isKeeper, isTelegram, LOCS, logout, oneLoc, setLoc, state, toast } from "./core.js";
import { waitDesktop } from "./print.js";
const openService = (...a) => import("./pages/settings.js").then((m) => m.openService(...a)).catch(fail);
import { initTouch } from "./touch.js";
initTouch();

// short — pastki menyudagi qisqa nom
const PAGES = {
  dashboard: { title: "Bosh sahifa", short: "Bosh", icon: "home", loc: true, load: () => import("./pages/dashboard.js") },
  reports: { title: "Statistika", short: "Statistika", icon: "chart", loc: true, admin: true, load: () => import("./pages/reports.js") },
  pos: { title: "Kassa", short: "Kassa", icon: "cart", kbd: "F2", write: true, loc: true, load: () => import("./pages/pos.js") },
  sales: { title: "Sotuvlar", short: "Sotuvlar", icon: "receipt", loc: true, load: () => import("./pages/sales.js") },
  products: { title: "Tovarlar", short: "Tovarlar", icon: "box", loc: true, load: () => import("./pages/products.js") },
  sklad: { title: "Sklad", short: "Sklad", icon: "box", seller: true, write: true, load: () => import("./pages/sklad.js") },
  stock: { title: "Kirim, chiqim, ko'chirish", short: "Kirim", icon: "in", intake: true, write: true, loc: true, load: () => import("./pages/stock.js") },
  production: { title: "Ishlab chiqarish", short: "Ishlab ch.", icon: "meat", intake: true, loc: true, load: () => import("./pages/production.js") },
  expenses: { title: "Xarajatlar", short: "Xarajat", icon: "wallet", intake: true, loc: true, load: () => import("./pages/expenses.js") },
  customers: { title: "Xaridorlar va qarzlar", short: "Xaridorlar", icon: "users", load: () => import("./pages/customers.js") },
  labels: { title: "Yorliq / shtrix-kod", short: "Yorliq", icon: "barcode", write: true, load: () => import("./pages/labels.js") },
  events: { title: "Operatsiyalar jurnali", short: "Jurnal", icon: "history", admin: true, load: () => import("./pages/events.js") },
  settings: { title: "Sozlamalar", short: "Sozlamalar", icon: "gear", load: () => import("./pages/settings.js") },
};
// Pastki menyu rolga qarab: 4 ta asosiy bo'lim + «Menyu» (faqat pastda YO'Q bo'limlar — takror yo'q)
const MOBILE_NAV = () => {
  const r = state.user.role;
  const main = r === "admin" ? ["dashboard", "reports", "sales", "products"]
    : r === "manager" ? ["dashboard", "pos", "stock", "products"]
    : r === "keeper" ? ["stock", "production", "expenses", "products"]
    : ["pos", "sales", "sklad", "customers"];
  return main.filter(allowed).concat("more");
};

let current = null;

// Telegram ichida: foydalanuvchi mavzuni o'zi tanlamagan bo'lsa, Telegram'ning yorug'/qorong'i rejimiga moslashadi
function tgTheme(id) {
  if (!isTelegram || localStorage.getItem("themeChosen") === "1") return id;
  if (id && id !== "light") return id;
  return window.Telegram.WebApp.colorScheme === "dark" ? "dark" : "light";
}

async function boot() {
  const tg = isTelegram ? window.Telegram.WebApp : null;
  if (tg) {
    tg.ready(); tg.expand();
    // Ro'yxatni pastga/tepaga surganda Telegram oynani yig'ib-yoymasin (pastki menyu sakramasin)
    try { tg.disableVerticalSwipes ? tg.disableVerticalSwipes() : (tg.isVerticalSwipesEnabled = false); } catch {}
    tg.onEvent && tg.onEvent("themeChanged", () => { if (state.user) applyTheme(tgTheme(state.user.theme)); });
  }
  const root = $("#root");
  try {
    const st = await api("/api/status");
    state.mode = st.mode || "online";
    state.readOnly = false;
    state.syncedAt = st.synced_at || null;
    state.onlyLoc = st.only_loc || "";
    state.version = st.version || "";
    if (st.needs_setup && st.connecting && !sessionStorage.getItem("skipConnect")) return renderConnecting(root, st);
    if (st.needs_setup) return renderSetup(root);
    if (!state.token && tg) {
      try {
        const r = await api("/api/auth/telegram", { method: "POST", body: { init_data: tg.initData } });
        state.token = r.token; localStorage.setItem("token", r.token);
      } catch (e) {
        root.innerHTML = `<div class="auth"><div class="card"><div class="brand"><div class="logo">${icon("meat")}</div><div>Go'sht Sklad</div></div>
          <p>${esc(e.message)}</p><button class="btn block" id="pw">Login va parol bilan kirish</button></div></div>`;
        $("#pw").onclick = () => renderLogin(root);
        return;
      }
    }
    if (!state.token) return renderLogin(root);
    state.user = await api("/api/auth/me");
    if (state.user.location) setLoc(state.user.location);
    if (oneLoc()) setLoc(oneLoc());
    state.settings = await api("/api/settings");
    applyTheme(tgTheme(state.user.theme || localStorage.getItem("theme")));
    await waitDesktop;
    renderShell(root);
  } catch (e) {
    root.innerHTML = `<div class="auth"><div class="card"><h2>Server bilan aloqa yo'q</h2><p class="muted">${esc(e.message)}</p>
      <button class="btn primary block" onclick="location.reload()">${icon("refresh")} Qayta urinish</button>
</div></div>`;
  }
}

function brand() {
  return `<div class="brand"><div class="logo">${icon("meat")}</div><div>Go'sht Sklad<small>${esc(state.settings.shop_name || "ombor va kassa")}</small></div></div>`;
}

function renderLogin(root) {
  root.innerHTML = `<div class="auth"><form class="card stack" autocomplete="on">${brand()}
    <div class="field hidden" id="uf"><label>Login</label><input class="input" name="username" autocomplete="username"></div>
    <div class="field"><label>Parol</label><input class="input big" type="password" name="password" autocomplete="current-password" required autofocus></div>
    <div class="muted hidden" id="err" style="color:var(--bad)"></div>
    <button class="btn primary lg block">Kirish</button>
    <button type="button" class="btn ghost sm" id="byname" style="align-self:center">Login bilan kirish</button></form></div>`;
  const f = $("form", root);
  f.password.focus();
  $("#byname", f).onclick = () => { $("#uf", f).classList.remove("hidden"); $("#byname", f).remove(); f.username.focus(); };
  f.onsubmit = async (e) => {
    e.preventDefault();
    try {
      const r = await api("/api/auth/login", { method: "POST", body: { username: f.username.value, password: f.password.value } });
      state.token = r.token; localStorage.setItem("token", r.token);
      location.reload();
    } catch (err) { const el = $("#err"); el.textContent = err.message; el.classList.remove("hidden"); }
  };
}

// Ulangan o'rnatuvchi birinchi marta ochildi: server foydalanuvchilar va tovarlarni olib kelguncha kutamiz
function renderConnecting(root, st) {
  const t0 = Number(sessionStorage.getItem("connT0") || Date.now());
  sessionStorage.setItem("connT0", String(t0));
  const late = Date.now() - t0 > 3 * 60 * 1000;
  root.innerHTML = `<div class="auth"><div class="card stack">${brand()}
    <h2 style="margin:0">Serverga ulanmoqda…</h2>
    <p class="muted" style="margin:0">Foydalanuvchilar va tovarlar serverdan olinmoqda. Hech narsa kiritmang — bu 1–2 daqiqa davom etadi,
      keyin parol so'raydigan oyna o'zi chiqadi.</p>
    ${st.connect_error ? `<p class="muted" style="margin:0;color:var(--bad)">${esc(st.connect_error)}<br>Internet ulanganini tekshiring.</p>` : ""}
    ${late ? `<button class="btn ghost sm" id="skip" style="align-self:center">Serversiz sozlash (tavsiya etilmaydi)</button>` : ""}</div></div>`;
  if ($("#skip")) $("#skip").onclick = () => { sessionStorage.setItem("skipConnect", "1"); location.reload(); };
  setTimeout(() => location.reload(), 5000);
}

function renderSetup(root) {
  root.innerHTML = `<div class="auth"><form class="card stack">${brand()}
    <h2>Birinchi sozlash</h2><p class="muted" style="margin:0">Administrator hisobini yarating.</p>
    <div class="field"><label>Do'kon nomi</label><input class="input" name="shop_name" placeholder="Masalan: Halol go'sht"></div>
    <div class="field"><label>Ismingiz</label><input class="input" name="full_name"></div>
    <div class="field"><label>Login</label><input class="input" name="username" required minlength="3"></div>
    <div class="field"><label>Parol</label><input class="input" type="password" name="password" required minlength="4"></div>
    ${state.mode === "server"
      ? `<div class="field"><label>Server kaliti (SYNC_KEY)</label><input class="input" type="password" name="setup_key" required autocomplete="off"></div>`
      : `<label class="check"><input type="checkbox" name="demo"> Namunaviy (test) ma'lumotlarni qo'shish</label>`}
    <button class="btn primary lg block">Yaratish</button></form></div>`;
  const f = $("form", root);
  f.onsubmit = async (e) => {
    e.preventDefault();
    try {
      const r = await api("/api/setup", { method: "POST", body: { shop_name: f.shop_name.value, full_name: f.full_name.value,
        username: f.username.value, password: f.password.value, demo: !!f.demo?.checked, setup_key: f.setup_key?.value || "" } });
      state.token = r.token; localStorage.setItem("token", r.token);
      location.reload();
    } catch (err) { fail(err); }
  };
}

const KEEPER_PAGES = ["stock", "production", "expenses", "products", "settings"];   // omborchi: kirim, xarajat, tovarlar
const allowed = (k) => PAGES[k] && (!PAGES[k].admin || isAdmin()) && (!PAGES[k].staff || canStock())
  && (!PAGES[k].intake || canIntake()) && (!isKeeper() || KEEPER_PAGES.includes(k)) && !(PAGES[k].write && state.readOnly)
  && (!PAGES[k].seller || state.user.role === "seller");

function renderShell(root) {
  const nav = Object.entries(PAGES).filter(([k]) => allowed(k))
    .map(([k, p]) => `<a href="#/${k}" data-page="${k}">${icon(p.icon)}<span>${p.title}</span>${p.kbd ? `<span class="kbd">${p.kbd}</span>` : ""}</a>`).join("");
  const mob = MOBILE_NAV().map((k) => k === "more"
    ? `<a href="#/more" data-page="more">${icon("menu")}<span>Menyu</span></a>`
    : `<a href="#/${k}" data-page="${k}">${icon(PAGES[k].icon)}<span>${PAGES[k].short}</span></a>`).join("");
  root.innerHTML = `<div class="app ${localStorage.getItem("collapsed") === "1" ? "collapsed" : ""}">
    <aside class="sidebar">${brand()}<nav class="nav">${nav}</nav>
      <div class="side-foot nav">
        <a href="javascript:void 0" id="collapse">${icon("sidebar")}<span>Panelni yig'ish</span></a>
        <a href="javascript:void 0" id="logout">${icon("logout")}<span>Chiqish (${esc(state.user.full_name || state.user.username)})</span></a>
        <span class="faint" id="ver" style="font-size:.75rem;padding:2px 12px;user-select:none">versiya ${esc(state.version || "")}</span>
      </div></aside>
    <div class="main"><header class="topbar"><h1 id="title"></h1>
      <div class="seg loc-sw ${state.user.location ? "fixed" : ""}" id="locsw" title="Qaysi joy bilan ishlayapsiz">${Object.entries(LOCS).filter(([k]) => !state.user.location || k === state.user.location).map(([k, n]) =>
        `<button data-l="${k}" class="${state.loc === k ? "on" : ""}">${icon(k === "sklad" ? "box" : "cart")} ${n}</button>`).join("")}</div>
      <div class="sp"></div><div id="tb-actions" class="row"></div>
      ${state.mode === "server" && !state.onlyLoc ? `<span class="ro-banner ${state.syncedAt ? "" : "off"}" title="Do'kon kompyuteri oxirgi sinxron: ${esc(state.syncedAt ? dt(state.syncedAt) : "hali ulanmagan")}">${icon("refresh")} <span class="lbl-long">Kompyuter:</span> <span class="lbl-t">${esc(state.syncedAt ? dt(state.syncedAt) : "hali ulanmagan")}</span></span>`
        : state.mode === "local" ? "" : `<span class="conn hide-m"><i></i><span>Onlayn</span></span>`}</header>
      <section class="content" id="page"></section></div>
    <nav class="bottom-nav">${mob}</nav></div>`;
  $("#logout").onclick = logout;
  let taps = [];  // xizmat oynasi: «versiya»ni 7 marta bosish (3 soniya ichida)
  $("#ver").onclick = () => { const t = Date.now(); taps = taps.filter((x) => t - x < 3000).concat(t); if (taps.length >= 7) { taps = []; openService(); } };
  const rb = $(".ro-banner"); if (rb) rb.onclick = () => toast(rb.title);
  $$("#locsw button").forEach((b) => (b.onclick = () => {
    setLoc(b.dataset.l);
    $$("#locsw button").forEach((x) => x.classList.toggle("on", x === b));
    document.body.dataset.loc = b.dataset.l;
    route();
  }));
  document.body.dataset.loc = state.loc;
  $("#collapse").onclick = () => {
    const app = $(".app"); app.classList.toggle("collapsed");
    localStorage.setItem("collapsed", app.classList.contains("collapsed") ? "1" : "0");
  };
  window.addEventListener("hashchange", route);
  route();
}

async function route() {
  let key = location.hash.replace(/^#\/?/, "").split("?")[0];
  if (key === "more") return showMore();
  if (!allowed(key)) key = isKeeper() ? "stock" : isTelegram || isAdmin() || state.user.role === "manager" ? "dashboard" : "pos";
  const p = PAGES[key];
  $$(".nav a, .bottom-nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === key));
  $("#title").textContent = p.title;
  $("#locsw").style.display = p.loc && !oneLoc() ? "" : "none";
  $("#tb-actions").innerHTML = "";
  const mn = $(".main"); if (mn) mn.scrollTop = 0;
  if (current && current.destroy) current.destroy();
  const el = $("#page");
  el.className = "content" + (key === "pos" ? " full" : "");
  el.innerHTML = '<div class="empty">Yuklanmoqda…</div>';
  try {
    const mod = (await p.load()).default;
    current = mod;
    el.innerHTML = "";
    await mod.render(el, { actions: $("#tb-actions") });
  } catch (e) { el.innerHTML = `<div class="empty">${icon("alert")}${esc(e.message)}</div>`; }
}

function showMore() {
  const el = $("#page");
  $("#title").textContent = "Menyu";
  $("#locsw").style.display = "none";
  $("#tb-actions").innerHTML = "";
  $$(".bottom-nav a").forEach((a) => a.classList.toggle("active", a.dataset.page === "more"));
  el.className = "content";
  const inBar = MOBILE_NAV();   // pastki menyuda bor bo'limlar bu yerda takrorlanmaydi
  const rest = Object.entries(PAGES).filter(([k]) => allowed(k) && !inBar.includes(k));
  const who = state.user.full_name || state.user.username;
  el.innerHTML = `<div class="card pad row nowrap me-card"><span class="ic-av">${esc((who[0] || "?").toUpperCase())}</span>
      <div><b>${esc(who)}</b><div class="muted">${{ admin: "Administrator", manager: "Menejer", seller: "Sotuvchi" }[state.user.role] || ""}${state.user.location ? " · " + LOCS[state.user.location] : ""}</div></div></div>
    ${rest.length ? `<div class="card mt"><nav class="more-list">${rest.map(([k, p]) => `<a href="#/${k}">${icon(p.icon)}<span>${p.title}</span></a>`).join("")}</nav></div>` : ""}
    <div class="card mt"><nav class="more-list"><a href="javascript:void 0" id="lo2" class="out">${icon("logout")}<span>Chiqish</span></a></nav></div>
    <p class="faint" style="text-align:center;font-size:.8rem;margin:16px 0 0">Go'sht Sklad · versiya ${esc(state.version || "")}</p>`;
  $("#lo2").onclick = logout;
}

// ---------- shtrix-kod skaneri (klaviatura rejimi) ----------
let buf = "", last = 0, fast = 0;
document.addEventListener("keydown", (e) => {
  if (e.key === "F2") { e.preventDefault(); location.hash = "#/pos"; return; }
  if (e.key === "F9" && e.ctrlKey && e.shiftKey) { e.preventDefault(); if (state.user) openService(); return; }
  const now = performance.now();
  if (e.key === "Enter") {
    const code = buf;
    const isScan = code.length >= 6 && fast >= code.length - 2;
    buf = ""; fast = 0;
    if (isScan) {
      const a = document.activeElement;
      // Skanerni o'zi qabul qiladigan maydonlar (Kassa qidiruvi, miqdor oynasi va h.k.) — tegmaymiz:
      // sekin kompyuterda kod o'rtasida kechikish bo'lsa, bu yerda faqat oxirgi qismi qoladi va kod buziladi.
      if (a && a.dataset && a.dataset.scan !== undefined) return;
      if (a && a.closest && a.closest(".overlay") && "value" in a) return;
      e.preventDefault(); e.stopPropagation();
      if (a && "value" in a && a.value.endsWith(code)) {
        a.value = a.value.slice(0, -code.length);
        a.dispatchEvent(new Event("input", { bubbles: true }));
      }
      document.dispatchEvent(new CustomEvent("scan", { detail: code }));
    }
    return;
  }
  if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
    if (now - last > 45) { buf = ""; fast = 0; } else fast++;
    buf += e.key;
    last = now;
  }
}, true);
document.addEventListener("scan", (e) => {
  if (document.querySelector(".overlay")) return;
  if (current && current.onScan) current.onScan(e.detail);
  else { location.hash = "#/pos"; setTimeout(() => current && current.onScan && current.onScan(e.detail), 400); }
});

window.addEventListener("unhandledrejection", (e) => { if (e.reason && e.reason.message) toast(e.reason.message, "bad"); });
// ---------- Telefonda keng jadvallar kartochka ko'rinishida ----------
// 5+ ustunli har bir jadval katagiga ustun nomi (data-label) yoziladi; kartochka ko'rinishini CSS faqat
// telefon kengligida yoqadi — kompyuterda jadval avvalgidek qoladi. Sahifalar kodi o'zgarmaydi.
const TITLE_COLS = ["tovar", "xaridor", "chek", "ism"];
function cardify(t) {
  const ths = [...t.querySelectorAll(":scope > thead th")].map((th) => th.textContent.trim());
  if (ths.length < 5) return t.classList.remove("cardify");
  t.classList.add("cardify");
  let ki = ths.findIndex((x) => TITLE_COLS.includes(x.toLowerCase()));
  if (ki < 0) ki = 0;
  t.querySelectorAll(":scope > tbody > tr").forEach((tr) => {
    [...tr.children].forEach((td, i) => {
      if (td.colSpan > 1) return td.classList.add("c-full");
      if (ths[i]) td.dataset.label = ths[i]; else { td.removeAttribute("data-label"); td.classList.add("c-act"); }
      td.classList.toggle("c-title", i === ki);
      td.classList.toggle("c-empty", !td.textContent.trim() && !td.querySelector("img,svg,input,button,select"));
    });
  });
}
let cardQueued = false;
new MutationObserver(() => {
  if (cardQueued) return;
  cardQueued = true;
  requestAnimationFrame(() => { cardQueued = false; document.querySelectorAll("table.t").forEach(cardify); });
}).observe(document.body, { childList: true, subtree: true });

boot();
