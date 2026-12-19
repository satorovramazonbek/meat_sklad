import { isTouch, oskSetting, setOsk, setTouch, touchSetting } from "../touch.js";
import { $, $$, api, applyFontSize, confirmBox, dt, esc, fail, formData, h, icon, isAdmin, isTelegram, modal, setShowSklad, setTheme, shopOnly, state, THEMES, toast, LOCS, ROLES } from "../core.js";
import { desktop, getPrinterConf, listPrinters, savePrinterConf, testPrint } from "../print.js";

const TABS = [
  { id: "look", name: "Ko'rinish", icon: "palette" },
  { id: "printers", name: "Printerlar", icon: "printer", write: true },
  { id: "shop", name: "Do'kon va chek", icon: "receipt", admin: true, write: true },
  { id: "label", name: "Yorliq va tarozi", icon: "barcode", admin: true, write: true },
  { id: "users", name: "Foydalanuvchilar", icon: "users", admin: true, write: true },
  { id: "backup", name: "Zaxira", icon: "history", admin: true, local: true },
  { id: "telegram", name: "Telegram bot", icon: "phone", admin: true, write: true },
  { id: "password", name: "Parol", icon: "gear", write: true },
  { id: "license", name: "Exe huquqi", icon: "ban", owner: true },
];
let tab = "look", root;

export default {
  async render(el) {
    root = el;
    const tabs = TABS.filter((t) => (!t.admin || isAdmin()) && !(t.write && state.readOnly) && !(t.local && state.mode !== "local")
      && (!t.owner || state.user?.license_owner));
    el.innerHTML = `<div class="tabs">${tabs.map((t) => `<button data-t="${t.id}">${icon(t.icon)} ${t.name}</button>`).join("")}</div><div id="tb"></div>`;
    $$(".tabs button", el).forEach((b) => (b.onclick = () => { tab = b.dataset.t; draw(); }));
    draw();
  },
};

function draw() {
  $$(".tabs button", root).forEach((b) => b.classList.toggle("on", b.dataset.t === tab));
  const box = $("#tb", root);
  box.innerHTML = "";
  ({ look, printers, shop, label, users, backup, telegram, password, license }[tab] || look)(box);
}

function look(box) {
  const cur = document.documentElement.dataset.theme;
  const fs = Number(localStorage.getItem("fs") || 15);
  box.append(h(`<div class="stack">
    <div class="card pad stack"><h2>Mavzu</h2><p class="muted" style="margin:0">Ko'zingizga qulay rangni tanlang. Tanlov hisobingizga saqlanadi.</p>
      <div class="theme-grid">${THEMES.map((t) => `<button class="theme-card ${t.id === cur ? "on" : ""}" data-th="${t.id}">
        <div class="sw">${t.sw.map((c) => `<i style="background:${c}"></i>`).join("")}</div><b>${t.name}</b><div class="faint" style="font-size:.82rem">${t.desc}</div></button>`).join("")}</div></div>
    <div class="card pad stack"><h2>Shrift o'lchami</h2>
      <div class="row"><button class="btn" data-fs="-1">A−</button><b id="fsv">${fs}px</b><button class="btn" data-fs="1">A+</button><button class="btn ghost" data-fs="0">Standart</button>
      <span class="muted">Katta ekran yoki uzoqdan qarash uchun kattalashtiring.</span></div></div>
    <div class="card pad stack"><h2>Sensorli ekran</h2>
      <p class="muted" style="margin:0">Sensorli rejimda tugmalar kattalashadi, raqam kiritiladigan oynalarda ekran numpadi chiqadi,
        matn maydonlariga bosilganda ekran klaviaturasi ochiladi. Oddiy klaviatura va skaner baribir ishlayveradi.</p>
      <div class="seg" id="tm">${[["auto", "Avtomatik"], ["on", "Yoqilgan"], ["off", "O'chirilgan"]].map(([v, n]) =>
        `<button data-v="${v}" class="${touchSetting() === v ? "on" : ""}">${n}</button>`).join("")}</div>
      <div class="muted" id="tmst"></div>
      <label class="check"><input type="checkbox" id="osk" ${oskSetting() ? "checked" : ""}> Ekran klaviaturasi (matn maydonlari uchun)</label></div>
    ${state.mode === "local" ? `<div class="card pad stack"><h2>Sklad</h2>
      <p class="muted" style="margin:0">Sotuvchi bu kompyuterda faqat do'kon bilan ishlaydi. Egasi va omborchi skladni doim ko'radi (tovar skladga ham keladi).</p>
      <label class="check"><input type="checkbox" id="shsk" ${localStorage.getItem("showSklad") === "1" ? "checked" : ""}> Sotuvchi va mudirga ham skladni ko'rsatish</label></div>` : ""}</div>`));
  const tmst = () => ($("#tmst", box).textContent = "Hozir: " + (isTouch() ? "sensorli rejim yoqilgan" : "oddiy rejim"));
  tmst();
  $$("#tm button", box).forEach((b) => (b.onclick = () => {
    setTouch(b.dataset.v);
    $$("#tm button", box).forEach((x) => x.classList.toggle("on", x === b));
    tmst();
  }));
  $("#osk", box).onchange = (e) => setOsk(e.target.checked);
  if ($("#shsk", box)) $("#shsk", box).onchange = (e) => { setShowSklad(e.target.checked); location.reload(); };
  $$("[data-th]", box).forEach((b) => (b.onclick = () => { setTheme(b.dataset.th); draw(); }));
  $$("[data-fs]", box).forEach((b) => (b.onclick = () => {
    const d = Number(b.dataset.fs);
    const v = applyFontSize(d ? Number(localStorage.getItem("fs") || 15) + d : 15);
    $("#fsv", box).textContent = v + "px";
  }));
}

async function printers(box) {
  const conf = await getPrinterConf();
  if (!desktop()) {
    box.append(h(`<div class="card pad stack"><h2>Printerlar</h2><p class="muted" style="margin:0">
      Printerlarga to'g'ridan-to'g'ri (bir vaqtda ikkala printerga) chop etish <b>desktop ilovada (GoshtSklad.exe)</b> ishlaydi.
      ${isTelegram ? "Telegram'da" : "Brauzerda"} chek va yorliq tizimning chop etish oynasi orqali chiqadi.</p></div>`));
    return;
  }
  const list = await listPrinters();
  const opts = (v) => `<option value="">— tanlanmagan —</option>` + list.map((p) => `<option ${p === v ? "selected" : ""}>${esc(p)}</option>`).join("");
  const el = h(`<div class="grid g2">
    <div class="card pad stack"><h2>${icon("printer")} 1. Chek printeri</h2><p class="muted" style="margin:0">Sotuv cheki (ESC/POS, 58 yoki 80 mm termo-printer).</p>
      <select class="input" id="rp">${opts(conf.receipt_printer)}</select>
      <label class="check"><input type="checkbox" id="ar" ${conf.print_receipt ? "checked" : ""}> Sotuvda chekni avtomatik belgilash</label>
      <button class="btn" id="tr">Sinov cheki</button></div>
    <div class="card pad stack"><h2>${icon("barcode")} 2. Yorliq (shtrix-kod) printeri</h2><p class="muted" style="margin:0">Og'irlik shtrix-kodli yorliq (TSPL: XPrinter, Gprinter, TSC...).</p>
      <select class="input" id="lp">${opts(conf.label_printer)}</select>
      <label class="check"><input type="checkbox" id="al" ${conf.print_labels ? "checked" : ""}> Sotuvda yorliqni avtomatik belgilash</label>
      <button class="btn" id="tl">Sinov yorlig'i</button></div>
    <div class="card pad" style="grid-column:1/-1"><div class="row"><span class="muted">Printerlar ro'yxati shu kompyuterdagi Windows printerlaridan olinadi. Ikkala printer bir vaqtda ishlaydi.</span><span class="sp"></span>
      <button class="btn" id="rf">${icon("refresh")} Yangilash</button><button class="btn primary" id="sv">Saqlash</button></div></div></div>`);
  box.append(el);
  const collect = () => ({ ...conf, receipt_printer: $("#rp", el).value, label_printer: $("#lp", el).value, print_receipt: $("#ar", el).checked, print_labels: $("#al", el).checked });
  $("#sv", el).onclick = async () => { await savePrinterConf(collect()); toast("Saqlandi", "ok"); };
  $("#rf", el).onclick = draw;
  $("#tr", el).onclick = async () => { await savePrinterConf(collect()); testPrint("receipt").then(() => toast("Yuborildi", "ok")).catch(fail); };
  $("#tl", el).onclick = async () => { await savePrinterConf(collect()); testPrint("label").then(() => toast("Yuborildi", "ok")).catch(fail); };
}

function settingsForm(box, title, fields) {
  const s = state.settings;
  const f = h(`<form class="card pad stack" style="max-width:720px"><h2>${title}</h2><div class="grid g2">${fields.map((x) => `<div class="field" style="${x.wide ? "grid-column:1/-1" : ""}">
    ${x.type === "check" ? `<label class="check"><input type="checkbox" name="${x.k}" ${s[x.k] ? "checked" : ""}> ${x.l}</label>`
      : x.type === "select" ? `<label>${x.l}</label><select class="input" name="${x.k}">${x.opts.map(([v, n]) => `<option value="${v}" ${String(s[x.k]) === String(v) ? "selected" : ""}>${n}</option>`).join("")}</select>`
      : `<label>${x.l}</label><input class="input" name="${x.k}" ${x.type === "number" ? 'type="number" step="any"' : ""} value="${esc(s[x.k] ?? "")}">`}
    ${x.hint ? `<span class="faint" style="font-size:.82rem">${x.hint}</span>` : ""}</div>`).join("")}</div>
    <div><button class="btn primary">Saqlash</button></div></form>`);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const d = formData(f);
    fields.forEach((x) => { if (x.type === "select" && x.num) d[x.k] = Number(d[x.k]); });
    try { state.settings = await api("/api/settings", { method: "PUT", body: d }); toast("Saqlandi", "ok"); } catch (err) { fail(err); }
  };
  box.append(f);
}

function shop(box) {
  settingsForm(box, "Do'kon va chek", [
    { k: "shop_name", l: "Do'kon nomi", wide: true }, { k: "shop_address", l: "Manzil" }, { k: "shop_phone", l: "Telefon" },
    { k: "receipt_footer", l: "Chek oxiridagi yozuv", wide: true },
    { k: "receipt_paper_mm", l: "Chek qog'ozi kengligi", type: "select", num: true, opts: [[58, "58 mm"], [80, "80 mm"]] },
    { k: "allow_negative_stock", l: "Ombordagidan ko'p sotishga ruxsat (tarozi farqi uchun)", type: "check" },
  ]);
}

function label(box) {
  settingsForm(box, "Yorliq va tarozi shtrix-kodi", [
    { k: "label_width_mm", l: "Yorliq kengligi (mm)", type: "number" }, { k: "label_height_mm", l: "Yorliq balandligi (mm)", type: "number" },
    { k: "label_gap_mm", l: "Yorliqlar orasidagi tirqish (mm)", type: "number" },
    { k: "label_density", l: "Quyuqlik (0–15)", type: "number", hint: "Xira chiqsa oshiring, yoyilsa kamaytiring" },
    { k: "weight_prefix", l: "Dastur yorlig'i prefiksi (20–29)", hint: "Shu dastur chiqargan yorliqlar: EAN-13 = PP + PLU(5) + gramm(5) + nazorat. Tarozidan farqli bo'lsin (tarozi odatda 20)." },
    { k: "scale_auto_product", l: "Tarozi yorlig'idan mahsulotni ham avtomatik aniqlash (PLU bo'yicha)", type: "check",
      hint: "O'chiq: tarozi yorlig'idan faqat kilo olinadi, mahsulotni sotuvchi tanlaydi. Yoqish uchun tarozidagi PLU dasturdagi bilan bir xil bo'lishi kerak." },
  ]);
}

async function users(box) {
  const list = await api("/api/users");
  const el = h(`<div class="card"><div class="card-h"><h2>Foydalanuvchilar</h2><button class="btn primary" id="add">${icon("plus")} Qo'shish</button></div>
    <table class="t"><thead><tr><th>Ism</th><th>Login</th><th>Rol</th><th class="hide-m">Telegram ID</th><th>Holat</th></tr></thead><tbody>
    ${list.map((u) => `<tr class="click" data-id="${u.id}"><td><b>${esc(u.full_name || "—")}</b></td><td>${esc(u.username)}</td>
      <td><span class="badge ${u.role === "admin" ? "pri" : ""}">${ROLES[u.role] || u.role}</span>${u.location ? ` <span class="badge loc-${u.location}">${LOCS[u.location]}</span>` : ""}</td>
      <td class="hide-m">${u.telegram_id || '<span class="faint">—</span>'}</td><td>${u.is_active ? '<span class="badge ok">faol</span>' : '<span class="badge">o\'chirilgan</span>'}</td></tr>`).join("")}
    </tbody></table></div>`);
  box.append(el);
  $("#add", el).onclick = () => editUser(null);
  $$("tr[data-id]", el).forEach((tr) => (tr.onclick = () => editUser(list.find((u) => u.id === Number(tr.dataset.id)))));
}

function editUser(u) {
  const body = h(`<form class="stack"><div class="grid g2">
    <div class="field"><label>Ism familiya</label><input class="input" name="full_name" value="${esc(u?.full_name || "")}"></div>
    <div class="field"><label>Login</label><input class="input" name="username" required value="${esc(u?.username || "")}"></div>
    <div class="field"><label>${u ? "Yangi parol (bo'sh — o'zgarmaydi)" : "Parol"}</label><input class="input" name="password" type="password"></div>
    <div class="field"><label>Rol</label><select class="input" name="role">${Object.entries(ROLES).map(([k, n]) => `<option value="${k}" ${(u?.role || "seller") === k ? "selected" : ""}>${n}</option>`).join("")}</select></div>
    <div class="field"><label>Qaysi joyda ishlaydi</label><select class="input" name="location"><option value="">Hammasi</option>${Object.entries(LOCS).filter(([k]) => !state.onlyLoc || k === state.onlyLoc).map(([k, n]) => `<option value="${k}" ${u?.location === k ? "selected" : ""}>Faqat ${n}</option>`).join("")}</select>
      <span class="faint" style="font-size:.82rem">Administrator — doim hammasi</span></div>
    <div class="field" style="grid-column:1/-1"><label>Telegram ID (WebApp orqali kirish uchun)</label><input class="input" name="telegram_id" inputmode="numeric" value="${u?.telegram_id || ""}">
      <span class="faint" style="font-size:.82rem">Foydalanuvchi botga /start yozsa, bot uning ID raqamini ko'rsatadi.</span></div></div>
    <label class="check"><input type="checkbox" name="is_active" ${!u || u.is_active ? "checked" : ""}> Faol</label></form>`);
  const m = modal({ title: u ? "Foydalanuvchi" : "Yangi foydalanuvchi", body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>Saqlash</button>` });
  const ok = async () => {
    const d = formData(body);
    d.telegram_id = d.telegram_id ? Number(String(d.telegram_id).replace(/\D/g, "")) : null;
    try { await api(u ? `/api/users/${u.id}` : "/api/users", { method: u ? "PUT" : "POST", body: d }); m.close(); toast("Saqlandi", "ok"); draw(); } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.onsubmit = (e) => { e.preventDefault(); ok(); };
}

async function telegram(box) {
  const s = state.settings;
  const slot = (k, title, sub) => `<div class="field"><label>${title} ${s[k + "_set"] ? '<span class="badge ok">o\'rnatilgan</span>' : '<span class="badge">yo\'q</span>'}</label>
    <div class="row" style="flex-wrap:nowrap"><input class="input" name="${k}" type="password" autocomplete="new-password" placeholder="${s[k + "_set"] ? "o'zgartirmaslik uchun bo'sh qoldiring" : "kamida 6 belgi"}">
    ${s[k + "_set"] ? `<button type="button" class="btn ghost" data-clear="${k}" title="Parolni o'chirish">${icon("trash")}</button>` : ""}</div>
    <span class="faint" style="font-size:.82rem">${sub}</span></div>`;
  const el = h(`<div class="grid g2">
    <form class="card pad stack"><h2>${icon("phone")} Bot parollari</h2>
      <p class="muted" style="margin:0">Xodim botga <code>/start</code> yozadi va o'z rolining parolini kiritadi — bot uni taniydi
        va kim nima qilgani yoziladi. Parolli xabar chatdan o'chiriladi.</p>
      ${slot("bot_pw_admin", "Egasi", state.onlyLoc ? "Hammasini ko'radi: sotuvlar, harakatlar, foyda, qarzlar" : "Hammasini ko'radi: ikkala joy, sotuvlar, harakatlar, foyda")}
      ${slot("bot_pw_sklad", "Sklad xodimi", state.onlyLoc ? "Sotish, kirim, do'konga berish, qoldiq" : "Faqat sklad: sotish, kirim, do'konga ko'chirish")}
      ${state.onlyLoc ? "" : slot("bot_pw_shop", "Do'kon sotuvchisi", "Faqat do'kon: sotish, qoldiq")}
      <div><button class="btn primary">Saqlash</button></div>
      <p class="faint" style="margin:0;font-size:.85rem">Botga kirgan xodimlar «Foydalanuvchilar»da ko'rinadi (login tg…). Kimnidir chiqarib yuborish uchun — o'sha yerda «Faol» belgisini oling.</p></form>
    <form class="card pad stack" id="debt"><h2>${icon("wallet")} Qarzga sotish</h2>
      <p class="muted" style="margin:0">Firma (restoran, kafe, hamkor) — doim qarzga olishi mumkin.</p>
      <label class="check"><input type="checkbox" name="person_debt" ${s.person_debt ? "checked" : ""}> Oddiy xaridorga ham qarzga berish mumkin</label>
      <div><button class="btn primary">Saqlash</button></div></form>
    <form class="card pad stack" id="feed"><h2>${icon("receipt")} Sotuv xabarlari</h2>
      <p class="muted" style="margin:0">Har bir sotuv (tovar, miqdor, narx, naqd/karta/qarz, sotuvchi, qolgan qoldiq) va har bir xarajat
        egasining Telegramiga keladi. Do'kon kompyuteridagi sotuv internet bo'lsa ~1 daqiqada, internet yo'q bo'lsa — ulanganda keladi.</p>
      <label class="check"><input type="checkbox" name="bot_notify_sales" ${s.bot_notify_sales !== false ? "checked" : ""}> Har bir sotuv va xarajatni yuborish</label>
      <div class="field"><label>Qo'shimcha qabul qiluvchilar (Telegram ID, vergul bilan)</label><input class="input" name="bot_notify_extra" inputmode="numeric" value="${esc(s.bot_notify_extra || "")}" placeholder="masalan: 123456789">
        <span class="faint" style="font-size:.82rem">Egasi (botga egasi parolida kirganlar) avtomatik oladi. Bu yerga sherik yoki hisobchini qo'shish mumkin — u botga /start yozib qo'ygan bo'lishi kerak.</span></div>
      <div><button class="btn primary">Saqlash</button></div></form></div>`);
  box.append(el);
  const put = async (body) => { state.settings = await api("/api/settings", { method: "PUT", body }); toast("Saqlandi", "ok"); draw(); };
  const f = $("form", el);
  f.onsubmit = async (e) => {
    e.preventDefault();
    const d = formData(f);
    try { await put({ bot_pw_admin: d.bot_pw_admin, bot_pw_sklad: d.bot_pw_sklad, bot_pw_shop: d.bot_pw_shop }); } catch (err) { fail(err); }
  };
  $$("[data-clear]", el).forEach((b) => (b.onclick = async () => {
    if (await confirmBox("Bu parol o'chirilsinmi? Shu rol bilan yangi kirish bo'lmaydi.", { danger: true, ok: "O'chirish" })) put({ [b.dataset.clear]: null }).catch(fail);
  }));
  $("#feed", el).onsubmit = async (e) => {
    e.preventDefault();
    try { await put({ bot_notify_sales: $("#feed [name=bot_notify_sales]", el).checked, bot_notify_extra: $("#feed [name=bot_notify_extra]", el).value.replace(/[^\d,\- ]/g, "").trim() }); } catch (err) { fail(err); }
  };
  $("#debt", el).onsubmit = async (e) => { e.preventDefault(); try { await put({ person_debt: $("#debt [name=person_debt]", el).checked }); } catch (err) { fail(err); } };
}

async function backup(box) {
  const mb = (n) => (n / 1048576).toFixed(n < 1048576 ? 2 : 1) + " MB";
  const d = await api("/api/backup");
  const desk = window.pywebview && window.pywebview.api;
  const el = h(`<div class="grid g-side">
    <div class="card"><div class="card-h"><h2>${icon("history")} Zaxira nusxalar</h2><span class="sp"></span>
        <button class="btn primary" id="mk">${icon("plus")} Hozir zaxira olish</button></div>
      <div class="table-wrap" style="max-height:60vh"><table class="t"><thead><tr><th>Sana</th><th>Turi</th><th class="num">Hajmi</th><th></th></tr></thead>
      <tbody>${d.items.map((b) => `<tr><td>${dt(b.created)}</td><td>${esc(b.kind)}</td><td class="num">${mb(b.size)}</td>
        <td class="num" style="white-space:nowrap"><button class="btn sm" data-dl="${esc(b.name)}" title="Fleshka yoki boshqa joyga saqlash">${icon("in")} Saqlash</button>
          <button class="btn sm ghost" data-rs="${esc(b.name)}">${icon("refresh")} Tiklash</button></td></tr>`).join("")
        || `<tr><td colspan="4"><div class="empty">Hali zaxira yo'q</div></td></tr>`}</tbody></table></div></div>
    <div class="stack">
      <div class="card pad stack"><h2>Ma'lumotlar xavfsizligi</h2>
        <ul style="margin:0;padding-left:18px;line-height:1.7">
          <li>Baza dastur papkasidan <b>alohida</b> saqlanadi — yangi versiya o'rnatilganda yoki dastur o'chirilganda yo'qolmaydi.</li>
          <li>Har kuni avtomatik zaxira (oxirgi 30 kun).</li>
          <li>Yangi versiya ochilganda — avval zaxira, keyin baza o'zi yangilanadi.</li>
          <li>Chiroq o'chib baza buzilsa — ochilishda oxirgi zaxiradan o'zi tiklanadi.</li>
          <li>Haftada bir marta zaxirani <b>fleshkaga</b> saqlab qo'ying (kompyuter buzilsa ham ma'lumot qoladi).</li></ul>
        <dl class="kv"><dt>Dastur versiyasi</dt><dd>${esc(d.version)}</dd><dt>Baza hajmi</dt><dd>${mb(d.db_size)}</dd></dl>
        ${desk && desk.open_folder ? `<button class="btn" id="of">Zaxira papkasini ochish</button>` : `<div class="faint" style="font-size:.82rem">${esc(d.folder)}</div>`}</div>
      <div class="card pad stack"><h2>Fayldan tiklash</h2>
        <p class="muted" style="margin:0">Fleshkadagi zaxiradan yoki eski kompyuterdan ko'chirish uchun: <code>.db</code> faylni tanlang.
          Joriy holat oldin avtomatik zaxiralanadi.</p>
        <input type="file" id="up" accept=".db" class="input"></div></div></div>`);
  box.append(el);
  const redraw = () => { box.innerHTML = ""; backup(box).catch(fail); };
  $("#mk", el).onclick = async () => {
    try { const r = await api("/api/backup", { method: "POST" }); toast("Zaxira olindi: " + r.name, "ok"); redraw(); } catch (e) { fail(e); }
  };
  if ($("#of", el)) $("#of", el).onclick = () => desk.open_folder();
  $$("[data-dl]", el).forEach((b) => (b.onclick = async () => {
    try {
      const name = b.dataset.dl;
      const blob = await (await api(`/api/backup/${encodeURIComponent(name)}/download`, { raw: true })).blob();
      const file = "GoshtSklad_" + name;
      if (desk && desk.save_file) {
        const b64 = await new Promise((ok) => { const fr = new FileReader(); fr.onload = () => ok(fr.result.split(",")[1]); fr.readAsDataURL(blob); });
        const r = await desk.save_file(file, b64);
        if (r && r.path) toast("Saqlandi: " + r.path, "ok");
      } else { const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = file; a.click(); }
    } catch (e) { fail(e); }
  }));
  const done = (r) => {
    toast(`Tiklandi: ${r.sales} ta sotuv${r.last_sale ? ", oxirgisi " + dt(r.last_sale) : ""}`, "ok");
    setTimeout(() => location.reload(), 1200);
  };
  $$("[data-rs]", el).forEach((b) => (b.onclick = async () => {
    const it = d.items.find((x) => x.name === b.dataset.rs);
    if (!(await confirmBox(`Baza ${dt(it.created)} holatiga qaytarilsinmi? Undan keyingi sotuvlar bekor bo'ladi (joriy holat oldin zaxiralanadi).`,
      { ok: "Tiklash", danger: true }))) return;
    try { done(await api(`/api/backup/${encodeURIComponent(b.dataset.rs)}/restore`, { method: "POST" })); } catch (e) { fail(e); }
  }));
  $("#up", el).onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (!(await confirmBox(`«${f.name}» faylidagi ma'lumotlar joriy bazaning o'rniga yozilsinmi? Joriy holat oldin zaxiralanadi.`,
      { ok: "Tiklash", danger: true }))) { e.target.value = ""; return; }
    try {
      const res = await fetch("/api/backup/upload", { method: "POST", body: f,
        headers: { Authorization: "Bearer " + state.token, "Content-Type": "application/octet-stream" } });
      const r = await res.json();
      if (!res.ok) throw new Error(r.detail || "Xato");
      done(r);
    } catch (err) { fail(err); e.target.value = ""; }
  };
}

// ---------- Xizmat oynasi: server bilan sinxron ----------
// «Sozlamalar»da ko'rinmaydi. Ochish: Ctrl+Shift+F9 yoki chap pastdagi «versiya» yozuvini 7 marta bosish.
// Kalit saqlangan bo'lsa, avval o'sha kalit (SYNC_KEY) so'raladi — do'kon admini ham ko'ra olmaydi.
export async function openService() {
  if (state.mode !== "local") return toast("Bu oyna faqat do'kon kompyuterida", "warn");
  if (!isAdmin()) return toast("Faqat administrator", "warn");
  let c = await api("/api/sync/config"), current = "";
  const m = modal({ title: "Xizmat: server bilan ulanish", body: h("<div></div>"), size: "wide" });
  const drawLock = () => {
    m.body.innerHTML = `<form class="stack" style="max-width:420px"><p class="muted" style="margin:0">Bu sozlama himoyalangan. Davom etish uchun server kalitini (SYNC_KEY) kiriting.</p>
      <div class="field"><label>Server kaliti</label><input class="input" name="k" type="password" autocomplete="off" autofocus></div>
      <div class="row"><button class="btn primary">Ochish</button></div></form>`;
    const f = $("form", m.body); setTimeout(() => f.k.focus(), 30);
    f.onsubmit = async (e) => {
      e.preventDefault();
      try { c = await api("/api/sync/config/unlock", { method: "POST", body: { current_key: f.k.value } }); current = f.k.value; drawForm(); }
      catch (err) { fail(err); f.k.select(); }
    };
  };
  const opt = (v) => (v === 0 ? "Faqat qo'lda" : v < 60 ? `Har ${v} daqiqada` : v === 60 ? "Har soatda" : `Har ${v / 60} soatda`);
  const drawForm = () => {
    m.body.innerHTML = `<div class="grid g2">
    <form class="stack"><p class="muted" style="margin:0">Baza ham shu kompyuterda, ham serverda turadi. Belgilangan vaqtda ikkalasi
        bir-biriga o'zgarishlarni yuboradi. Internet bo'lmasa kassa ishlayveradi.</p>
      <div class="field"><label>Server manzili</label><input class="input" name="url" placeholder="${esc(c.default_url || "https://sklad.domen.uz")}" value="${esc(c.url || c.default_url || "")}"></div>
      <div class="field"><label>Kalit (SYNC_KEY) ${c.has_key ? '<span class="badge ok">saqlangan</span>' : ""}</label>
        <input class="input" name="key" type="password" autocomplete="off" placeholder="${c.has_key ? "o'zgartirmaslik uchun bo'sh qoldiring" : "serverdagi SYNC_KEY"}"></div>
      <div class="field"><label>Qancha vaqtda sinxronlansin</label><select class="input" name="interval_minutes">
        ${c.intervals.map((v) => `<option value="${v}" ${v === c.interval_minutes ? "selected" : ""}>${opt(v)}</option>`).join("")}</select></div>
      <div class="row"><button class="btn primary">Saqlash</button><button type="button" class="btn" id="now">${icon("refresh")} Hozir sinxronlash</button></div>
    </form>
    <div class="stack"><h3 style="margin:0">Holat</h3><dl class="kv" id="st"></dl></div></div>`;
    const drawSt = (c) => {
      const s = c.last_stats || {};
      $("#st", m.body).innerHTML = `<dt>Oxirgi muvaffaqiyatli</dt><dd>${c.last_ok ? dt(c.last_ok) : "—"}</dd>
        <dt>Oxirgi urinish</dt><dd>${c.last_attempt ? dt(c.last_attempt) : "—"}</dd>
        <dt>Keyingisi</dt><dd>${c.next ? dt(c.next) : c.interval_minutes ? "—" : "qo'lda"}</dd>
        <dt>Yuborildi / olindi</dt><dd>${s.sent ?? "—"} / ${s.received ?? "—"} yozuv</dd>
        ${(s.conflicts || []).length ? `<dt>To'qnashuvlar</dt><dd style="text-align:left">${s.conflicts.map(esc).join("<br>")}</dd>` : ""}
        ${c.url_note ? `<dt>Manzil</dt><dd style="text-align:left">${esc(c.url_note)}</dd>` : ""}
        ${c.last_error ? `<dt style="color:var(--bad)">Xato</dt><dd style="color:var(--bad);text-align:left">${esc(c.last_error)}</dd>` : ""}`;
    };
    drawSt(c);
    const f = $("form", m.body);
    f.onsubmit = async (e) => {
      e.preventDefault();
      const d = formData(f);
      try {
        c = await api("/api/sync/config", { method: "PUT", body: { url: d.url, key: d.key, interval_minutes: Number(d.interval_minutes), current_key: current } });
        if (d.key) current = d.key;
        drawSt(c); f.key.value = ""; toast("Saqlandi", "ok");
      } catch (err) { fail(err); }
    };
    $("#now", m.body).onclick = async (e) => {
      e.target.disabled = true; e.target.textContent = "Sinxronlanmoqda…";
      try { const r = await api("/api/sync/now", { method: "POST" }); drawSt(r); r.last_error ? fail(new Error(r.last_error)) : toast("Sinxronlandi", "ok"); }
      catch (err) { fail(err); }
      e.target.disabled = false; e.target.innerHTML = `${icon("refresh")} Hozir sinxronlash`;
    };
  };
  c.locked ? drawLock() : drawForm();
}

function password(box) {
  const f = h(`<form class="card pad stack" style="max-width:420px"><h2>Parolni o'zgartirish</h2>
    <div class="field"><label>Eski parol</label><input class="input" type="password" name="old_password" required></div>
    <div class="field"><label>Yangi parol</label><input class="input" type="password" name="new_password" required minlength="4"></div>
    <div><button class="btn primary">Saqlash</button></div></form>`);
  f.onsubmit = async (e) => {
    e.preventDefault();
    try { await api("/api/auth/password", { method: "PUT", body: formData(f) }); toast("Parol o'zgardi", "ok"); f.reset(); } catch (err) { fail(err); }
  };
  box.append(f);
}

// Exe'dan foydalanish huquqi — faqat egasi (Telegram ID) ko'radi
async function license(box) {
  box.innerHTML = `<div class="card pad">Yuklanmoqda…</div>`;
  let L;
  try { L = await api("/api/license"); } catch (e) { box.innerHTML = `<div class="card pad">${esc(e.message)}</div>`; return; }
  const ago = (iso) => { if (!iso) return "—"; const m = Math.round((Date.now() - new Date(iso)) / 60000); return m < 1 ? "hozir" : m < 60 ? `${m} daqiqa oldin` : m < 1440 ? `${Math.round(m / 60)} soat oldin` : `${Math.round(m / 1440)} kun oldin`; };
  box.innerHTML = "";
  box.append(h(`<div class="stack">
    <div class="card pad stack">
      <h2 style="margin:0">Do'kon dasturidan (exe) foydalanish</h2>
      <p class="muted" style="margin:0">O'chirilsa — exe internetga ulanishi bilan (≈${L.check_every} soniyada) bloklanadi: sotuv, tovar, hech narsa qilib bo'lmaydi.
        Ma'lumotlar o'chmaydi. Yoqilsa — o'zi ochiladi. Internet yo'q paytda exe oxirgi bilgan holatida ishlaydi.</p>
      <div class="row" style="gap:12px;align-items:center">
        <div class="seg" id="lic"><button data-v="1" class="${L.enabled ? "on" : ""}">✅ Yoqilgan</button><button data-v="0" class="${L.enabled ? "" : "on"}">⛔ O'chirilgan</button></div>
        <span style="font-weight:700;color:${L.enabled ? "var(--ok)" : "var(--bad)"}">${L.enabled ? "Exe ishlayapti" : "Exe bloklangan"}</span></div>
      <div class="field"><label>Bloklanganda exe'da chiqadigan matn</label>
        <input class="input" id="lmsg" maxlength="300" placeholder="${esc(L.default_message)}" value="${esc(L.message || "")}"></div>
      <div class="faint">${L.changed_at ? `Oxirgi o'zgarish: ${dt(L.changed_at)} · ${esc(L.by)}` : "Hali o'zgartirilmagan"}</div>
    </div>
    <div class="card pad stack"><h3 style="margin:0">Do'kon kompyuterlari</h3>
      ${L.devices.length ? `<table class="t"><thead><tr><th>Qurilma</th><th>Oxirgi aloqa</th><th>Versiya</th><th>IP</th></tr></thead><tbody>
        ${L.devices.map((d) => `<tr><td>${esc(d.device_id)}</td><td>${ago(d.last_seen)}</td><td>${esc(d.version || "")}</td><td class="faint">${esc(d.ip || "")}</td></tr>`).join("")}</tbody></table>`
        : `<div class="muted">Hali birorta exe serverga ulanmagan.</div>`}</div></div>`));
  const save = async (enabled, textOnly = false) => {
    if (!textOnly && !enabled && L.enabled && !(await confirmBox("Do'kon dasturi (exe) bloklansinmi? Internetga ulanishi bilan ishlamay qoladi.", { danger: true, ok: "Bloklash" }))) return;
    try {
      await api("/api/license", { method: "PUT", body: { enabled, message: $("#lmsg", box).value.trim() } });
      if (textOnly) { L.message = $("#lmsg", box).value.trim(); toast("Matn saqlandi", "ok"); return; }
      toast(enabled ? "Exe yoqilgan" : "Exe bloklangan", enabled ? "ok" : "warn");
      license(box);
    } catch (e) { fail(e); }
  };
  $$("#lic button", box).forEach((b) => (b.onclick = () => save(b.dataset.v === "1")));
  $("#lmsg", box).onchange = () => save(L.enabled, true);
}
