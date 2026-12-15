import { numpad, withNumpad } from "../touch.js";
// Yorliq / shtrix-kod: go'shtni tortib, og'irlik kodli EAN-13 yorliq chiqarish.
// Kassada shu yorliq skanerlansa tovar og'irligi bilan savatchaga tushadi.
import { $, $$, api, esc, fail, h, icon, modal, money, parseNum, qty, som, state, toast, unitName } from "../core.js";
import { ean13Svg, printLabels } from "../print.js";

let root, products = [], sel = null, recent = [];

function prefixCode(p, q) {
  const pre = String(state.settings.weight_prefix || "22");
  const v = p.unit === "kg" ? Math.round(q * 1000) : Math.round(q);
  if (!(v > 0 && v <= 99999)) return "";
  const body = pre + String(p.plu).padStart(5, "0") + String(v).padStart(5, "0");
  const s = [...body].reduce((a, d, i) => a + Number(d) * (i % 2 ? 3 : 1), 0);
  return body + ((10 - (s % 10)) % 10);
}

function preview(p, q) {
  const code = p && q > 0 ? prefixCode(p, q) : "";
  if (!p) return `<div class="empty">${icon("tag")}Tovarni tanlang</div>`;
  return `<div style="background:#fff;color:#000;border-radius:10px;padding:12px 14px;max-width:330px;margin:0 auto;box-shadow:var(--shadow);font-family:Arial">
    <div style="text-align:center;font-size:11px">${esc(state.settings.shop_name)}</div>
    <div style="text-align:center;font-weight:700;font-size:17px">${esc(p.name)}</div>
    <div style="display:flex;justify-content:space-between;font-size:14px;margin-top:4px"><span>${q > 0 ? qty(q, p.unit) : "—"}</span><span>${money(p.price)}/${unitName(p.unit)}</span></div>
    <div style="text-align:center;font-weight:800;font-size:22px;margin:4px 0">${money(Math.round(p.price * q))} so'm</div>
    <div style="text-align:center">${code ? ean13Svg(code, 2, 46) : '<span style="color:#999">miqdor kiriting</span>'}</div></div>`;
}

export default {
  async render(el) {
    root = el;
    el.innerHTML = `<div class="grid g-even">
      <div class="card"><div class="card-h"><div class="input-wrap sp">${icon("search")}<input class="input" id="q" placeholder="Tovar: nom yoki PLU"></div></div>
        <div id="pl" style="max-height:calc(100vh - 220px);overflow:auto"></div></div>
      <div class="stack">
        <div class="card pad stack">
          <h2 id="pn">Tovar tanlanmagan</h2>
          <div class="grid g2">
            <div class="field"><label id="ql">Og'irlik</label><div class="row nowrap"><input class="input big" id="w" inputmode="decimal" placeholder="0">
              <div class="seg" id="um"><button data-m="kg" class="on">kg</button><button data-m="g">g</button></div></div></div>
            <div class="field"><label>Nusxa soni</label><input class="input big" id="cp" type="number" min="1" value="1"></div>
          </div>
          <div class="quick" id="qk"></div>
          <div id="npbox"></div>
          <div id="pv"></div>
          <div class="row"><button class="btn" id="add">${icon("plus")} Navbatga qo'shish</button><span class="sp"></span>
            <button class="btn primary lg" id="pr">${icon("printer")} Chop etish (Enter)</button></div>
        </div>
        <div class="card"><div class="card-h"><h3>Navbat va oxirgi yorliqlar</h3><button class="btn sm" id="pq">${icon("printer")} Navbatni chop etish</button></div><div id="rc"></div></div>
      </div></div>`;
    products = await api("/api/products");
    let mode = "kg";
    const w = $("#w", el);
    const q = () => { const v = parseNum(w.value); return sel && sel.unit === "kg" && mode === "g" ? v / 1000 : v; };
    const upd = () => { $("#pv", el).innerHTML = preview(sel, q()); };
    const drawList = () => {
      const s = $("#q", el).value.trim().toLowerCase();
      $("#pl", el).innerHTML = `<table class="t"><tbody>${products.filter((p) => !s || p.name.toLowerCase().includes(s) || String(p.plu) === s)
        .map((p) => `<tr class="click" data-id="${p.id}" style="${sel && sel.id === p.id ? "background:var(--primary-soft)" : ""}"><td><b>${esc(p.name)}</b><div class="faint">PLU ${p.plu}</div></td>
          <td class="num">${money(p.price)}<span class="faint">/${unitName(p.unit)}</span></td></tr>`).join("")}</tbody></table>`;
      $$("tr[data-id]", el).forEach((tr) => (tr.onclick = () => choose(products.find((p) => p.id === Number(tr.dataset.id)))));
    };
    const choose = (p) => {
      sel = p;
      $("#pn", el).textContent = p.name;
      $("#ql", el).textContent = p.unit === "kg" ? "Og'irlik" : "Soni (dona)";
      $("#um", el).classList.toggle("hidden", p.unit !== "kg");
      const pre = p.unit === "kg" ? (mode === "kg" ? [0.5, 1, 1.5, 2, 2.5, 3, 5, 10] : [200, 300, 500, 700, 800, 1000, 1500, 2000]) : [1, 2, 3, 5, 6, 10, 12, 20];
      $("#qk", el).innerHTML = pre.map((x) => `<button class="btn" data-v="${x}">${String(x).replace(".", ",")}${p.unit === "kg" ? (mode === "kg" ? " kg" : " g") : ""}</button>`).join("");
      $$("#qk button", el).forEach((b) => (b.onclick = () => { w.value = b.dataset.v.replace(".", ","); upd(); w.focus(); }));
      drawList(); upd(); w.focus(); w.select();
    };
    $$("#um button", el).forEach((b) => (b.onclick = () => {
      const cur = q(); mode = b.dataset.m;
      $$("#um button", el).forEach((x) => x.classList.toggle("on", x === b));
      if (cur) w.value = mode === "g" ? Math.round(cur * 1000) : String(cur).replace(".", ",");
      sel && choose(sel);
    }));
    $("#q", el).oninput = drawList;
    w.oninput = upd;
    const item = () => {
      if (!sel) throw new Error("Tovarni tanlang");
      const v = q();
      if (!(v > 0)) throw new Error("Miqdorni kiriting");
      return { product_id: sel.id, qty: v, copies: Math.max(1, parseInt($("#cp", el).value) || 1), name: sel.name, unit: sel.unit, total: Math.round(sel.price * v), queued: true };
    };
    const doPrint = async (list) => {
      try {
        const r = await printLabels(list.map(({ product_id, qty, copies }) => ({ product_id, qty, copies })));
        r.labels.forEach((l) => recent.unshift({ ...l, product_id: 0, queued: false, at: new Date() }));
        recent = recent.filter((x) => !x.queued || !list.includes(x)).slice(0, 30);
        toast(`${r.labels.length} ta yorliq chop etildi`, "ok");
        drawRecent();
      } catch (e) { fail(e); }
    };
    $("#pr", el).onclick = () => { try { doPrint([item()]); w.value = ""; upd(); w.focus(); } catch (e) { fail(e); } };
    $("#add", el).onclick = () => { try { recent.unshift(item()); drawRecent(); w.value = ""; upd(); w.focus(); } catch (e) { fail(e); } };
    $("#pq", el).onclick = () => { const qd = recent.filter((r) => r.queued); qd.length ? doPrint(qd) : toast("Navbat bo'sh"); };
    w.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); $("#pr", el).click(); } });
    w.setAttribute("data-np", ""); $("#cp", el).setAttribute("data-np", "");
    $("#npbox", el).append(numpad(el, { target: w, onEnter: () => $("#pr", el).click() }));
    const drawRecent = () => {
      $("#rc", el).innerHTML = recent.length ? `<table class="t"><tbody>${recent.map((r, i) => `<tr><td>${r.queued ? '<span class="badge warn">navbatda</span>' : '<span class="badge ok">chiqdi</span>'} <b>${esc(r.name)}</b>
        ${r.code ? `<div class="faint">${r.code}</div>` : ""}</td><td class="num">${qty(r.qty, r.unit)}${r.copies > 1 ? " ×" + r.copies : ""}</td><td class="num">${money(r.total)}</td>
        <td class="num">${r.queued ? `<button class="btn sm ghost" data-rm="${i}">${icon("x")}</button>` : ""}</td></tr>`).join("")}</tbody></table>` : '<div class="empty">Hali yorliq yo\'q</div>';
      $$("[data-rm]", el).forEach((b) => (b.onclick = () => { recent.splice(Number(b.dataset.rm), 1); drawRecent(); }));
    };
    drawList(); drawRecent(); upd();
    $("#q", el).focus();
  },
};

// Tovar kartasidan tezkor yorliq
export function labelDialog(p) {
  const body = h(`<div class="stack"><div class="grid g2">
    <div class="field"><label>${p.unit === "kg" ? "Og'irlik (kg)" : "Soni"}</label><input class="input big" id="w" inputmode="decimal" value="${p.unit === "kg" ? "1" : "1"}"></div>
    <div class="field"><label>Nusxa</label><input class="input big" id="c" type="number" min="1" value="1"></div></div><div id="pv"></div></div>`);
  const m = modal({ title: "Yorliq: " + p.name, body, foot: `<button class="btn" data-c>Bekor</button><button class="btn primary" data-ok>${icon("printer")} Chop etish</button>` });
  const w = $("#w", body);
  const upd = () => ($("#pv", body).innerHTML = preview(p, parseNum(w.value)));
  w.oninput = upd; upd();
  const ok = async () => {
    try { await printLabels([{ product_id: p.id, qty: parseNum(w.value), copies: parseInt($("#c", body).value) || 1 }]); m.close(); toast("Yorliq chop etildi", "ok"); } catch (e) { fail(e); }
  };
  $("[data-ok]", m.el).onclick = ok;
  $("[data-c]", m.el).onclick = m.close;
  body.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); ok(); } });
  withNumpad(m, "#w, #c", ok);
}
