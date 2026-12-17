// Kassa: tovar tanlash (kg / gramm / summa / dona), savatcha, xaridor, naqd + karta + qarz.
import { withNumpad } from "../touch.js";
import { $, $$, api, confirmBox, esc, fail, h, icon, isAdmin, locName, modal, stk, money, moneyInput, parseNum, qty, som, state, toast, unitName } from "../core.js";
import { getPrinterConf, printAfterSale, savePrinterConf } from "../print.js";
import { pickCustomer } from "./customers.js";

let products = [], cats = [], cart = [], customer = null, catId = 0, root;
let pendingW = null, pendingCode = null, qtyFill = null;   // tarozi faqat og'irlik bergan bo'lsa: mahsulot tanlanguncha kutadi
const isWeighCode = (v) => /^2\d{12}$/.test(v);
const save = () => localStorage.setItem("cart", JSON.stringify({ cart, customer }));
const load = () => { try { const d = JSON.parse(localStorage.getItem("cart") || "{}"); cart = d.cart || []; customer = d.customer || null; } catch { cart = []; } };
const lineTotal = (l) => Math.round(l.price * l.qty);
const subtotal = () => cart.reduce((s, l) => s + lineTotal(l), 0);
const allowNegative = () => !!state.settings.allow_negative_stock;
// Ombordagi qoldiq minus savatchadagi (tahrirlanayotgan qatordan tashqari)
const available = (p, except = -1) => stk(p) - cart.reduce((s, l, i) =>
  s + (l.product_id === p.id && i !== except ? Number(l.qty) : 0), 0);
function checkStock(p, q, except = -1) {
  if (allowNegative()) return true;
  const left = Math.round(available(p, except) * 1000) / 1000;
  if (left <= 0) { fail(new Error(`«${p.name}» ${state.loc === "sklad" ? "skladda" : "omborda"} yo'q. Avval kirim qiling.`)); return false; }
  if (q > left + 1e-9) { fail(new Error(`«${p.name}» omborda yetarli emas: ${qty(left, p.unit)} qoldi`)); return false; }
  return true;
}

const POS = {
  async render(el) {
    root = el;
    load();
    el.innerHTML = `<div class="pos">
      <div class="pos-left">
        <div class="row nowrap">
          <div class="input-wrap sp">${icon("search")}<input class="input" id="q" data-scan placeholder="Qidirish: nom, PLU yoki shtrix-kodni skanerlang" autocomplete="off"></div>
        </div>
        <div id="pw"></div>
        <div class="cats" id="cats"></div>
        <div class="tiles" id="tiles"></div>
      </div>
      <div class="card cart">
        <div class="card-h"><h2>Savatcha</h2><button class="btn sm ghost" id="clear">${icon("trash")} Tozalash</button></div>
        <div style="padding:10px 16px;border-bottom:1px solid var(--border)" id="cust"></div>
        <div class="cart-items" id="items"></div>
        <div class="cart-foot">
          <div class="total-line"><span class="muted" id="cnt"></span><span class="big" id="total">0</span></div>
          <button class="btn primary lg block" id="pay">${icon("wallet")} To'lash <span class="faint" style="color:inherit;opacity:.7">F9</span></button>
        </div>
      </div></div>`;
    const q = $("#q", el);
    // Skaner raqamlarni tez yozadi: har raqamda ro'yxatni qayta chizmaymiz (sekinlashib, kod buziladi)
    let rt = 0;
    q.addEventListener("input", () => {
      clearTimeout(rt);
      if (/^\d+$/.test(q.value.trim())) rt = setTimeout(renderTiles, 250); else renderTiles();
    });
    q.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const v = q.value.trim();
        if (/^\d{4,}$/.test(v)) { q.value = ""; renderTiles(); this.onScan(v); return; }
        const list = filtered();
        if (list.length === 1) { q.value = ""; pick(list[0]); renderTiles(); }
      }
    });
    $("#clear", el).onclick = () => { cart = []; customer = null; save(); renderCart(); };
    $("#pay", el).onclick = openPay;
    document.addEventListener("keydown", hotkeys);
    await refresh();
    renderCart();
    renderPending();
    q.focus();
  },
  destroy() { document.removeEventListener("keydown", hotkeys); },
  async onScan(code) {
    try {
      // Bitta yorliq ikki marta skanerlansa — takroriy sotuv bo'lmasin
      if (isWeighCode(code) && (cart.some((l) => l.code === code) || pendingCode === code) &&
          !(await confirmBox("Bu yorliq allaqachon savatchada. Yana qo'shilsinmi?", { ok: "Ha, yana qo'shish" }))) return;
      const r = await api("/api/products/scan/" + encodeURIComponent(code));
      if (!r.product && r.weight) {
        if (qtyFill && qtyFill(r.weight)) return;          // miqdor oynasi ochiq: og'irlik o'sha mahsulotga
        pendingW = r.weight; pendingCode = code; renderPending();
        toast(`Tarozi: ${qty(r.weight, "kg")} — endi mahsulotni tanlang`, "ok");
        return;
      }
      const p = products.find((x) => x.id === r.product.id) || r.product;
      if (r.qty) { if (!checkStock(p, r.qty)) return; addLine(p, r.qty, p.price, true, code); toast(`${p.name}: ${qty(r.qty, p.unit)}`, "ok"); }
      else if (p.unit === "dona") { if (checkStock(p, 1)) addLine(p, 1, p.price); }
      else openQty(p);
    } catch (e) { fail(e); }
  },
};

// Skaner klaviatura kabi tez yozadi (+ Enter). Kursor maydonda bo'lmasa ham (tugma bosilgandan keyin)
// kodni ushlab olamiz: tarozi yorlig'i 2|000000|01218|6 -> 1218 g.
let scanBuf = "", scanAt = 0;
function hotkeys(e) {
  const t = e.target, typing = t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT");
  if (!typing && !document.querySelector(".overlay")) {
    const now = Date.now();
    if (now - scanAt > 300) scanBuf = "";        // skaner (sekin kompyuterda ham) shu oraliqda yozadi
    scanAt = now;
    if (/^\d$/.test(e.key)) { scanBuf += e.key; e.preventDefault(); return; }
    if (e.key === "Enter" && /^\d{8,}$/.test(scanBuf)) {
      e.preventDefault(); const code = scanBuf; scanBuf = "";
      POS.onScan(code); $("#q", root)?.focus();
      return;
    }
  }
  if (document.querySelector(".overlay")) return;
  if (e.key === "F9" || (e.ctrlKey && e.key === "Enter")) { e.preventDefault(); openPay(); }
}

async function refresh() {
  [products, cats] = await Promise.all([api("/api/products?location=" + state.loc), api("/api/categories")]);
  const cnt = (id) => products.filter((p) => !id || p.category_id === id).length;
  $("#cats", root).innerHTML = [{ id: 0, name: "Hammasi" }, ...cats.filter((c) => cnt(c.id))]
    .map((c) => `<button class="chip ${c.id === catId ? "on" : ""}" data-id="${c.id}">${esc(c.name)} <span class="cnt">${cnt(c.id)}</span></button>`).join("");
  $$("#cats .chip", root).forEach((b) => (b.onclick = () => {
    catId = Number(b.dataset.id);
    $$("#cats .chip", root).forEach((x) => x.classList.toggle("on", x === b));
    renderTiles();
  }));
  renderTiles();
}

function filtered() {
  const s = ($("#q", root)?.value || "").trim().toLowerCase();
  return products.filter((p) => (!catId || p.category_id === catId) &&
    (!s || p.name.toLowerCase().includes(s) || String(p.plu) === s || p.barcode === s));
}

function renderTiles() {
  const list = filtered().sort((a, b) => (stk(a) <= 0) - (stk(b) <= 0));   // omborda yo'qlari oxirida
  const t = $("#tiles", root);
  if (!list.length) { t.innerHTML = `<div class="empty" style="grid-column:1/-1">${icon("box")}Tovar topilmadi</div>`; return; }
  t.innerHTML = list.map((p) => `<button class="tile ${stk(p) <= 0 ? "out" : stk(p) <= p.min_stock ? "low" : ""}" data-id="${p.id}">
      <span class="nm">${esc(p.name)}</span><span class="st">PLU ${p.plu} · ${stk(p) <= 0 ? `<b>${state.loc === "sklad" ? "skladda" : "omborda"} yo'q</b>` : "qoldiq " + qty(stk(p), p.unit)}</span>
      <span class="pr">${money(p.price)} <small class="faint">/${unitName(p.unit)}</small></span></button>`).join("");
  $$(".tile", t).forEach((b) => (b.onclick = () => pick(products.find((x) => x.id === Number(b.dataset.id)))));
}

function pick(p) {
  if (!allowNegative() && available(p) <= 0) return fail(new Error(`«${p.name}» ${state.loc === "sklad" ? "skladda" : "omborda"} yo'q. Avval kirim qiling.`));
  if (pendingW && p.unit === "kg") {
    if (!checkStock(p, pendingW)) return;
    addLine(p, pendingW, p.price, true, pendingCode);
    toast(`${p.name}: ${qty(pendingW, "kg")}`, "ok");
    pendingW = pendingCode = null; renderPending();
    return;
  }
  openQty(p);
}

function renderPending() {
  const box = $("#pw", root);
  if (!box) return;
  box.innerHTML = pendingW ? `<div class="row nowrap card pad scale-pending">
      ${icon("barcode")}<div class="sp"><div class="muted" style="font-size:.85rem">Tarozidan olindi — endi mahsulotni bosing</div>
      <div class="num" style="font-size:2rem;font-weight:800;line-height:1.1">${qty(pendingW, "kg")}</div></div>
      <button class="btn ghost" id="pwx" title="Bekor qilish">${icon("x")}</button></div>` : "";
  root.classList.toggle("weigh-wait", !!pendingW);
  if (pendingW) $("#pwx", box).onclick = () => { pendingW = pendingCode = null; renderPending(); };
}

function addLine(p, q, price, fromLabel = false, code = null) {
  const same = !fromLabel && cart.find((l) => l.product_id === p.id && l.price === price && !l.label);
  if (same) same.qty = Math.round((same.qty + q) * 1000) / 1000;
  else cart.push({ product_id: p.id, name: p.name, unit: p.unit, qty: q, price, base_price: p.price, label: fromLabel, code });
  save();
  renderCart();
}

function renderCart() {
  const box = $("#items", root);
  if (!box) return;
  $("#cust", root).innerHTML = customer
    ? `<div class="row nowrap"><span class="badge pri">${icon("users")} ${esc(customer.name)}</span>
        ${customer.balance > 0 ? `<span class="badge bad">qarzi ${money(customer.balance)}</span>` : ""}<span class="sp"></span>
        <button class="btn sm ghost" id="cx">${icon("x")}</button></div>`
    : `<button class="btn sm block" id="cpick">${icon("users")} Xaridorni tanlash (hamkor / qarzga)</button>`;
  if ($("#cx", root)) $("#cx", root).onclick = () => { customer = null; save(); renderCart(); };
  if ($("#cpick", root)) $("#cpick", root).onclick = async () => { const c = await pickCustomer(); if (c) { customer = c; save(); renderCart(); } };
  if (!cart.length) box.innerHTML = `<div class="empty">${icon("cart")}Savatcha bo'sh.<br>Tovarni tanlang yoki yorliqni skanerlang.</div>`;
  else box.innerHTML = cart.map((l, i) => `<div class="ci">
      <div class="nm">${esc(l.name)} ${l.label ? `<span class="badge info" title="Yorliqdan">${icon("barcode")}</span>` : ""}</div>
      <div class="tt">${money(lineTotal(l))}</div>
      <div class="meta">${qty(l.qty, l.unit)} × ${money(l.price)}${l.price !== l.base_price ? ` <s class="faint">${money(l.base_price)}</s> <span class="badge warn">narx o'zgargan</span>` : ""}</div>
      <div class="act"><button class="btn sm ghost icon" data-e="${i}" title="O'zgartirish">${icon("edit")}</button>
        <button class="btn sm ghost icon" data-d="${i}" title="O'chirish">${icon("trash")}</button></div></div>`).join("");
  $$("[data-d]", box).forEach((b) => (b.onclick = () => { cart.splice(Number(b.dataset.d), 1); save(); renderCart(); }));
  $$("[data-e]", box).forEach((b) => (b.onclick = () => {
    const i = Number(b.dataset.e), l = cart[i];
    const p = products.find((x) => x.id === l.product_id) || { ...l, id: l.product_id, price: l.base_price, stock: 0 };
    openQty(p, l, i);
  }));
  const kg = cart.filter((l) => l.unit === "kg").reduce((s, l) => s + l.qty, 0);
  $("#cnt", root).textContent = cart.length ? `${cart.length} ta tovar${kg ? " · " + qty(kg, "kg") : ""}` : "Jami";
  $("#total", root).textContent = som(subtotal());
  $("#pay", root).disabled = !cart.length;
}

// ---------- miqdor oynasi ----------
function openQty(p, line = null, index = -1) {
  if (!p) return;
  const isKg = p.unit === "kg";
  let mode = isKg ? "kg" : "dona";
  const presets = { kg: [0.5, 1, 1.5, 2, 3, 5, 10, 20], g: [100, 200, 250, 300, 400, 500, 700, 800],
    sum: [10000, 20000, 30000, 50000, 100000, 150000, 200000, 500000], dona: [1, 2, 3, 4, 5, 6, 10, 20] };
  const body = h(`<div class="stack">
    <div class="row"><span class="badge">PLU ${p.plu ?? ""}</span><span class="muted">${locName(state.loc)} qoldig'i: ${qty(stk(p), p.unit)}</span></div>
    ${isKg ? `<div class="seg full" id="mode"><button data-m="kg" class="on">Kilogramm</button><button data-m="g">Gramm</button><button data-m="sum">Summa bo'yicha</button></div>` : ""}
    <div class="row nowrap">${!isKg ? `<button class="btn lg icon" id="mn">${icon("minus")}</button>` : ""}
      <input class="input big" id="v" autocomplete="off" inputmode="decimal">
      ${!isKg ? `<button class="btn lg icon" id="pl">${icon("plus")}</button>` : `<span class="badge" id="u" style="font-size:1rem;padding:8px 12px">kg</span>`}</div>
    <div class="quick" id="qk"></div>
    <div class="field"><label>Sotish narxi (1 ${unitName(p.unit)} uchun) · <span class="muted">bazada: ${money(p.price)}</span></label>
      <div class="row nowrap"><input class="input" id="pr" data-money style="font-size:1.25rem;font-weight:700">
        <button type="button" class="btn" id="prr" title="Bazadagi narxga qaytarish">${icon("refresh")} ${money(p.price)}</button></div>
      <div class="row" id="prx" style="display:none;margin-top:6px"><span class="badge warn" id="prd"></span>
        ${isAdmin() && !state.readOnly ? `<label class="check"><input type="checkbox" id="prsave"> Bazadagi narxni ham shunga o'zgartirish</label>` : ""}</div></div>
    <div class="muted" style="font-size:.88rem">Omborda: <b>${qty(Math.max(0, available(p, line ? index : -1)), p.unit)}</b></div>
    <div class="card pad" style="background:var(--surface-2);box-shadow:none"><div class="total-line"><span class="muted" id="calc"></span><span class="big" id="sum" style="font-size:1.5rem"></span></div></div>
  </div>`);
  const m = modal({ title: p.name, body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary lg" data-ok>${icon("check")} ${line ? "Saqlash" : "Savatchaga"}</button>` });
  const v = $("#v", body), pr = moneyInput($("#pr", body));
  pr.value = money(line ? line.price : p.price);
  const price = () => parseNum(pr.value);
  const kgVal = () => {
    const n = parseNum(v.value);
    if (mode === "kg") return n;
    if (mode === "g") return n / 1000;
    if (mode === "sum") return price() ? Math.round((n / price()) * 1000) / 1000 : 0;
    return Math.round(n);
  };
  const setMode = (md, keep = true) => {
    const cur = kgVal();
    mode = md;
    v.dataset.im = md === "kg" ? "decimal" : "numeric";   // gramm, so'm va dona — butun son
    $$("#mode button", body).forEach((b) => b.classList.toggle("on", b.dataset.m === md));
    if ($("#u", body)) $("#u", body).textContent = { kg: "kg", g: "gramm", sum: "so'm" }[md];
    if (keep && cur) v.value = md === "kg" ? String(cur).replace(".", ",") : md === "g" ? Math.round(cur * 1000) : money(Math.round(cur * price()));
    $("#qk", body).innerHTML = presets[md].map((x) => `<button class="btn" data-q="${x}">${md === "sum" ? money(x) : md === "kg" ? String(x).replace(".", ",") + " kg" : md === "g" ? x + " g" : x}</button>`).join("");
    $$("#qk button", body).forEach((b) => (b.onclick = () => { v.value = md === "sum" ? money(b.dataset.q) : String(b.dataset.q).replace(".", ","); upd(); v.focus(); }));
    upd(); v.focus(); v.select();
  };
  const upd = () => {
    const q = kgVal();
    const diff = price() - Number(p.price);
    $("#prx", body).style.display = price() && diff ? "" : "none";
    if (diff) $("#prd", body).textContent = `Narx o'zgardi: ${money(p.price)} → ${money(price())} (${diff > 0 ? "+" : "−"}${money(Math.abs(diff))})`;
    pr.style.borderColor = diff ? "var(--warn)" : "";
    $("#calc", body).textContent = q ? `${qty(q, p.unit)} × ${money(price())}` : "Miqdorni kiriting";
    $("#sum", body).textContent = som(Math.round(q * price()));
  };
  v.addEventListener("input", () => { if (mode === "sum") { const d = v.value.replace(/\D/g, ""); v.value = d ? money(Number(d)) : ""; } upd(); });
  pr.addEventListener("input", upd);
  $("#prr", body).onclick = () => { pr.value = money(p.price); upd(); v.focus(); };
  $$("#mode button", body).forEach((b) => (b.onclick = () => setMode(b.dataset.m)));
  if ($("#mn", body)) {
    $("#mn", body).onclick = () => { v.value = Math.max(1, kgVal() - 1); upd(); };
    $("#pl", body).onclick = () => { v.value = kgVal() + 1; upd(); };
  }
  v.value = line ? (isKg ? String(line.qty).replace(".", ",") : line.qty) : isKg ? "" : 1;
  setMode(mode, false);
  if (line) { v.value = isKg ? String(line.qty).replace(".", ",") : line.qty; upd(); v.select(); }
  const ok = () => {
    const q = kgVal();
    if (!(q > 0)) return fail(new Error("Miqdorni kiriting"));
    if (q > (isKg ? 999 : 99999)) return fail(new Error(`Miqdor juda katta: ${qty(q, p.unit)}. Tekshirib qayta kiriting.`));
    if (!(price() > 0)) return fail(new Error("Narxni kiriting"));
    if (!checkStock(p, q, line ? index : -1)) return;
    if ($("#prsave", body)?.checked && price() !== Number(p.price)) {
      api(`/api/products/${p.id}/price`, { method: "PUT", body: { price: price() } })
        .then((np) => { Object.assign(p, np); cart.forEach((l) => { if (l.product_id === p.id) l.base_price = np.price; });
          save(); renderCart(); renderTiles(); toast(`${p.name}: bazadagi narx ${money(np.price)}`, "ok"); })
        .catch(fail);
    }
    if (line) { Object.assign(cart[index], { qty: q, price: price() }); save(); renderCart(); }
    else addLine(p, q, price());
    m.close();
    $("#q", root)?.focus();
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const raw = v.value.replace(/\D/g, "");
    if (isWeighCode(raw)) { v.value = ""; upd(); scanInto(raw); return; }   // oyna ochiq paytda yorliq skanerlandi
    if (raw.length >= 8 && !/[.,]/.test(v.value)) {                    // kod chala o'qilgan — miqdor deb olmaymiz
      v.value = ""; upd(); return fail(new Error("Shtrix-kod to'liq o'qilmadi. Qayta skanerlang."));
    }
    ok();
  });
  if (isKg && !line) {
    qtyFill = (w) => {
      if (!document.body.contains(v)) { qtyFill = null; return false; }
      setMode("kg", false); v.value = String(w).replace(".", ","); upd(); v.select();
      return true;
    };
  }
  const scanInto = async (code) => {
    try {
      const r = await api("/api/products/scan/" + encodeURIComponent(code));
      if (!r.product && r.weight && isKg) { setMode("kg", false); v.value = String(r.weight).replace(".", ","); upd(); v.select(); }
      else if (r.product && r.product.id === p.id && r.qty) { setMode("kg", false); v.value = String(r.qty).replace(".", ","); upd(); v.select(); }
      else fail(new Error(isKg ? "Bu yorliq boshqa mahsulotniki" : "Tarozi yorlig'i faqat kg mahsulot uchun"));
    } catch (e) { fail(e); }
  };
  withNumpad(m, "#v, #pr", ok);
}

// ---------- to'lov oynasi ----------
async function openPay() {
  if (!cart.length || document.querySelector(".overlay")) return;
  const conf = await getPrinterConf();
  const sub = subtotal();
  const body = h(`<div class="stack">
    <div class="row pay-top"><div class="sp"><div class="muted">To'lanadigan summa</div><div style="font-size:2.1rem;font-weight:750;white-space:nowrap" class="num" id="tot"></div></div>
      <div class="field" style="width:170px"><label>Chegirma</label><input class="input" id="disc" data-money placeholder="0"></div></div>
    <div id="cbox"></div>
    <div class="pay-grid">
      <div class="field"><label>${icon("cash")} Naqd</label><input class="input big" id="cash" placeholder="0"></div>
      <div class="field"><label>${icon("card")} Karta <span class="faint" id="cauto" style="font-size:.8rem"></span></label><input class="input big" id="card" placeholder="0"></div>
    </div>
    <div class="pay-grid hidden" id="more">
      <div class="field"><label>${icon("wallet")} Bank o'tkazmasi</label><input class="input big" id="trf" placeholder="0"></div>
      <div class="field"><label>${icon("phone")} Boshqa (Click, Payme)</label><input class="input big" id="oth" placeholder="0"></div>
    </div>
    <div class="row pay-quick">
      <button class="btn" data-f="cash">Hammasi naqd</button><button class="btn" data-f="card">Hammasi karta</button>
      <button class="btn" data-f="rest">Qolgani kartaga</button><button class="btn" data-f="debt">Hammasi qarzga</button>
      <button class="btn ghost" id="mbtn">${icon("plus")} O'tkazma / Click</button>
    </div>
    <div class="pay-grid"><div class="pay-box debt"><div class="k">Qarzga yoziladi</div><div class="v" id="debt">0</div></div>
      <div class="pay-box"><div class="k">Qaytim</div><div class="v" id="chg">0</div></div></div>
    <div class="row">
      <label class="check"><input type="checkbox" id="pr1" ${conf.print_receipt ? "checked" : ""}> ${icon("printer")} Sotuv cheki</label>
      <label class="check"><input type="checkbox" id="pr2" ${conf.print_labels ? "checked" : ""}> ${icon("barcode")} Shtrix-kod yorliqlari</label>
    </div>
  </div>`);
  const m = modal({ title: "To'lov", body, size: "wide",
    foot: `<button class="btn" data-c>Ortga</button><button class="btn primary lg" data-ok>${icon("check")} Sotish (Enter)</button>` });
  const cash = moneyInput($("#cash", body)), card = moneyInput($("#card", body)), disc = moneyInput($("#disc", body));
  const trf = moneyInput($("#trf", body)), oth = moneyInput($("#oth", body));
  const xtra = () => parseNum(trf.value) + parseNum(oth.value);   // o'tkazma + boshqa
  $("#mbtn", body).onclick = () => { $("#more", body).classList.remove("hidden"); $("#mbtn", body).remove(); trf.focus(); };
  const total = () => Math.max(0, sub - Math.min(parseNum(disc.value), sub));
  const calc = () => {
    const t = total(), c = parseNum(cash.value), k = parseNum(card.value) + xtra();
    $("#tot", body).textContent = som(t);
    const debt = Math.max(0, t - c - k), change = Math.max(0, c + k - t);
    $("#debt", body).textContent = som(debt);
    $("#chg", body).textContent = som(change);
    $("#debt", body).parentElement.style.opacity = debt ? 1 : 0.5;
    $("#cbox", body).innerHTML = customer
      ? `<div class="row"><span class="badge pri" style="font-size:.95rem">${icon("users")} ${esc(customer.name)}</span>
          <span class="muted">hozirgi qarzi: <b>${som(customer.balance || 0)}</b>${debt ? ` → <b style="color:var(--bad)">${som((customer.balance || 0) + debt)}</b>` : ""}</span>
          <button class="btn sm ghost" id="chc">O'zgartirish</button></div>`
      : debt ? `<div class="row" style="color:var(--bad)">${icon("alert")} Qarzga sotish uchun xaridor tanlang <button class="btn sm" id="chc">${icon("users")} Xaridor tanlash</button></div>` : "";
    const chc = $("#chc", body);
    if (chc) chc.onclick = async () => { const c = await pickCustomer(); if (c) { customer = c; save(); renderCart(); calc(); } };
  };
  // Naqd yozilsa — qolgani avtomatik kartaga; karta qo'lda kamaytirilsa — yetmagani qarzga.
  let cardManual = false;
  const autoCard = () => {
    if (!cardManual) { const r = Math.max(0, total() - parseNum(cash.value) - xtra()); card.value = r ? money(r) : ""; }
    $("#cauto", body).textContent = cardManual ? "" : "· qolgani avtomatik";
  };
  cash.addEventListener("input", () => { autoCard(); calc(); });
  disc.addEventListener("input", () => { autoCard(); calc(); });
  [trf, oth].forEach((i) => i.addEventListener("input", () => {
    const max = Math.max(0, total() - (i === trf ? parseNum(oth.value) : parseNum(trf.value)));
    if (parseNum(i.value) > max) i.value = max ? money(max) : "";
    if (parseNum(cash.value) + xtra() > total()) cash.value = money(Math.max(0, total() - xtra()));
    autoCard(); calc();
  }));
  card.addEventListener("input", () => {
    cardManual = true;
    const max = Math.max(0, total() - parseNum(cash.value) - xtra());      // karta qolgan summadan oshmaydi
    if (parseNum(card.value) > max) card.value = max ? money(max) : "";
    autoCard(); calc();
  });
  $$("[data-f]", body).forEach((b) => (b.onclick = () => {
    const t = total();
    const z = () => { trf.value = ""; oth.value = ""; };
    if (b.dataset.f === "cash") { cash.value = money(t); cardManual = false; z(); }
    if (b.dataset.f === "card") { cash.value = ""; cardManual = false; z(); }
    if (b.dataset.f === "rest") cardManual = false;
    if (b.dataset.f === "debt") { cash.value = ""; card.value = ""; cardManual = true; z(); }
    autoCard(); calc();
  }));
  cash.value = money(sub);
  autoCard();
  calc();
  setTimeout(() => { cash.focus(); cash.select(); }, 40);
  let busy = false;
  const submit = async () => {
    if (busy) return;
    const t = total(), c = parseNum(cash.value), k = parseNum(card.value), tr = parseNum(trf.value), ot = parseNum(oth.value);
    if (k + tr + ot > t) return fail(new Error("Karta, o'tkazma va boshqa to'lovlar umumiy summadan oshmasin"));
    if (t - c - k - tr - ot > 0 && !customer) return fail(new Error("Qarzga sotish uchun xaridor tanlang"));
    busy = true;
    $("[data-ok]", m.el).disabled = true;
    const printReceipt = $("#pr1", body).checked, printLabels = $("#pr2", body).checked;
    savePrinterConf({ ...conf, print_receipt: printReceipt, print_labels: printLabels });
    try {
      const sale = await api("/api/sales", { method: "POST", body: { location: state.loc,
        items: cart.map((l) => ({ product_id: l.product_id, qty: l.qty, price: l.price })),
        discount: sub - t, paid_cash: c, paid_card: k, paid_transfer: tr, paid_other: ot, customer_id: customer ? customer.id : null } });
      m.close();
      toast(`Chek № ${sale.no} saqlandi${sale.change ? " · qaytim " + som(sale.change) : ""}${sale.debt ? " · qarz " + som(sale.debt) : ""}`, "ok");
      cart = []; customer = null; save(); renderCart();
      refresh();
      printAfterSale(sale, { receipt: printReceipt, labels: printLabels });
      if (sale.change) showChange(sale.change);
    } catch (e) { fail(e); busy = false; $("[data-ok]", m.el).disabled = false; }
  };
  $("[data-ok]", m.el).onclick = submit;
  $("[data-c]", m.el).onclick = m.close;
  body.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === "F9") { e.preventDefault(); submit(); } });
  withNumpad(m, "#cash, #card, #disc, #trf, #oth", submit);
}

function showChange(v) {
  const m = modal({ title: "Qaytim", body: `<div style="text-align:center;font-size:2.6rem;font-weight:800;padding:20px 0" class="num">${som(v)}</div>`,
    foot: `<button class="btn primary lg" data-ok autofocus>OK</button>` });
  $("[data-ok]", m.el).onclick = m.close;
  setTimeout(() => $("[data-ok]", m.el).focus(), 50);
}

export default POS;
