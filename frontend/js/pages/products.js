import { withNumpad } from "../touch.js";
import { $, $$, api, canEdit, canIntake, canStock, isKeeper, giveMode, oneLoc, shopOnly, LOCS, locName, state, stk, confirmBox, promptBox, dt, esc, fail, formData, h, icon, isAdmin, modal, money, moneyInput, parseNum, qty, som, toast, unitName } from "../core.js";
import { labelDialog } from "./labels.js";

let root, cats = [], catId = 0, archived = false;

export default {
  async render(el, { actions }) {
    root = el;
    if (canIntake()) {   // yangi tovar: egasi, mudir, omborchi; kategoriyalar — faqat egasi
      actions.innerHTML = `${canEdit() ? `<button class="btn" id="cat">${icon("tag")} <span class="hide-m">Kategoriyalar</span></button>` : ""}
        <button class="btn primary" id="add">${icon("plus")} <span class="hide-m">Yangi tovar</span></button>`;
      $("#add", actions).onclick = () => editProduct(null);
      if ($("#cat", actions)) $("#cat", actions).onclick = manageCategories;
    }
    el.innerHTML = `<div class="card"><div class="card-h" style="flex-wrap:wrap">
        <div class="input-wrap" style="flex:1;min-width:220px;max-width:380px">${icon("search")}<input class="input" id="q" placeholder="Nom, PLU yoki shtrix-kod"></div>
        <select class="input" id="c" style="width:auto"></select>
        ${isAdmin() ? `<label class="check"><input type="checkbox" id="arc"> Arxiv</label>` : ""}<span class="sp"></span><span class="muted" id="sum"></span></div>
      <div class="table-wrap" id="list"></div></div>`;
    let t;
    $("#q", el).oninput = () => { clearTimeout(t); t = setTimeout(load, 200); };
    $("#c", el).onchange = (e) => { catId = Number(e.target.value); load(); };
    if ($("#arc", el)) $("#arc", el).onchange = (e) => { archived = e.target.checked; load(); };
    await loadCats();
    await load();
  },
  onScan(code) {
    api("/api/products/scan/" + encodeURIComponent(code)).then((r) => openProduct(r.product.id))
      .catch(() => canIntake() ? confirmBox(`«${code}» kodli tovar yo'q. Shu kod bilan yangi tovar yaratilsinmi?`, { ok: "Yaratish" })
        .then((y) => y && editProduct(null, code)) : fail(new Error("Tovar topilmadi")));
  },
};

async function loadCats() {
  cats = await api("/api/categories");
  const sel = $("#c", root);
  if (sel) sel.innerHTML = `<option value="0">Barcha kategoriyalar</option>` + cats.map((c) => `<option value="${c.id}" ${c.id === catId ? "selected" : ""}>${esc(c.name)}</option>`).join("");
}

async function load() {
  if (!root || !root.isConnected) return;
  // faqat tanlangan joyning (Do'kon yoki Sklad) tovarlari — shu yerga qo'shilgan yoki shu yerga kelgan
  const list = await api(`/api/products?active=${!archived}&location=${oneLoc() || state.loc}&q=${encodeURIComponent($("#q", root).value)}${catId ? "&category_id=" + catId : ""}`);
  const kg = (l) => list.filter((p) => p.unit === "kg").reduce((s, p) => s + stk(p, l), 0);
  const locs = [oneLoc() || state.loc];   // har joy qoldig'i alohida: yuqoridagi Do'kon / Sklad tugmasi bilan almashadi
  $("#sum", root).textContent = `${list.length} ta tovar · ` + locs.map((l) => `${locName(l).toLowerCase()}da ${qty(kg(l), "kg")}`).join(" · ");
  const box = $("#list", root);
  if (!list.length) { box.innerHTML = `<div class="empty">${icon("box")}${locName(oneLoc() || state.loc)}da tovar yo'q</div>`; return; }
  box.innerHTML = `<table class="t"><thead><tr><th>Tovar</th><th class="hide-m">Kategoriya</th><th class="num">PLU</th>
    <th class="num">Narx</th>${isAdmin() ? '<th class="num hide-m">Tannarx</th>' : ""}<th class="num">${oneLoc() ? "Qoldiq" : "Qoldiq: " + locName(locs[0]).toLowerCase()}</th></tr></thead><tbody>
    ${list.map((p) => `<tr class="click" data-id="${p.id}"><td><b>${esc(p.name)}</b>${p.semi ? ' <span class="badge info">yarim tayyor</span>' : ""}${p.barcode ? `<div class="faint">${esc(p.barcode)}</div>` : ""}</td>
      <td class="hide-m muted">${esc(p.category)}</td><td class="num">${p.plu}</td><td class="num">${money(p.price)}<span class="faint">/${unitName(p.unit)}</span></td>
      ${isAdmin() ? `<td class="num hide-m muted">${money(p.cost_price)}</td>` : ""}
      ${locs.map((l) => `<td class="num"><span class="badge ${stk(p, l) <= 0 ? "bad" : stk(p, l) <= p.min_stock ? "warn" : "ok"}">${qty(stk(p, l), p.unit)}</span></td>`).join("")}</tr>`).join("")}</tbody></table>`;
  $$("tr[data-id]", box).forEach((tr) => (tr.onclick = () => openProduct(Number(tr.dataset.id))));
}

async function openProduct(id) {
  const all = await api(`/api/products?active=true`).then((a) => a.concat([]));
  let p = all.find((x) => x.id === id);
  if (!p) p = (await api(`/api/products?active=false`)).find((x) => x.id === id);
  if (!p) return fail(new Error("Tovar topilmadi"));
  const moves = await api(`/api/stock/moves?product_id=${id}&date_from=2000-01-01&limit=200`);
  const body = h(`<div class="stack">
    <div class="grid g4">
      ${(oneLoc() ? [oneLoc()] : ["shop", "sklad"]).map((l) => `<div class="card stat"><div class="lbl">${oneLoc() ? "Qoldiq" : locName(l) + "da"}</div><div class="val" style="font-size:1.25rem">${qty(stk(p, l), p.unit)}</div><div class="sub">minimal ${qty(p.min_stock, p.unit)}</div></div>`).join("")}
      <div class="card stat"><div class="lbl">Sotish narxi</div><div class="val">${money(p.price)}</div><div class="sub">1 ${unitName(p.unit)}</div></div>
      ${isAdmin() ? `<div class="card stat"><div class="lbl">Tannarx</div><div class="val">${money(p.cost_price)}</div><div class="sub">ustama ${p.cost_price ? Math.round(((p.price - p.cost_price) / p.cost_price) * 100) : 0}%</div></div>
      <div class="card stat"><div class="lbl">Ombordagi qiymati</div><div class="val" style="font-size:1.2rem">${som(Math.max(0, oneLoc() ? stk(p, oneLoc()) : stk(p, "shop") + stk(p, "sklad")) * p.cost_price)}</div></div>` : ""}
    </div>
    <div class="row">${isKeeper() && !state.readOnly ? (p.semi ? `<button class="btn primary" data-a="mk">${icon("meat")} Tayyorlash</button><button class="btn" data-a="in">${icon("in")} Kirim</button>`
      : `<button class="btn primary" data-a="in">${icon("in")} Kirim</button><button class="btn" data-a="mk">${icon("meat")} Tayyorlash</button>`) : ""}${canStock() ? `<button class="btn primary" data-a="in">${icon("in")} Kirim</button>${shopOnly() ? "" : giveMode() ? `<button class="btn" data-a="tr">${icon("out")} Do'konga berish</button>` : `<button class="btn" data-a="tr">${icon("refresh")} Ko'chirish</button>`}<button class="btn" data-a="off">${icon("minus")} Hisobdan chiqarish</button>
      <button class="btn" data-a="adj">${icon("scale")} Inventarizatsiya</button><button class="btn" data-a="mk">${icon("meat")} Tayyorlash</button>${canEdit() ? `<button class="btn" data-a="ed">${icon("edit")} Tahrirlash</button>` : ""}` : ""}
      <button class="btn w" data-a="lbl">${icon("barcode")} Yorliq</button>
      ${canEdit() ? `<span class="sp"></span><button class="btn danger" data-a="del">${icon("trash")}</button>` : ""}</div>
    <div class="muted">PLU: <b>${p.plu}</b> · Kategoriya: ${esc(p.category || "—")} · Shtrix-kod: ${esc(p.barcode || "—")}</div>
    <div class="card"><div class="card-h"><h3>Harakatlar tarixi</h3></div><div class="table-wrap" style="max-height:340px">
      ${moves.length ? `<table class="t"><thead><tr><th>Sana</th><th>Turi</th><th class="num">Miqdor</th><th class="hide-m">Izoh</th><th class="hide-m">Kim</th></tr></thead><tbody>
      ${moves.map((m) => `<tr><td>${dt(m.created_at)}</td><td><span class="badge ${m.qty > 0 ? "ok" : m.kind === "sale" ? "info" : "warn"}">${m.kind_text}</span> <span class="badge loc-${m.location}">${esc(m.location_text)}</span></td>
        <td class="num"><b>${m.qty > 0 ? "+" : ""}${qty(m.qty, m.unit)}</b></td><td class="hide-m muted">${[m.supplier, m.note, m.sale_no ? "Chek № " + m.sale_no : ""].filter(Boolean).map(esc).join(" · ")}</td><td class="hide-m faint">${esc(m.user)}</td></tr>`).join("")}
      </tbody></table>` : '<div class="empty">Harakat yo\'q</div>'}</div></div></div>`);
  const m = modal({ title: p.name, body, size: "xwide" });
  const again = () => { m.close(); load(); openProduct(id); };
  $$("[data-a]", body).forEach((b) => (b.onclick = async () => {
    const a = b.dataset.a;
    if (a === "in") stockDialog(p, "in", again);
    if (a === "off") stockDialog(p, "writeoff", again);
    if (a === "tr") transferDialog(p, again);
    if (a === "mk") produceDialog(p, again);
    if (a === "adj") stockDialog(p, "adjust", again);
    if (a === "ed") { m.close(); editProduct(p); }
    if (a === "lbl") labelDialog(p);
    if (a === "del" && (await confirmBox(`«${p.name}» o'chirilsinmi? Sotuvlari bo'lsa arxivga o'tkaziladi.`, { danger: true, ok: "O'chirish" }))) {
      await api(`/api/products/${p.id}`, { method: "DELETE" }).then((r) => toast(r.archived ? "Arxivga o'tkazildi" : "O'chirildi", "ok")).catch(fail);
      m.close(); load();
    }
  }));
}

export function stockDialog(p, kind, done) {
  const titles = { in: "Kirim (tovar keldi)", writeoff: "Hisobdan chiqarish (buzilgan, yo'qotish)", adjust: "Inventarizatsiya (haqiqiy qoldiq)" };
  const loc = state.loc;
  const body = h(`<form class="stack"><div class="muted">${esc(p.name)} · <span class="badge loc-${loc}">${locName(loc)}</span> qoldig'i: <b>${qty(stk(p, loc), p.unit)}</b></div>
    <div class="field"><label>${kind === "adjust" ? "Haqiqiy qoldiq" : "Miqdor"} (${unitName(p.unit)})</label><input class="input big" name="qty" inputmode="decimal" required></div>
    ${kind === "in" ? `<div class="grid g2"><div class="field"><label>Tannarx (1 ${unitName(p.unit)})</label><input class="input" name="cost_price" data-money value="${money(p.cost_price)}"></div>
      ${isKeeper() ? "" : `<div class="field"><label>Sotish narxi (1 ${unitName(p.unit)})</label><input class="input" name="price" data-money value="${money(p.price)}"></div>`}
      <div class="field"><label>Yetkazib beruvchi</label><input class="input" name="supplier"></div></div><div class="muted" id="tot"></div>` : ""}
    <div class="field"><label>Izoh</label><input class="input" name="note"></div></form>`);
  const m = modal({ title: `${titles[kind]} — ${locName(loc)}`, body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>Saqlash</button>` });
  if (kind === "in") {
    const cp = moneyInput($("[name=cost_price]", body));
    if ($("[name=price]", body)) moneyInput($("[name=price]", body));
    const upd = () => ($("#tot", body).innerHTML = `Jami: <b>${som(parseNum(body.qty.value) * parseNum(cp.value))}</b>`);
    body.qty.addEventListener("input", upd);
    cp.addEventListener("input", upd);
  }
  const ok = async () => {
    const d = formData(body);
    const q = parseNum(body.qty.value);
    const url = { in: "/api/stock/in", writeoff: "/api/stock/writeoff", adjust: "/api/stock/adjust" }[kind];
    const payload = kind === "adjust" ? { product_id: p.id, actual: q, note: d.note, location: loc }
      : { product_id: p.id, qty: q, note: d.note, cost_price: d.cost_price ?? undefined, supplier: d.supplier || "", location: loc,
          price: kind === "in" && d.price !== undefined && parseNum(d.price) !== Number(p.price) ? parseNum(d.price) : undefined };
    try { await api(url, { method: "POST", body: payload }); m.close(); toast("Saqlandi", "ok"); done && done(); } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
  withNumpad(m, "[name=qty], [name=cost_price]", ok);
}

// opts.semi — «Ishlab chiqarish → Yarim tayyor mahsulotlar»dan: faqat dona, kelgan miqdor yo'q; opts.done — saqlangach
export async function editProduct(p, barcode = "", opts = {}) {
  const semiMode = !!(opts.semi || p?.semi);
  if (!cats.length) cats = await api("/api/categories");
  const plu = p ? p.plu : (await api("/api/products/next-plu")).plu;
  const body = h(`<form class="stack">
    <div class="field"><label>Nomi</label><input class="input" name="name" required value="${esc(p?.name || "")}"></div>
    <div class="grid g2">
      <div class="field"><label>Kategoriya</label><select class="input" name="category_id"><option value="">—</option>${cats.map((c) => `<option value="${c.id}" ${p?.category_id === c.id ? "selected" : ""}>${esc(c.name)}</option>`).join("")}</select></div>
      <div class="field ${semiMode ? "hidden" : ""}"><label>O'lchov birligi</label><div class="seg" id="unit"><button type="button" data-u="kg">Kilogramm (kg / gramm)</button><button type="button" data-u="dona">Dona</button></div></div>
      <div class="field"><label>Sotish narxi (1 <span class="un">kg</span>)</label><input class="input" name="price" data-money value="${money(p?.price || 0)}"></div>
      ${semiMode ? `<div class="field"><label>Tannarx</label><div class="input" style="background:none;color:var(--muted)">${p ? money(p.cost_price) + " so'm · " : ""}tayyorlashda xom ashyodan hisoblanadi</div>
        <input type="hidden" name="cost_price" value="${p?.cost_price || 0}"></div>`
      : `<div class="field"><label>Tannarx (1 <span class="un">kg</span>)</label><input class="input" name="cost_price" data-money value="${money(p?.cost_price || 0)}"></div>`}
      <div class="field"><label>Minimal qoldiq (ogohlantirish)</label><input class="input" name="min_stock" inputmode="decimal" value="${p?.min_stock ?? 10}"></div>
      <label class="check ${semiMode && !p ? "hidden" : ""}" style="grid-column:1/-1"><input type="checkbox" name="semi" ${semiMode ? "checked" : ""}> <span><b>Yarim tayyor mahsulot</b> (kotlet, qiyma ...) —
        faqat DONA, o'zi kelmaydi: do'kondagi xom ashyodan «Ishlab chiqarish» orqali tayyorlanadi</span></label>
      ${p ? "" : `<div class="field arr"><label>Hozir kelgan miqdor (<span class="un">kg</span>)</label><input class="input" name="initial_stock" inputmode="decimal" value="0"></div>
      <div class="field arr"><label>Qayerga keldi</label>${oneLoc() || state.user.location
        ? `<div class="input" style="background:none"><span class="badge loc-${oneLoc() || state.user.location}">${locName(oneLoc() || state.user.location)}</span></div>`
        : `<div class="seg" id="nloc">${["shop", "sklad"].map((l) => `<button type="button" data-l="${l}" class="${state.loc === l ? "on" : ""}">${locName(l)}</button>`).join("")}</div>`}</div>`}
      <div class="field"><label>PLU (tarozi/yorliq kodi)</label><input class="input" name="plu" type="number" min="1" max="99999" value="${plu}"></div>
      <div class="field"><label>Shtrix-kod (ixtiyoriy)</label><input class="input" name="barcode" data-scan inputmode="numeric" autocomplete="off" value="${esc(p?.barcode || barcode)}" placeholder="skaner bilan o'qiting"></div>
    </div>
    <div id="dup"></div>
    ${p ? `<label class="check"><input type="checkbox" name="is_active" ${p.is_active ? "checked" : ""}> Faol (sotuvda)</label>` : ""}</form>`);
  const m = modal({ title: p ? (semiMode ? "Yarim tayyor mahsulotni tahrirlash" : "Tovarni tahrirlash") : (semiMode ? "Yangi yarim tayyor mahsulot" : "Yangi tovar"), body, size: "wide",
    foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>Saqlash</button>` });
  $$("[data-money]", body).forEach(moneyInput);
  let unit = semiMode ? "dona" : p?.unit || "kg";
  const setU = (u) => { unit = u; $$("#unit button", body).forEach((b) => b.classList.toggle("on", b.dataset.u === u)); $$(".un", body).forEach((s) => (s.textContent = unitName(u))); };
  $$("#unit button", body).forEach((b) => (b.onclick = () => setU(b.dataset.u)));
  setU(unit);
  let nloc = oneLoc() || state.user.location || state.loc;
  const semiU = () => {   // yarim tayyor: faqat dona, kelgan miqdor yo'q
    $$(".arr", body).forEach((x) => x.classList.toggle("hidden", body.semi.checked));
    if (body.semi.checked) setU("dona");
    $("#unit", body).closest(".field").classList.toggle("hidden", body.semi.checked);
  };
  body.semi.onchange = semiU; semiU();
  $$("#nloc button", body).forEach((b) => (b.onclick = () => { nloc = b.dataset.l; $$("#nloc button", body).forEach((x) => x.classList.toggle("on", x === b)); }));
  // Shu nomli tovar bor bo'lsa — yangisini yaratmasdan, mavjudiga kirim / tahrir
  const all = await api("/api/products?active=true").catch(() => []);
  const dupCheck = () => {
    const n = body.name.value.trim().toLowerCase();
    const same = n && all.find((x) => x.name.trim().toLowerCase() === n && (!p || x.id !== p.id));
    $("#dup", body).innerHTML = same ? `<div class="card pad row" style="box-shadow:none;border:2px solid var(--warn)">
        ${icon("alert")}<span class="sp"><b>«${esc(same.name)}»</b> allaqachon bor (PLU ${same.plu}, qoldiq ${qty(stk(same), same.unit)}).
        Yana kelgan bo'lsa — yangi tovar yaratmang, unga kirim qiling.</span>
        <button type="button" class="btn primary" id="dupin">${icon("in")} Kirim qilish</button>
        ${canEdit() ? `<button type="button" class="btn" id="duped">${icon("edit")} Tahrirlash</button>` : ""}</div>` : "";
    if (same) {
      $("#dupin", body).onclick = () => { m.close(); stockDialog(same, "in", load); };
      if ($("#duped", body)) $("#duped", body).onclick = () => { m.close(); editProduct(same); };
    }
  };
  if (!p) body.name.addEventListener("input", dupCheck);
  const ok = async () => {
    const d = formData(body);
    d.unit = unit;
    d.category_id = d.category_id ? Number(d.category_id) : null;
    d.min_stock = parseNum(d.min_stock);
    d.initial_stock = parseNum(d.initial_stock);
    if (!p) { d.is_active = true; d.location = nloc; }
    if (d.semi) d.initial_stock = 0;
    try {
      await api(p ? `/api/products/${p.id}` : "/api/products", { method: p ? "PUT" : "POST", body: d });
      m.close(); toast("Saqlandi", "ok"); opts.done ? opts.done() : load();
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
}

async function manageCategories() {
  const body = h(`<div class="stack"><form class="row nowrap" id="f"><input class="input" id="n" placeholder="Yangi kategoriya"><button class="btn primary">${icon("plus")}</button></form><div id="l"></div></div>`);
  const m = modal({ title: "Kategoriyalar", body, onClose: () => { loadCats(); load(); } });
  const draw = async () => {
    cats = await api("/api/categories");
    $("#l", body).innerHTML = `<table class="t"><tbody>${cats.map((c) => `<tr><td>${esc(c.name)}</td><td class="num faint">${c.products} ta</td>
      <td class="num"><button class="btn sm ghost" data-e="${c.id}">${icon("edit")}</button><button class="btn sm ghost" data-d="${c.id}">${icon("trash")}</button></td></tr>`).join("")}</tbody></table>`;
    $$("[data-e]", body).forEach((b) => (b.onclick = async () => {
      const c = cats.find((x) => x.id === Number(b.dataset.e));
      const name = await promptBox("Kategoriya nomi", c.name);
      if (name) { await api(`/api/categories/${c.id}`, { method: "PUT", body: { name } }).catch(fail); draw(); }
    }));
    $$("[data-d]", body).forEach((b) => (b.onclick = async () => {
      if (await confirmBox("Kategoriya o'chirilsinmi? Tovarlar o'chmaydi.", { danger: true, ok: "O'chirish" })) {
        await api(`/api/categories/${b.dataset.d}`, { method: "DELETE" }).catch(fail); draw();
      }
    }));
  };
  $("#f", body).onsubmit = async (e) => {
    e.preventDefault();
    const n = $("#n", body);
    if (!n.value.trim()) return;
    await api("/api/categories", { method: "POST", body: { name: n.value } }).then(() => (n.value = "")).catch(fail);
    draw();
  };
  draw();
}

// Ko'chirish: odatda skladdan do'konga
// Sklad serveri (do'kon bazasi alohida): skladdan do'konga berish — faqat sklad qoldig'idan ayiriladi,
// tarixda "Do'konga ... berildi" deb qoladi.
function giveDialog(p, done) {
  const body = h(`<form class="stack">
    <div class="card stat"><div class="lbl">Skladda</div><div class="val">${qty(stk(p, "sklad"), p.unit)}</div></div>
    <div class="field"><label>Do'konga qancha berildi (${unitName(p.unit)})</label><input class="input big" name="qty" inputmode="decimal" required></div>
    <div class="row"><button type="button" class="btn sm" id="all">Hammasini</button></div>
    <div class="field"><label>Kim olib ketdi (ism, mashina)</label><input class="input" name="receiver"></div>
    <div class="field"><label>Izoh (masalan: 10 karobka)</label><input class="input" name="note"></div>
    <p class="faint" style="margin:0;font-size:.85rem">Sklad qoldig'idan ayiriladi va sklad tarixida «Do'konga berildi» deb yoziladi. Do'konning bazasi alohida — u yerda kirim do'kon dasturida qilinadi.</p></form>`);
  const m = modal({ title: "Do'konga berish: " + p.name, body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>${icon("out")} Do'konga berish</button>` });
  $("#all", body).onclick = () => { body.qty.value = String(stk(p, "sklad")).replace(".", ","); };
  const ok = async () => {
    const q = parseNum(body.qty.value);
    if (!(q > 0)) return fail(new Error("Miqdorni kiriting"));
    try {
      await api("/api/stock/transfer", { method: "POST", body: { product_id: p.id, qty: q, from_loc: "sklad", to_loc: "shop", receiver: body.receiver.value, note: body.note.value } });
      m.close(); toast(`${p.name}: ${qty(q, p.unit)} do'konga berildi`, "ok"); done && done();
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
  withNumpad(m, "[name=qty]", ok);
}

export function transferDialog(p, done, opts = {}) {
  if (giveMode()) return giveDialog(p, done);
  let from = "sklad";   // odatda skladdan do'konga
  const fixed = opts.fixedFrom || "";   // sotuvchi: faqat Sklad → Do'kon
  const body = h(`<form class="stack">
    ${fixed ? `<div class="badge info" style="align-self:flex-start">Sklad → Do'kon</div>` : `<div class="seg full" id="dir"><button type="button" data-f="sklad">Sklad → Do'kon</button><button type="button" data-f="shop">Do'kon → Sklad</button></div>`}
    <div class="grid g2"><div class="card stat"><div class="lbl">Skladda</div><div class="val">${qty(stk(p, "sklad"), p.unit)}</div></div>
      <div class="card stat"><div class="lbl">Do'konda</div><div class="val">${qty(stk(p, "shop"), p.unit)}</div></div></div>
    <div class="field"><label>Miqdor (${unitName(p.unit)})</label><input class="input big" name="qty" inputmode="decimal" required></div>
    <div class="row"><button type="button" class="btn sm" id="all">Hammasini</button></div>
    <div class="field"><label>Kim olib ketdi (ism, mashina)</label><input class="input" name="receiver"></div>
    <div class="field"><label>Izoh (masalan: 10 karobka)</label><input class="input" name="note"></div></form>`);
  const m = modal({ title: (fixed ? "Do'konga berish: " : "Ko'chirish: ") + p.name, body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>${icon("refresh")} ${fixed ? "Do'konga berish" : "Ko'chirish"}</button>` });
  if (fixed) from = fixed;
  else if (state.user.location) from = state.user.location;   // joyga bog'langan xodim faqat o'z joyidan beradi
  const setDir = (f) => { from = f; $$("#dir button", body).forEach((b) => b.classList.toggle("on", b.dataset.f === f)); };
  $$("#dir button", body).forEach((b) => (b.onclick = () => setDir(b.dataset.f)));
  setDir(from);
  $("#all", body).onclick = () => { body.qty.value = String(stk(p, from)).replace(".", ","); };
  const ok = async () => {
    const q = parseNum(body.qty.value);
    if (!(q > 0)) return fail(new Error("Miqdorni kiriting"));
    try {
      await api("/api/stock/transfer", { method: "POST", body: { product_id: p.id, qty: q, from_loc: from, to_loc: from === "sklad" ? "shop" : "sklad", receiver: body.receiver.value, note: body.note.value } });
      m.close(); toast(`${p.name}: ${qty(q, p.unit)} ko'chirildi`, "ok"); done && done();
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
  withNumpad(m, "[name=qty]", ok);
}

// ---------- Tayyorlash: xom ashyodan yarim tayyor mahsulot (masalan, 2 kg mol go'shti -> katlet) ----------
export async function produceDialog(out, done, opts = {}) {
  const loc = opts.loc || state.loc;          // xom ashyo qayerdan
  let outLoc = opts.outLoc || loc;            // tayyor mahsulot qayerga
  const products = (await api("/api/products?active=true")).sort((a, b) => a.name.localeCompare(b.name));
  const semis = products.filter((x) => x.semi), raws = products.filter((x) => !x.semi);
  const optOf = (list) => (sel) => list.map((x) => `<option value="${x.id}" ${x.id === sel ? "selected" : ""}>${esc(x.name)} — qoldiq ${qty(stk(x, loc), x.unit)}</option>`).join("");
  let first = null;   // xom ashyo kartasidan ochilsa (masalan, Mol go'shti) — u xom ashyo bo'ladi, tayyor mahsulot emas
  if (out && !out.semi) { first = out; out = null; }
  if (!semis.length) {
    const mm = modal({ title: "Ishlab chiqarish", body: `<div class="stack"><p style="margin:0">Hali yarim tayyor mahsulot yo'q.</p>
      <p class="muted" style="margin:0">Avval <b>Ishlab chiqarish → Yarim tayyor mahsulotlar</b> bo'limida mahsulotni (masalan, Kotlet) nomi va sotuv narxi bilan yarating.</p></div>`,
      foot: `<a class="btn primary" href="#/production">Yarim tayyor mahsulotlar</a>` });
    $("a", mm.el).onclick = () => mm.close();
    return;
  }
  const optOut = optOf(semis), optIn = optOf(raws.concat(semis));
  const opt = (sel) => products.map((x) => `<option value="${x.id}" ${x.id === sel ? "selected" : ""}>${esc(x.name)} — qoldiq ${qty(stk(x, loc), x.unit)}</option>`).join("");
  const body = h(`<form class="stack">
    <div class="muted">${locName(loc)}dagi xom ashyodan tayyorlangan mahsulot. Xom ashyo qoldiqdan «… uchun olindi» deb ayiriladi,
      tayyor mahsulot qoldig'iga qo'shiladi va o'z narxida sotiladi.</div>
    <div class="grid g2">
      <div class="field"><label>Nima tayyorlandi (yarim tayyor mahsulot)</label><select class="input" name="out">${optOut(out?.id)}</select>
        <span class="faint" style="font-size:.82rem">Ro'yxatda yo'qmi? Ishlab chiqarish → Yarim tayyor mahsulotlar bo'limida oldindan qo'shing.</span></div>
      <div class="field"><label>Qancha tayyorlandi (<span id="ou">kg</span>)</label><input class="input big" name="oq" inputmode="numeric" required placeholder="dona"></div>
    </div>
    ${opts.chooseOut ? `<div class="field"><label>Tayyor mahsulot qayerga</label><div class="seg" id="oloc"><button type="button" data-v="shop">Do'konga</button><button type="button" data-v="sklad">Skladga</button></div></div>` : ""}
    <div class="field"><label>Nimadan tayyorlandi (xom ashyo)</label><div class="stack" id="ins"></div>
      <div><button type="button" class="btn sm" id="addin">${icon("plus")} Xom ashyo qo'shish</button></div></div>
    <div class="card pad" style="box-shadow:none;background:var(--surface-2)" id="calc"></div>
    <div class="field"><label>1 <span id="cu">kg</span> tannarxi (xom ashyodan hisoblandi, o'zgartirish mumkin)</label><input class="input" name="uc" inputmode="numeric"></div>
    <div class="field"><label>Izoh (ixtiyoriy)</label><input class="input" name="note" placeholder="Masalan: katlet 30 dona"></div></form>`);
  if ($("#oloc", body)) {
    const setO = (v) => { outLoc = v; $$("#oloc button", body).forEach((b) => b.classList.toggle("on", b.dataset.v === v)); };
    $$("#oloc button", body).forEach((b) => (b.onclick = () => setO(b.dataset.v)));
    setO(outLoc);
  }
  if (state.user.role === "seller") {   // sotuvchi tannarxni ko'rmaydi (API ham bermaydi)
    $("#calc", body).style.display = "none";
    body.uc.closest(".field").style.display = "none";
  }
  const m = modal({ title: opts.title || `Ishlab chiqarish — ${locName(loc)}`, body, size: "wide",
    foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>${icon("check")} Tasdiqlash</button>` });
  const byId = (id) => products.find((x) => x.id === Number(id));
  const raw = first || raws.find((x) => /mol go.?sht/i.test(x.name) && x.id !== out?.id) || raws.find((x) => x.id !== out?.id) || products.find((x) => x.id !== out?.id);
  const addRow = (pid) => {
    const r = h(`<div class="row nowrap ing-row"><select class="input sp" data-p style="min-width:0">${optIn(pid)}</select>
      <input class="input" data-q inputmode="decimal" placeholder="miqdor" style="width:110px;flex:0 0 auto"><span class="faint" data-u style="width:34px;flex:0 0 auto"></span>
      <button type="button" class="btn ghost icon" data-x title="O'chirish">${icon("x")}</button></div>`);
    $("#ins", body).append(r);
    const unitU = () => ($("[data-u]", r).textContent = unitName(byId($("[data-p]", r).value).unit));
    $("[data-p]", r).onchange = () => { unitU(); calc(); };
    $("[data-q]", r).oninput = calc;
    $("[data-x]", r).onclick = () => { r.remove(); calc(); };
    unitU();
    return r;
  };
  const rows = () => $$("#ins .row", body).map((r) => ({ p: byId($("[data-p]", r).value), q: parseNum($("[data-q]", r).value) }));
  const calc = () => {
    const o = byId(body.out.value);
    $("#ou", body).textContent = unitName(o.unit);
    const cost = rows().reduce((s, x) => s + x.q * x.p.cost_price, 0), oq = parseNum(body.oq.value);
    $("#cu", body).textContent = unitName(o.unit);
    if (!ucTyped) body.uc.value = oq > 0 ? String(Math.round(cost / oq)) : "";
    const uc = parseNum(body.uc.value);
    $("#calc", body).innerHTML = `Xom ashyo qiymati: <b>${som(Math.round(cost))}</b>` +
      (oq > 0 ? ` · 1 ${unitName(o.unit)} ${esc(o.name)} tannarxi: <b>${som(Math.round(uc || 0))}</b> · sotish narxi: <b>${som(o.price)}</b>` +
        (o.price && uc ? ` · foyda: <b>${som(Math.round((o.price - uc) * oq))}</b>` : "") : "");
  };
  let ucTyped = false;   // tannarx qo'lda yozilsa, avtomatik hisob uni bosib ketmaydi
  body.uc.oninput = () => { ucTyped = body.uc.value.trim() !== ""; calc(); };
  body.out.onchange = calc;
  body.oq.oninput = calc;
  $("#addin", body).onclick = () => { $("[data-q]", addRow((raws[0] || products[0]).id)).focus(); };
  addRow(raw?.id);
  calc();
  const ok = async () => {
    const o = byId(body.out.value), ins = rows().filter((x) => x.q > 0);
    try {
      const r = await api("/api/productions", { method: "POST", body: { output_id: o.id, output_qty: parseNum(body.oq.value), location: loc, out_location: outLoc,
        inputs: ins.map((x) => ({ product_id: x.p.id, qty: x.q })), note: body.note.value,
        unit_cost: state.user.role !== "seller" && body.uc.value.trim() ? Math.round(parseNum(body.uc.value)) : null } });
      m.close();
      toast(`№ ${r.no}: ${o.name} +${qty(parseNum(body.oq.value), o.unit)} tayyorlandi (${ins.map((x) => `${x.p.name} ${qty(x.q, x.p.unit)}`).join(", ")} olindi)`, "ok");
      done && done(r);
    } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
  setTimeout(() => body.oq.focus(), 50);
}
