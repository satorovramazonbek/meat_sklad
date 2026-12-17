// Chop etish: 1) chek printeri (ESC/POS), 2) yorliq/shtrix-kod printeri (TSPL).
// Desktop ilovada (exe) baytlar to'g'ridan-to'g'ri printerga ketadi va ikkalasi bir vaqtda ishlaydi.
// Brauzer/Telegram'da — HTML ko'rinishida tizim chop etish oynasi ochiladi.
import { api, esc, money, qty, state, toast } from "./core.js";

export const desktop = () => (window.pywebview && window.pywebview.api) || null;
// Desktop ilova o'z user-agent belgisini qo'yadi — brauzerda kutilmaydi.
export const isDesktopApp = /GoshtSkladDesktop/.test(navigator.userAgent);
export const waitDesktop = new Promise((res) => {
  if (desktop() || !isDesktopApp) return res(!!desktop());
  window.addEventListener("pywebviewready", () => res(true));
  setTimeout(() => res(!!desktop()), 4000);
});

const LS = "printers";
export async function getPrinterConf() {
  const d = desktop();
  let conf = {};
  try { conf = d ? await d.get_config() : JSON.parse(localStorage.getItem(LS) || "{}"); } catch { conf = {}; }
  return { receipt_printer: "", label_printer: "", print_receipt: true, print_labels: false, ...conf };
}
export async function savePrinterConf(conf) {
  const d = desktop();
  if (d) await d.set_config(conf);
  else localStorage.setItem(LS, JSON.stringify(conf));
}
export async function listPrinters() {
  const d = desktop();
  if (!d) return [];
  try { return await d.list_printers(); } catch { return []; }
}

async function sendRaw(printer, b64, title) {
  const d = desktop();
  const r = await d.print_raw(printer, b64, title);
  if (r && r.ok === false) throw new Error(r.error || "Printer xatosi");
}

// ---------- chek ----------
export async function printReceipt(saleId) {
  const conf = await getPrinterConf();
  if (desktop() && conf.receipt_printer) {
    const { data } = await api(`/api/print/receipt/${saleId}`);
    await sendRaw(conf.receipt_printer, data, `Chek ${saleId}`);
    return "raw";
  }
  const sale = await api(`/api/sales/${saleId}`);
  browserPrint(receiptHtml(sale), Number(state.settings.receipt_paper_mm || 80));
  return "html";
}

// ---------- yorliq ----------
// labels: [{product_id, qty, copies}]
export async function printLabels(labels) {
  if (!labels.length) return;
  const conf = await getPrinterConf();
  const res = await api("/api/print/labels", { method: "POST", body: { labels } });
  if (desktop() && conf.label_printer) {
    await sendRaw(conf.label_printer, res.data, "Yorliq");
    return res;
  }
  browserPrint(res.labels.map(labelHtml).join(""), Number(state.settings.label_width_mm || 58), true);
  return res;
}

// Sotuvdan keyin chek va yorliqlarni BIR VAQTDA chiqarish
export async function printAfterSale(sale, { receipt, labels }) {
  const jobs = [];
  if (receipt) jobs.push(printReceipt(sale.id).then(() => "chek"));
  if (labels) {
    const list = sale.items.map((i) => ({ product_id: i.product_id, qty: i.qty, copies: 1 }));
    jobs.push(printLabels(list).then(() => "yorliq"));
  }
  const res = await Promise.allSettled(jobs);
  res.forEach((r) => { if (r.status === "rejected") toast("Chop etilmadi: " + r.reason.message, "bad"); });
}

export async function testPrint(kind) {
  const conf = await getPrinterConf();
  const printer = kind === "receipt" ? conf.receipt_printer : conf.label_printer;
  if (!desktop()) throw new Error("Printerga to'g'ridan-to'g'ri chop etish faqat desktop ilovada ishlaydi");
  if (!printer) throw new Error("Avval printerni tanlang");
  const { data } = await api(kind === "receipt" ? "/api/print/test-receipt" : "/api/print/test-label");
  await sendRaw(printer, data, "Sinov");
}

// ---------- brauzer uchun HTML ----------
function browserPrint(html, widthMm, labels = false) {
  let frame = document.getElementById("print-frame");
  if (frame) frame.remove();
  frame = document.createElement("iframe");
  frame.id = "print-frame";
  frame.style.cssText = "position:fixed;width:0;height:0;border:0;right:0;bottom:0";
  document.body.append(frame);
  const css = `@page{size:${widthMm}mm auto;margin:0}body{margin:0;font-family:Arial,sans-serif;color:#000;width:${widthMm}mm}
    .r{padding:3mm 3mm 6mm;font-size:12px}.c{text-align:center}.b{font-weight:700}.big{font-size:17px}
    .l{display:flex;justify-content:space-between;gap:6px}.sep{border-top:1px dashed #000;margin:4px 0}
    .lb{width:${widthMm}mm;height:${state.settings.label_height_mm || 40}mm;padding:2mm;box-sizing:border-box;page-break-after:always;
        display:flex;flex-direction:column;align-items:center;justify-content:space-between;font-size:11px}
    .lb .n{font-weight:700;font-size:14px;text-align:center}.lb .s{font-weight:800;font-size:17px}svg{max-width:100%}`;
  const doc = frame.contentDocument;
  doc.open();
  doc.write(`<html><head><style>${css}</style></head><body>${html}</body></html>`);
  doc.close();
  setTimeout(() => { frame.contentWindow.focus(); frame.contentWindow.print(); }, 150);
}

export function receiptHtml(s) {
  const st = state.settings;
  const L = (a, b, cls = "") => `<div class="l ${cls}"><span>${a}</span><span>${b}</span></div>`;
  return `<div class="r">
    <div class="c b big">${esc(st.shop_name)}</div>
    ${st.shop_address ? `<div class="c">${esc(st.shop_address)}</div>` : ""}${st.shop_phone ? `<div class="c">${esc(st.shop_phone)}</div>` : ""}
    <div class="sep"></div>${L("Chek № " + (s.no || s.id), new Date(s.created_at).toLocaleString("ru-RU").slice(0, 17))}
    ${s.user ? L("Sotuvchi:", esc(s.user)) : ""}${s.customer ? L("Xaridor:", esc(s.customer)) : ""}
    ${s.status === "void" ? '<div class="c b">*** BEKOR QILINGAN ***</div>' : ""}<div class="sep"></div>
    ${s.items.map((i) => `<div class="b">${esc(i.name)}</div>${L(`&nbsp;&nbsp;${qty(i.qty, i.unit)} × ${money(i.price)}`, money(i.total))}`).join("")}
    <div class="sep"></div>
    ${s.discount ? L("Jami:", money(s.subtotal)) + L("Chegirma:", "−" + money(s.discount)) : ""}
    ${L("TO'LOV:", money(s.total) + " so'm", "b big")}
    ${s.paid_cash ? L("Naqd:", money(s.paid_cash)) : ""}${s.paid_card ? L("Karta:", money(s.paid_card)) : ""}${s.paid_transfer ? L("O'tkazma:", money(s.paid_transfer)) : ""}${s.paid_other ? L("Boshqa:", money(s.paid_other)) : ""}
    ${s.debt ? L("Qarzga:", money(s.debt), "b") : ""}
    ${s.customer && s.customer_debt != null ? '<div class="sep"></div>' + L("Umumiy qarzingiz:", money(s.customer_debt) + " so'm", "b") : ""}
    <div class="sep"></div><div class="c">${esc(st.receipt_footer || "")}</div></div>`;
}

export function labelHtml(l) {
  return `<div class="lb"><div style="font-size:10px">${esc(state.settings.shop_name)}</div><div class="n">${esc(l.name)}</div>
    <div style="display:flex;justify-content:space-between;width:100%"><span>${qty(l.qty, l.unit)}</span><span>${money(l.price)}/${l.unit}</span></div>
    <div class="s">${money(l.total)} so'm</div>${ean13Svg(l.code, 1.6, 34)}<div style="font-size:9px">${new Date().toLocaleString("ru-RU").slice(0, 17)}</div></div>`.repeat(l.copies || 1);
}

// ---------- EAN-13 SVG ----------
const L_ = ["0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011"];
const G_ = L_.map((c) => [...c].reverse().map((b) => (b === "0" ? "1" : "0")).join(""));
const R_ = L_.map((c) => [...c].map((b) => (b === "0" ? "1" : "0")).join(""));
const PAR = ["LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL"];
export function ean13Svg(code, m = 2, hgt = 50, color = "#000") {
  if (!/^\d{13}$/.test(code)) return "";
  const d = code.split("").map(Number);
  let bits = "101";
  for (let i = 1; i <= 6; i++) bits += (PAR[d[0]][i - 1] === "L" ? L_ : G_)[d[i]];
  bits += "01010";
  for (let i = 7; i <= 12; i++) bits += R_[d[i]];
  bits += "101";
  const qz = 9;
  let rects = "";
  [...bits].forEach((b, i) => {
    if (b === "1") {
      const guard = i < 3 || (i >= 45 && i < 50) || i >= 92;
      rects += `<rect x="${(qz + i) * m}" y="0" width="${m}" height="${hgt + (guard ? 6 : 0)}"/>`;
    }
  });
  const W = (95 + qz * 2) * m, fs = 7 * m;
  const t = (s, x) => `<text x="${x}" y="${hgt + 6 + fs}" font-size="${fs}" text-anchor="middle" font-family="monospace">${s}</text>`;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${hgt + 8 + fs}" viewBox="0 0 ${W} ${hgt + 8 + fs}" fill="${color}">${rects}
    ${t(code[0], 4 * m)}${t(code.slice(1, 7), (qz + 3 + 21) * m)}${t(code.slice(7), (qz + 50 + 21) * m)}</svg>`;
}
