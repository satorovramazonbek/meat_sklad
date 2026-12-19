// Umumiy yordamchilar: API, formatlash, modal, toast, ikonkalar, mavzular.

export const state = { user: null, settings: {}, token: localStorage.getItem("token") || "", mode: "online", readOnly: false,
  loc: localStorage.getItem("loc") === "sklad" ? "sklad" : "shop" };
// Joylashuv: do'kon (kassa) yoki sklad. Tovarlar umumiy, qoldig'i alohida.
export const LOCS = { shop: "Do'kon", sklad: "Sklad" };
export const locName = (l) => LOCS[l || "shop"];
export const stk = (p, loc = state.loc) => Number(loc === "sklad" ? p.wh_stock || 0 : p.stock || 0);
export function setLoc(l) { state.loc = l; localStorage.setItem("loc", l); }
// Do'kon kompyuteri (exe, local rejim): faqat do'kon — sklad WebApp/botdan boshqariladi.
// Sozlamalar → Ko'rinish da qayta yoqish mumkin (shu kompyuter uchun).
// Administrator exe'da ham ikkala joyni ko'radi (kirim skladga ham, do'konga ham).
// Sotuvchi hamma joyda do'konda sotadi; sklad bilan ishi — alohida «Sklad» bo'limida (do'konga berish, tayyorlash).
export const shopOnly = () => (state.user && state.user.role === "seller")
  || (state.mode === "local" && !(state.user && state.user.role === "admin") && localStorage.getItem("showSklad") !== "1");
// Bitta joy bilan ishlash: do'kon exe'si -> "shop"; sklad serveri (ONLY_LOC=sklad, do'kon bazasi alohida) -> "sklad"; aks holda "".
export const oneLoc = () => state.onlyLoc || (shopOnly() ? "shop" : "");
// Sklad serveri: skladdan do'konga mol "beriladi" — faqat sklad qoldig'idan ayiriladi (do'kon bazasi alohida).
export const giveMode = () => state.onlyLoc === "sklad";
export function setShowSklad(on) { localStorage.setItem("showSklad", on ? "1" : "0"); }

export const isTelegram = !!(window.Telegram && window.Telegram.WebApp && window.Telegram.WebApp.initData);

// Desktop (exe) ilovada server manzili oynaning o'zi — shuning uchun nisbiy yo'l yetadi.
export async function api(path, { method = "GET", body, raw = false } = {}) {
  const headers = {};
  if (state.token) headers.Authorization = "Bearer " + state.token;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res;
  try {
    res = await fetch(path, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined });
  } catch (e) {
    setOnline(false);
    throw new Error("Server bilan aloqa yo'q. Internetni tekshiring.");
  }
  setOnline(true);
  if (res.status === 423) {   // exe'dan foydalanish huquqi o'chirilgan (WebApp'dan)
    const d = await res.json().catch(() => ({}));
    showLocked(d.detail);
    throw new Error(d.detail || "Dastur bloklangan");
  }
  // eski/yaroqsiz token (masalan, server qayta o'rnatilgan) — «aloqa yo'q» emas, parol oynasiga qaytaramiz
  if (res.status === 401 && (!path.startsWith("/api/auth/") || path === "/api/auth/me")) {
    logout();
    throw new Error("Sessiya tugadi, qayta kiring");
  }
  if (raw) {
    if (!res.ok) throw new Error("Xatolik: " + res.status);
    return res;
  }
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    let msg = data.detail;
    if (Array.isArray(msg)) msg = msg.map((d) => d.msg).join("; ");
    throw new Error(msg || "Xatolik: " + res.status);
  }
  return data;
}

// ---- foydalanish huquqi o'chirilgan: butun oynani yopadi; server ruxsat bersa o'zi ochiladi ----
let lockTimer = null;
export function showLocked(message) {
  let el = document.getElementById("lockscreen");
  if (!el) {
    el = document.createElement("div");
    el.id = "lockscreen";
    el.style.cssText = "position:fixed;inset:0;z-index:99999;background:var(--bg,#f4f2ef);display:flex;align-items:center;justify-content:center;padding:20px";
    document.body.append(el);
  }
  el.innerHTML = `<div class="card pad stack" style="max-width:440px;text-align:center">
    <div style="font-size:48px">🔒</div><h2 style="margin:0">Dastur bloklangan</h2>
    <p class="muted" style="margin:0" id="lk-msg"></p>
    <p class="faint" style="margin:0;font-size:.85rem">Ma'lumotlaringiz saqlanadi. Ruxsat berilishi bilan dastur o'zi ochiladi (internet kerak).</p>
    <button class="btn primary block" id="lk-btn">Qayta tekshirish</button><div class="faint" id="lk-st" style="font-size:.85rem"></div></div>`;
  el.querySelector("#lk-msg").textContent = message || "Dasturdan foydalanish to'xtatilgan. Administrator bilan bog'laning.";
  const check = async (manual) => {
    try {
      const r = await (await fetch(manual ? "/api/license/check" : "/api/license/status", { method: manual ? "POST" : "GET" })).json();
      if (!r.locked) { clearInterval(lockTimer); location.reload(); return; }
      if (manual) el.querySelector("#lk-st").textContent = r.online ? "Server: hali ruxsat berilmagan" : "Serverga ulanib bo'lmadi: " + (r.error || "internet yo'q");
    } catch { if (manual) el.querySelector("#lk-st").textContent = "Tekshirib bo'lmadi"; }
  };
  el.querySelector("#lk-btn").onclick = () => check(true);
  clearInterval(lockTimer);
  lockTimer = setInterval(() => check(false), 15000);
}

// Ochiq turgan exe ham bloklansin (hech narsa bosilmasa ham): har 30 soniyada holatni so'raymiz
setInterval(async () => {
  if (document.getElementById("lockscreen")) return;
  try {
    const r = await (await fetch("/api/license/status")).json();
    if (r.locked) showLocked(r.message);
  } catch {}
}, 30000);

function setOnline(on) {
  document.querySelectorAll(".conn").forEach((el) => {
    el.classList.toggle("off", !on);
    el.querySelector("span").textContent = on ? "Onlayn" : "Aloqa yo'q";
  });
}

export function logout() {
  state.token = "";
  state.user = null;
  localStorage.removeItem("token");
  location.hash = "";
  location.reload();
}

// ---------- formatlash ----------
export const money = (v) => Math.round(Number(v) || 0).toLocaleString("ru-RU").replace(/,/g, " ").replace(/ /g, " ");
export const som = (v) => money(v) + " so'm";
export function qty(q, unit) {
  q = Number(q) || 0;
  if (unit === "kg") {
    if (Math.abs(q) < 1 && q !== 0) return Math.round(q * 1000) + " g";
    return (Math.round(q * 1000) / 1000).toLocaleString("ru-RU", { maximumFractionDigits: 3 }) + " kg";
  }
  return Math.round(q) + " dona";
}
export const unitName = (u) => (u === "kg" ? "kg" : "dona");
export function dt(iso, withTime = true) {
  if (!iso) return "";
  const d = new Date(iso);
  const p = (n) => String(n).padStart(2, "0");
  const s = `${p(d.getDate())}.${p(d.getMonth() + 1)}.${d.getFullYear()}`;
  return withTime ? `${s} ${p(d.getHours())}:${p(d.getMinutes())}` : s;
}
export const today = () => new Date().toLocaleDateString("sv-SE");
export const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toLocaleDateString("sv-SE"); };
export const parseNum = (s) => {
  const v = parseFloat(String(s ?? "").replace(/\s/g, "").replace(",", "."));
  return isFinite(v) ? v : 0;
};
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const isAdmin = () => state.user && state.user.role === "admin";
// Tahrirlash: admin va baza nusxa (faqat ko'rish) emas
export const canEdit = () => isAdmin() && !state.readOnly;
// Kirim, chiqim, ko'chirish: administrator yoki mudir
export const canStock = () => state.user && ["admin", "manager"].includes(state.user.role) && !state.readOnly;
export const ROLES = { admin: "Administrator (kirim, xarajat, hammasi)", manager: "Mudir (kirim, ko'chirish)", seller: "Sotuvchi (do'kon + sklad: berish)" };
// Omborchi: faqat tovar kirimi (do'kon yoki sklad) va xarajatlar
export const isKeeper = () => state.user && state.user.role === "keeper";
export const canIntake = () => state.user && ["admin", "manager"].includes(state.user.role) && !state.readOnly;
export const isSeller = () => state.user && state.user.role === "seller";

// Pul maydoni: yozayotganda bo'sh joy bilan guruhlash
export function moneyInput(input) {
  input.setAttribute("inputmode", "numeric");
  input.addEventListener("input", () => {
    const pos = input.value.length - input.selectionStart;
    const digits = input.value.replace(/\D/g, "");
    input.value = digits ? money(Number(digits)) : "";
    const p = Math.max(0, input.value.length - pos);
    input.setSelectionRange(p, p);
  });
  return input;
}

// ---------- DOM ----------
export function h(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// ---------- ikonkalar (Lucide uslubi) ----------
const P = {
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M10 21v-6h4v6"/>',
  cart: '<circle cx="9" cy="20" r="1.4"/><circle cx="18" cy="20" r="1.4"/><path d="M2.5 3h3l2.6 12.2a1.5 1.5 0 0 0 1.5 1.2h8.6a1.5 1.5 0 0 0 1.5-1.1L22 8H6.2"/>',
  box: '<path d="M21 8 12 3 3 8v8l9 5 9-5z"/><path d="m3 8 9 5 9-5"/><path d="M12 13v8"/>',
  in: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/>',
  out: '<path d="M3 7h11v10H3z"/><path d="M14 10h4l3 3v4h-7"/><circle cx="7" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
  tag: '<path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8Z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
  receipt: '<path d="M5 3h14v18l-3-2-2 2-2-2-2 2-2-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7"/><path d="M18 14a6 6 0 0 1 3.5 6"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 15v3M11 11v7M15 7v11M19 12v6"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M6 6l1 14h10l1-14"/>',
  edit: '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m13.5 6.5 4 4"/>',
  printer: '<path d="M6 9V3h12v6"/><rect x="3" y="9" width="18" height="8" rx="2"/><path d="M6 14h12v7H6z"/>',
  barcode: '<path d="M3 5v14M7 5v14M10 5v14M14 5v14M17 5v14M21 5v14"/>',
  wallet: '<path d="M3 7a2 2 0 0 1 2-2h13v4"/><path d="M3 7v11a2 2 0 0 0 2 2h15V9H5a2 2 0 0 1-2-2Z"/><circle cx="16" cy="14.5" r="1.2"/>',
  card: '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="M2.5 10h19"/>',
  cash: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6 9.5v.01M18 14.5v.01"/>',
  debt: '<path d="M12 8v4l2.5 2.5"/><circle cx="12" cy="12" r="9"/>',
  alert: '<path d="M12 3 2 20h20z"/><path d="M12 10v4M12 17v.01"/>',
  logout: '<path d="M15 4h4v16h-4"/><path d="M10 17l5-5-5-5"/><path d="M15 12H3"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.6-.8 1.6-1.6 0-.5-.2-.9-.5-1.2-.3-.4-.5-.8-.5-1.2 0-.9.7-1.6 1.6-1.6H16a5 5 0 0 0 5-5C21 6.6 17 3 12 3Z"/><circle cx="7.5" cy="11" r="1"/><circle cx="10" cy="7" r="1"/><circle cx="15" cy="7" r="1"/>',
  excel: '<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/><path d="m9 12 5 6M14 12l-5 6"/>',
  history: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l3 2"/>',
  check: '<path d="m5 12 5 5L20 7"/>',
  scale: '<path d="M12 3v18M5 21h14"/><path d="m5 7 14-2"/><path d="m2 15 3-8 3 8a3 3 0 0 1-6 0ZM16 13l3-8 3 8a3 3 0 0 1-6 0Z"/>',
  ban: '<circle cx="12" cy="12" r="9"/><path d="m5.6 5.6 12.8 12.8"/>',
  refresh: '<path d="M20 11a8 8 0 0 0-14.8-4L3 9"/><path d="M3 3v6h6"/><path d="M4 13a8 8 0 0 0 14.8 4L21 15"/><path d="M21 21v-6h-6"/>',
  phone: '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2"/>',
  meat: '<path d="M15.5 3.5c3 1.5 5 4.8 4 8.2-1.1 3.8-5.2 6.2-9.3 5.2l-3.5 3.6a2 2 0 1 1-2.8-2.8l.3-.3a2 2 0 1 1 2.5-2.5l.4-.4c-1-4.1 1.4-8.2 5.2-9.3"/><circle cx="14.5" cy="9.5" r="2"/>',
  text: '<path d="M4 7V5h16v2M9 19h6M12 5v14"/>',
  sidebar: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>',
};
export const icon = (n, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24">${P[n] || ""}</svg>`;

// ---------- toast ----------
export function toast(msg, type = "") {
  let box = $(".toasts");
  if (!box) { box = h('<div class="toasts"></div>'); document.body.append(box); }
  const t = h(`<div class="toast ${type}">${icon(type === "bad" ? "alert" : "check")}<div>${esc(msg)}</div></div>`);
  box.append(t);
  setTimeout(() => t.remove(), type === "bad" ? 5500 : 3000);
}
export const fail = (e) => toast(e.message || String(e), "bad");

// ---------- modal ----------
const stackModals = [];
export function modal({ title, body, foot = "", size = "", onClose } = {}) {
  const ov = h(`<div class="overlay"><div class="modal ${size}">
      <div class="modal-h"><h2>${esc(title)}</h2><button class="btn ghost icon" data-x>${icon("x")}</button></div>
      <div class="modal-b"></div>${foot ? `<div class="modal-f"></div>` : ""}</div></div>`);
  const b = $(".modal-b", ov);
  typeof body === "string" ? (b.innerHTML = body) : b.append(body);
  if (foot) { const f = $(".modal-f", ov); typeof foot === "string" ? (f.innerHTML = foot) : f.append(foot); }
  const close = () => { ov.remove(); stackModals.splice(stackModals.indexOf(m), 1); onClose && onClose(); };
  const m = { el: ov, body: b, close };
  stackModals.push(m);
  $("[data-x]", ov).onclick = close;
  ov.addEventListener("mousedown", (e) => { if (e.target === ov) ov.dataset.down = 1; });
  ov.addEventListener("mouseup", (e) => { if (e.target === ov && ov.dataset.down) close(); delete ov.dataset.down; });
  document.body.append(ov);
  setTimeout(() => { const f = $("[autofocus]", ov) || $("input:not([type=checkbox]),select,textarea", b); f && f.focus(); f && f.select && f.select(); }, 30);
  return m;
}
export const topModal = () => stackModals[stackModals.length - 1];
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && stackModals.length) { e.preventDefault(); topModal().close(); }
});

export function confirmBox(text, { ok = "Ha", danger = false, title = "Tasdiqlang" } = {}) {
  return new Promise((resolve) => {
    let done = false;
    const m = modal({
      title, body: `<p style="margin:0">${esc(text)}</p>`,
      foot: `<button class="btn" data-no>Bekor qilish</button><button class="btn ${danger ? "danger" : "primary"}" data-ok autofocus>${esc(ok)}</button>`,
      onClose: () => !done && resolve(false),
    });
    $("[data-no]", m.el).onclick = () => m.close();
    $("[data-ok]", m.el).onclick = () => { done = true; m.close(); resolve(true); };
    setTimeout(() => $("[data-ok]", m.el).focus(), 40);
  });
}

export function promptBox(title, value = "") {
  return new Promise((resolve) => {
    let done = false;
    const m = modal({ title, body: `<input class="input" value="${esc(value)}">`,
      foot: `<button class="btn" data-no>Bekor</button><button class="btn primary" data-ok>Saqlash</button>`,
      onClose: () => !done && resolve(null) });
    const inp = $("input", m.el);
    const ok = () => { done = true; const v = inp.value.trim(); m.close(); resolve(v || null); };
    $("[data-no]", m.el).onclick = () => m.close();
    $("[data-ok]", m.el).onclick = ok;
    inp.onkeydown = (e) => { if (e.key === "Enter") ok(); };
  });
}

// Formadan qiymatlarni yig'ish
export function formData(root) {
  const o = {};
  $$("[name]", root).forEach((el) => {
    if (el.type === "checkbox") o[el.name] = el.checked;
    else if (el.dataset.money !== undefined) o[el.name] = parseNum(el.value);
    else if (el.type === "number") o[el.name] = el.value === "" ? null : parseNum(el.value);
    else o[el.name] = el.value;
  });
  return o;
}

// ---------- mavzular ----------
export const THEMES = [
  { id: "light", name: "Yorug'", desc: "Iliq, yumshoq oq", sw: ["#f3f1ec", "#fbfaf7", "#9b3f37", "#2c2a26"] },
  { id: "sepia", name: "Qog'oz", desc: "Ko'z uchun eng yengil", sw: ["#efe5d2", "#f7efdf", "#8a4a2c", "#3b3224"] },
  { id: "forest", name: "Yashil", desc: "Tinchlantiruvchi", sw: ["#e7ede4", "#f3f6f0", "#3f7354", "#24302a"] },
  { id: "dark", name: "Qorong'i", desc: "Kechki ish uchun", sw: ["#1d1e21", "#25272b", "#df8a7c", "#dcd8d0"] },
  { id: "night", name: "Tungi ko'k", desc: "Kam ko'k nur", sw: ["#141a24", "#1b2230", "#e0a36a", "#ccd5e2"] },
  { id: "contrast", name: "Kontrast", desc: "Yaxshi ko'rmaydiganlar uchun", sw: ["#101010", "#181818", "#ffd35a", "#f2f2f2"] },
];
export function applyTheme(id) {
  document.documentElement.dataset.theme = id || "light";
  localStorage.setItem("theme", id || "light");
  const css = getComputedStyle(document.documentElement);
  const bg = css.getPropertyValue("--bg").trim(), surface = css.getPropertyValue("--surface").trim();
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = bg;
  // Telegram'ning sarlavha va pastki qismi ham ilova rangida bo'lsin (eski Telegram versiyalarida bu funksiyalar yo'q)
  const tg = isTelegram && window.Telegram.WebApp;
  if (tg) {
    try { tg.setHeaderColor && tg.setHeaderColor(bg); } catch {}
    try { tg.setBackgroundColor && tg.setBackgroundColor(bg); } catch {}
    try { tg.setBottomBarColor && tg.setBottomBarColor(surface); } catch {}
  }
}
export async function setTheme(id) {
  localStorage.setItem("themeChosen", "1");
  applyTheme(id);
  if (state.user) { state.user.theme = id; api("/api/auth/theme", { method: "PUT", body: { theme: id } }).catch(() => {}); }
}
export function applyFontSize(px) {
  px = Math.max(13, Math.min(20, Number(px) || 15));
  document.documentElement.style.setProperty("--fs", px + "px");
  localStorage.setItem("fs", px);
  return px;
}
applyTheme(localStorage.getItem("theme") || "light");
applyFontSize(localStorage.getItem("fs") || 15);

// Oddiy SVG ustunli grafik
export function barChart(rows, { key = "total", label = (r) => r.date.slice(8, 10) + "." + r.date.slice(5, 7) } = {}) {
  const W = 760, H = 220, pad = { l: 56, r: 10, t: 12, b: 26 };
  const max = Math.max(1, ...rows.map((r) => r[key]));
  const step = (W - pad.l - pad.r) / Math.max(rows.length, 1);
  const bw = Math.max(4, step * 0.62);
  const y = (v) => pad.t + (H - pad.t - pad.b) * (1 - v / max);
  const short = (v) => (v >= 1e6 ? (v / 1e6).toFixed(v >= 1e7 ? 0 : 1) + " mln" : v >= 1e3 ? Math.round(v / 1e3) + " ming" : v);
  let g = "";
  for (let i = 0; i <= 4; i++) {
    const v = (max / 4) * i;
    g += `<line class="grid-l" x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end">${short(v)}</text>`;
  }
  rows.forEach((r, i) => {
    const x = pad.l + i * step + (step - bw) / 2;
    g += `<rect class="bar" rx="4" x="${x}" y="${y(r[key])}" width="${bw}" height="${Math.max(0, H - pad.b - y(r[key]))}"><title>${label(r)}: ${money(r[key])} so'm</title></rect>`;
    if (rows.length <= 16 || i % Math.ceil(rows.length / 14) === 0)
      g += `<text x="${x + bw / 2}" y="${H - 8}" text-anchor="middle">${label(r)}</text>`;
  });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}</svg>`;
}

// ---------- statistika komponentlari ----------
const shortNum = (v) => { v = Math.abs(v); return v >= 1e9 ? (v / 1e9).toFixed(1).replace(/\.0$/, "") + " mlrd" : v >= 1e6 ? (v / 1e6).toFixed(v >= 1e7 ? 0 : 1).replace(/\.0$/, "") + " mln" : v >= 1e3 ? Math.round(v / 1e3) + " ming" : String(Math.round(v)); };
export { shortNum };
export const perDay = (v, unit) => (Math.round((Number(v) || 0) * 10) / 10).toLocaleString("ru-RU").replace(".", ",") + " " + (unit === "kg" ? "kg" : "dona");

// O'zgarish foizi belgisi: ▲ 12% (yashil) / ▼ 8% (qizil); null — oldingi davrda ma'lumot yo'q
export function delta(p, hint = "") {
  const h = hint ? `<span class="dh">${esc(hint)}</span>` : "";
  if (p === null || p === undefined) return hint ? `<span class="delta-w"><span class="delta flat" title="Oldingi davrda savdo yo'q">—</span>${h}</span>` : "";
  const cls = p > 0 ? "up" : p < 0 ? "down" : "flat";
  const v = Math.abs(p) >= 100 ? Math.round(Math.abs(p)) : Math.abs(p).toFixed(1).replace(/\.0$/, "").replace(".", ",");
  return `<span class="delta-w"><span class="delta ${cls}">${p > 0 ? "▲" : p < 0 ? "▼" : "•"} ${v}%</span>${h}</span>`;
}

// Ustunli grafik (HTML/CSS): telefonda ham tiniq, yozuvlari cho'zilmaydi. Oxirgi ustun — joriy davr.
const MON = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avg", "sen", "okt", "noy", "dek"];
export function chartLabel(key, group) {
  if (group === "month") return MON[Number(key.slice(5, 7)) - 1] + (key.slice(5, 7) === "01" ? " " + key.slice(2, 4) : "");
  return key.slice(8, 10) + "." + key.slice(5, 7);
}
export function colChart(rows, { key = "total", group = "day", unit = "so'm", fmt = money } = {}) {
  if (!rows.length) return `<div class="empty">Ma'lumot yo'q</div>`;
  const max = Math.max(...rows.map((r) => r[key]), 0);
  if (!max) return `<div class="empty">${icon("chart")}Bu davrda savdo yo'q</div>`;
  const every = Math.ceil(rows.length / (window.innerWidth < 600 ? 6 : 12));
  const cols = rows.map((r, i) => {
    const h = Math.max(r[key] ? 2 : 0, (r[key] / max) * 100);
    const lbl = (group === "week" ? "hafta " : "") + chartLabel(r.key || r.date, group);
    const show = (rows.length - 1 - i) % every === 0;
    return `<div class="cc-col${i === rows.length - 1 ? " cur" : ""}" title="${esc(lbl)}: ${fmt(r[key])} ${unit}${r.count != null ? ` · ${r.count} chek` : ""}">
      <i style="height:${h}%"></i><span class="cc-x">${show ? esc(chartLabel(r.key || r.date, group)) : ""}</span></div>`;
  }).join("");
  return `<div class="cchart"><div class="cc-y"><span>${shortNum(max)}</span><span>${shortNum(max / 2)}</span><span>0</span></div>
    <div class="cc-plot"><div class="cc-grid"><b></b><b></b><b></b></div>${cols}</div></div>`;
}
// Yuklanish / xato holatlari
export const skeleton = (n = 4) => `<div class="grid g4">${Array.from({ length: n }, () => '<div class="card stat skel"><i></i><i></i><i></i></div>').join("")}</div>`;
export const errorBox = (e) => `<div class="card pad err-box">${icon("alert")}<div><b>Ma'lumotni yuklab bo'lmadi</b><div class="muted">${esc(e && e.message || e)}</div></div><button class="btn sm" data-retry>${icon("refresh")} Qayta urinish</button></div>`;
