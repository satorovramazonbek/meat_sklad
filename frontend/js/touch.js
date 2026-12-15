// Sensorli ekran: katta tugmalar, ichki raqam paneli (numpad) va ekran klaviaturasi.
// Oddiy klaviatura va shtrix-kod skaneri ham ishlayveradi.
import { icon } from "./core.js";

const LS_TOUCH = "touch";   // auto | on | off
const LS_OSK = "osk";       // on | off

export const touchSetting = () => localStorage.getItem(LS_TOUCH) || "auto";
export const oskSetting = () => (localStorage.getItem(LS_OSK) || "on") === "on";
// Avto: sensorli katta ekran (kassa monitori). Telefon va Telegram'da tizim klaviaturasi qulayroq.
const detected = () => (matchMedia("(pointer: coarse)").matches || navigator.maxTouchPoints > 0)
  && innerWidth >= 900 && !window.Telegram?.WebApp?.initData;
export const isTouch = () => { const s = touchSetting(); return s === "on" || (s === "auto" && detected()); };

export function applyTouchMode() {
  document.documentElement.classList.toggle("touch", isTouch());
}
export function setTouch(v) { localStorage.setItem(LS_TOUCH, v); applyTouchMode(); }
export function setOsk(on) { localStorage.setItem(LS_OSK, on ? "on" : "off"); if (!on) hideOsk(); }

// ---------- maydonga yozish (numpad va klaviatura uchun umumiy) ----------
function fire(el) { el.dispatchEvent(new Event("input", { bubbles: true })); }
function canRange(el) { try { return el.selectionStart !== null && el.type !== "number"; } catch { return false; } }

export function typeInto(el, text) {
  if (canRange(el)) {
    const s = el.selectionStart, e = el.selectionEnd;
    el.setRangeText(text, s, e, "end");
  } else el.value = String(el.value) + text;
  fire(el);
}
export function backspace(el) {
  if (canRange(el)) {
    let s = el.selectionStart, e = el.selectionEnd;
    if (s === e && s > 0) s -= 1;
    el.setRangeText("", s, e, "end");
  } else el.value = String(el.value).slice(0, -1);
  fire(el);
}
export function clearField(el) { el.value = ""; fire(el); }
export function pressEnter(el) {
  const ev = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true });
  const handled = !el.dispatchEvent(ev);   // sahifa Enter'ni o'zi ushlasa — tamom
  if (!handled && el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.dispatchEvent(new Event("submit", { cancelable: true }));
}

const isDecimal = (el) => el && (el.dataset.im || el.getAttribute("inputmode")) === "decimal";

// ---------- ichki numpad ----------
// scope ichidagi [data-np] maydonlardan oxirgi tanlanganiga yozadi.
export function numpad(scope, { target, onEnter } = {}) {
  let active = target || scope.querySelector("[data-np]");
  const el = document.createElement("div");
  el.className = "numpad";
  const keys = ["7", "8", "9", "bs", "4", "5", "6", "C", "1", "2", "3", "000", ",", "0", "00", "ok"];
  el.innerHTML = keys.map((k) => `<button type="button" data-k="${k}" class="${k === "ok" ? "ok" : k === "bs" || k === "C" ? "fn" : ""}">${
    k === "bs" ? "⌫" : k === "ok" ? icon("check") : k}</button>`).join("");
  const mark = () => scope.querySelectorAll("[data-np]").forEach((i) => i.classList.toggle("np-active", i === active));
  scope.addEventListener("focusin", (e) => { if (e.target.matches("[data-np]")) { active = e.target; mark(); } });
  el.addEventListener("pointerdown", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    e.preventDefault();               // maydon fokusini yo'qotmaslik
    if (!active) return;
    const k = b.dataset.k;
    if (k === "bs") backspace(active);
    else if (k === "C") clearField(active);
    else if (k === "ok") onEnter ? onEnter() : pressEnter(active);
    else if (k === ",") { if (isDecimal(active) && !active.value.includes(",") && !active.value.includes(".")) typeInto(active, active.value ? "," : "0,"); }
    else typeInto(active, k);
    if (document.activeElement !== active && k !== "ok") active.focus({ preventScroll: true });
  });
  setTimeout(mark, 0);
  return el;
}

// ---------- ekran klaviaturasi ----------
const ROWS = [
  ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "bs"],
  ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p", "'"],
  ["a", "s", "d", "f", "g", "h", "j", "k", "l", "o'", "g'"],
  ["shift", "z", "x", "c", "v", "b", "n", "m", ",", ".", "-"],
  ["123", "space", "@", "enter", "hide"],
];
let osk = null, oskTarget = null, shift = false, numMode = false, lastPointer = 0;

function textLike(el) {
  if (!el || el.disabled || el.readOnly || el.dataset.osk === "off" || el.closest("[data-osk-off]")) return false;
  if (el.tagName === "TEXTAREA") return true;
  return el.tagName === "INPUT" && ["text", "search", "password", "tel", "number", "email", "url", ""].includes(el.type);
}
const wantsNumbers = (el) => el.type === "number" || el.dataset.money !== undefined ||
  ["numeric", "decimal"].includes(el.dataset.im || el.getAttribute("inputmode"));

function buildOsk() {
  osk = document.createElement("div");
  osk.className = "osk";
  osk.addEventListener("pointerdown", (e) => {
    const b = e.target.closest("button");
    e.preventDefault();
    if (!b || !oskTarget) return;
    const k = b.dataset.k;
    if (k === "bs") backspace(oskTarget);
    else if (k === "C") clearField(oskTarget);
    else if (k === "shift") { shift = !shift; draw(); }
    else if (k === "123") { numMode = !numMode; draw(); }
    else if (k === "hide") hideOsk(true);
    else if (k === "enter" || k === "ok") { pressEnter(oskTarget); }
    else if (k === "space") typeInto(oskTarget, " ");
    else {
      let t = k;
      if (shift) { t = t.charAt(0).toUpperCase() + t.slice(1); shift = false; draw(); }
      typeInto(oskTarget, t);
    }
  });
  document.body.append(osk);
}

function draw() {
  if (numMode) {
    osk.innerHTML = `<div class="osk-num">${["7", "8", "9", "bs", "4", "5", "6", "C", "1", "2", "3", "000", ",", "0", "abc", "enter"].map((k) =>
      `<button type="button" data-k="${k === "abc" ? "123" : k}" class="${k === "enter" ? "ok" : ["bs", "C", "abc"].includes(k) ? "fn" : ""}">${
        k === "bs" ? "⌫" : k === "enter" ? "↵" : k === "abc" ? "ABC" : k}</button>`).join("")}
      <button type="button" data-k="hide" class="fn osk-hide">⌄</button></div>`;
    return;
  }
  osk.innerHTML = ROWS.map((r) => `<div class="osk-row">${r.map((k) => {
    const label = { bs: "⌫", shift: "⇧", "123": "123", space: "Bo'sh joy", enter: "↵ Kiritish", hide: "⌄" }[k] ?? (shift ? k.toUpperCase() : k);
    const cls = { space: "wide", enter: "ok mid", shift: shift ? "fn on" : "fn", bs: "fn", "123": "fn", hide: "fn" }[k] || "";
    return `<button type="button" data-k="${k}" class="${cls}">${label}</button>`;
  }).join("")}</div>`).join("");
}

function showOsk(el) {
  if (!osk) buildOsk();
  oskTarget = el;
  numMode = wantsNumbers(el);
  draw();
  osk.classList.add("open");
  document.body.classList.add("osk-open");
  document.documentElement.style.setProperty("--osk-h", osk.offsetHeight + "px");
  setTimeout(() => el.scrollIntoView({ block: "nearest" }), 50);
}
export function hideOsk() {
  if (!osk) return;
  osk.classList.remove("open");
  document.body.classList.remove("osk-open");
  document.documentElement.style.setProperty("--osk-h", "0px");
  oskTarget = null;
}

export function initTouch() {
  applyTouchMode();
  matchMedia("(pointer: coarse)").addEventListener?.("change", applyTouchMode);
  // Barmoq bilan bosilganda Windows'ning o'z klaviaturasi o'rniga bizniki chiqadi
  document.addEventListener("pointerdown", (e) => {
    lastPointer = performance.now();
    const t = e.target.closest("input,textarea");
    if (t && isTouch() && oskSetting() && textLike(t)) {
      if (t.getAttribute("inputmode") && !t.dataset.im) t.dataset.im = t.getAttribute("inputmode");
      t.setAttribute("inputmode", "none");
    }
  }, true);
  // allaqachon fokusdagi maydonga bosilsa ham ochilsin
  document.addEventListener("click", (e) => {
    const t = e.target.closest?.("input,textarea");
    if (t && isTouch() && oskSetting() && textLike(t) && !t.matches("[data-np]") && oskTarget !== t) showOsk(t);
  }, true);
  document.addEventListener("focusin", (e) => {
    const t = e.target;
    if (!isTouch() || !oskSetting() || !textLike(t) || t.matches("[data-np]")) return;
    // dastur o'zi fokus berganda (masalan, Kassa qidiruvi) klaviatura chiqmaydi — faqat barmoq bilan bosilganda
    // (click ishlovchisi) ochiladi; ochiq bo'lsa, keyingi maydonga o'tadi.
    if (osk && osk.classList.contains("open")) showOsk(t);
  });
  document.addEventListener("focusout", () => {
    setTimeout(() => {
      const a = document.activeElement;
      if (!a || !textLike(a) || a.matches("[data-np]")) hideOsk();
    }, 120);
  });
  // modal yopilsa klaviatura ham yopiladi
  new MutationObserver(() => { if (oskTarget && !oskTarget.isConnected) hideOsk(); })
    .observe(document.body, { childList: true, subtree: true });
}

// Modal oynaga yon tomondan numpad qo'shadi (faqat sensorli rejimda ko'rinadi).
export function withNumpad(m, selector, onEnter) {
  const b = m.body;
  b.querySelectorAll(selector).forEach((i) => i.setAttribute("data-np", ""));
  const inner = document.createElement("div");
  inner.style.minWidth = "0";
  while (b.firstChild) inner.append(b.firstChild);
  const layout = document.createElement("div");
  layout.className = "np-layout";
  layout.append(inner, numpad(b, { onEnter }));
  b.append(layout);
  m.el.querySelector(".modal")?.classList.add("np");
}
