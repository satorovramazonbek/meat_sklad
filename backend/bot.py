"""Telegram bot: sklad va do'konni chat orqali boshqarish + WebApp tugmasi.

Bot o'zi faqat egasiga yozadi: har bir sotuv/xarajat (Sozlamalar → Telegram bot), kunlik zaxira, disk ogohlantirishi.
Do'kon kompyuteridagi sotuvlar sinxron orqali serverga kelgach (sotuvdan ~1 daqiqa keyin, internet bo'lsa) yuboriladi.
Hamma amallar serverning o'z API'si orqali bajariladi (qoldiq tekshiruvi, huquqlar, sinxron bir xil).

Kirish: /start → parol. Har bir rolga alohida parol (Sozlamalar → Telegram bot):
    egasi (hammasini ko'radi va boshqaradi) · sklad xodimi (faqat sklad) · do'kon sotuvchisi (faqat do'kon).
Parol to'g'ri bo'lsa, shu Telegram akkaunt uchun xodim yaratiladi — kim nima qilgani ko'rinib turadi.

Ishga tushirish (server bilan bir joyda, bir xil DATA_DIR / DATABASE_URL / SECRET_KEY):
    TELEGRAM_BOT_TOKEN=...  API_URL=http://127.0.0.1:8000  [WEBAPP_URL=https://...]  python bot.py
"""
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
WEBAPP = os.environ.get("WEBAPP_URL", "").strip().rstrip("/")
API_URL = os.environ.get("API_URL", "http://127.0.0.1:8000").rstrip("/")
TG = f"https://api.telegram.org/bot{TOKEN}/"
LOCS = {"sklad": "Sklad", "shop": "Do'kon"}
ROLE_TEXT = {"admin": "Egasi", "manager": "Mudir", "keeper": "Omborchi", "seller": "Sotuvchi"}
# parol kaliti -> (rol, joy)
BOT_ROLES = {"bot_pw_admin": ("admin", ""), "bot_pw_sklad": ("manager", "sklad"), "bot_pw_shop": ("seller", "shop")}

B_STOCK, B_SELL, B_IN, B_MOVE, B_TODAY = "📦 Qoldiq", "🛒 Sotish", "📥 Kirim", "🔁 Ko'chirish", "📊 Bugun"
B_SALES, B_MOVES, B_EXIT = "🧾 Sotuvlar", "🚚 Harakatlar", "🚪 Chiqish"
B_LOC = "🏬 Joy: "
B_GIVE = "🚚 Do'konga berish"
# ONLY_LOC=sklad: server faqat sklad uchun (do'kon bazasi alohida). Joy almashtirish yo'q, "Ko'chirish" o'rniga "Do'konga berish".
ONLY = os.environ.get("ONLY_LOC", "").strip().lower() if os.environ.get("ONLY_LOC", "").strip().lower() in LOCS else ""

try:  # macOS python.org Python'da tizim sertifikatlari bo'lmasligi mumkin — certifi to'plami
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()

chats: dict[int, dict] = {}         # chat_id -> holat (joy, savat, xaridor, kutilayotgan javob)
fails: dict[int, list[float]] = {}  # noto'g'ri parol urinishlari


# ---------------- Telegram ----------------
def tg(method: str, **params):
    req = urllib.request.Request(TG + method, data=json.dumps(params).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=40, context=SSL_CTX) as r:
        return json.loads(r.read())


def send(chat: int, text: str, kb=None, inline=None):
    p = {"chat_id": chat, "text": text[:4000], "parse_mode": "HTML", "disable_web_page_preview": True}
    if inline is not None:
        p["reply_markup"] = {"inline_keyboard": inline}
    elif kb is not None:
        p["reply_markup"] = kb
    try:
        return tg("sendMessage", **p)
    except urllib.error.HTTPError as e:
        print("sendMessage:", e.read()[:300])


def h(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def money(v) -> str:
    return f"{int(v):,}".replace(",", " ")


def qty(v, unit) -> str:
    v = float(v)
    if unit == "kg":
        return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"
    return f"{v:g} dona"


def hm(iso: str) -> str:
    return iso[11:16] if iso and iso[:10] == date.today().isoformat() else f"{iso[8:10]}.{iso[5:7]} {iso[11:16]}"


# ---------------- foydalanuvchi ----------------
def _db():
    from app.db import SessionLocal
    from app.services import replica  # noqa: F401 — sinxron uchun rev belgilash
    return SessionLocal()


def user_for(tg_id: int):
    from sqlalchemy import select
    from app.models import User
    with _db() as db:
        u = db.scalar(select(User).where(User.telegram_id == tg_id, User.is_active))
        if u:
            db.expunge(u)
        return u


def login(tg_id: int, frm: dict, password: str):
    """Parol qaysi rolga tegishli bo'lsa, shu Telegram akkaunt uchun xodim yaratadi/yangilaydi."""
    from sqlalchemy import select
    from app.models import User
    from app.security import hash_password, verify_password
    from app.services import settings as st_
    with _db() as db:
        conf = st_.get_all(db)
        if not any(conf.get(k) for k in BOT_ROLES):
            return None, "Administrator hali bot parollarini o'rnatmagan (dasturda: Sozlamalar → Telegram bot)."
        role = next((BOT_ROLES[k] for k in BOT_ROLES if conf.get(k) and (not ONLY or BOT_ROLES[k][1] in ("", ONLY))
                     and verify_password(password, conf[k])), None)
        if not role:
            return None, None
        name = " ".join(x for x in (frm.get("first_name"), frm.get("last_name")) if x) or frm.get("username") or f"tg{tg_id}"
        u = db.scalar(select(User).where(User.username == f"tg{tg_id}"))
        if u is None:
            u = User(username=f"tg{tg_id}", password_hash=hash_password(os.urandom(16).hex()))
            db.add(u)
        for o in db.scalars(select(User).where(User.telegram_id == tg_id)):
            o.telegram_id = None
        db.flush()
        u.full_name, u.role, u.location = name[:120], role[0], role[1]
        u.telegram_id, u.is_active = tg_id, True
        db.commit()
        db.refresh(u)
        db.expunge(u)
        return u, None


def logout(tg_id: int):
    from sqlalchemy import select
    from app.models import User
    with _db() as db:
        for u in db.scalars(select(User).where(User.telegram_id == tg_id)):
            u.telegram_id = None
        db.commit()


class ApiError(Exception):
    pass


def api(user, path: str, body=None):
    from app.security import make_token
    req = urllib.request.Request(API_URL + path, data=json.dumps(body).encode() if body is not None else None,
                                 method="POST" if body is not None else "GET",
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + make_token(user)})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("detail")
        except Exception:
            msg = None
        raise ApiError(msg if isinstance(msg, str) else f"Xato ({e.code})")
    except urllib.error.URLError:
        raise ApiError("Server ishlamayapti (API_URL)")


# ---------------- yordamchi ----------------
def st(chat: int, user=None) -> dict:
    s = chats.setdefault(chat, {"loc": ONLY or "sklad", "cart": [], "cust": None, "wait": None})
    if ONLY:
        s["loc"] = ONLY
    elif user is not None and user.location:
        s["loc"] = user.location          # joyga bog'langan xodim — faqat o'z joyi
    return s


def stock_of(p, loc):
    return float(p["wh_stock"] if loc == "sklad" else p["stock"])


def can_stock(user) -> bool:
    return user.role in ("admin", "manager")


def menu(s, user) -> dict:
    rows = [[{"text": B_SELL}, {"text": B_STOCK}]]
    if can_stock(user):
        rows.append([{"text": B_IN}, {"text": B_GIVE if ONLY == "sklad" else B_MOVE}])
    rows.append([{"text": B_TODAY}, {"text": B_SALES}])
    last = [{"text": B_MOVES}] if can_stock(user) else []
    if not user.location and not ONLY:
        last.append({"text": B_LOC + LOCS[s["loc"]]})
    last.append({"text": B_EXIT})
    rows.append(last)
    if WEBAPP.startswith("https://"):
        rows.append([{"text": "🖥 To'liq panel", "web_app": {"url": WEBAPP + "/tg"}}])
    return {"keyboard": rows, "resize_keyboard": True, "is_persistent": True}


def parse_num(t: str):
    t = t.strip().lower().replace(" ", "").replace(",", ".")
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(g|gr|gramm|kg)?", t)
    if not m:
        return None, None
    return float(m.group(1)), m.group(2)


def parse_qty(t: str, unit: str):
    """'1,5' -> 1.5 kg; '500g' -> 0.5 kg; dona — butun son. Ikkinchi so'z — narx (ixtiyoriy)."""
    parts = t.replace("x", " ").split()
    if not parts:
        return None, None
    q, suf = parse_num(parts[0])
    if q is None:
        return None, None
    if unit == "kg" and suf in ("g", "gr", "gramm"):
        q = q / 1000
    if unit == "dona" and q != int(q):
        return None, None
    price = None
    if len(parts) > 1:
        pr = re.sub(r"\D", "", "".join(parts[1:]))
        price = int(pr) if pr else None
    return q, price


def find_products(user, text: str):
    t = text.strip().lower()
    prods = api(user, "/api/products")
    if t.isdigit():
        exact = [p for p in prods if str(p["plu"]) == t or p.get("barcode") == t]
        if exact:
            return exact
    return [p for p in prods if t in p["name"].lower()]


def ask_product(chat: int, s: dict, action: str, title: str):
    s["wait"] = {"step": "product", "action": action}
    send(chat, f"{title}\nTovar nomini yoki PLU raqamini yozing:")


def show_matches(chat, s, user, text):
    found = find_products(user, text)
    if not found:
        return send(chat, "Topilmadi. Boshqacha yozib ko'ring (masalan: <i>mol</i> yoki PLU <i>12</i>).")
    loc = s["loc"]
    rows = [[{"text": f"{p['name']} · {qty(stock_of(p, loc), p['unit'])} · {money(p['price'])}",
              "callback_data": f"p:{p['id']}"}] for p in found[:10]]
    send(chat, f"Tanlang ({LOCS[loc]} qoldig'i):" + (f"\n…yana {len(found) - 10} ta, aniqroq yozing" if len(found) > 10 else ""),
         inline=rows)


def cust_label(c) -> str:
    return ("🏢 " if (c.get("kind") or "firm") == "firm" else "👤 ") + c["name"]


def cart_text(s) -> str:
    if not s["cart"]:
        return "Savat bo'sh"
    lines = [f"🛒 <b>Savat — {LOCS[s['loc']]}</b>"]
    for i, l in enumerate(s["cart"], 1):
        lines.append(f"{i}. {h(l['name'])} — {qty(l['qty'], l['unit'])} × {money(l['price'])} = <b>{money(l['qty'] * l['price'])}</b>")
    lines.append(f"\nJami: <b>{money(sum(round(l['qty'] * l['price']) for l in s['cart']))} so'm</b>")
    lines.append("Xaridor: " + (h(cust_label(s["cust"])) if s["cust"] else "oddiy (tanlanmagan)"))
    return "\n".join(lines)


def show_cart(chat, s):
    send(chat, cart_text(s), inline=[
        [{"text": "➕ Yana tovar", "callback_data": "c:add"}, {"text": "👤 Xaridor", "callback_data": "c:cust"}],
        [{"text": "💵 Naqd", "callback_data": "pay:cash"}, {"text": "💳 Karta", "callback_data": "pay:card"},
         {"text": "📒 Qarzga", "callback_data": "pay:debt"}],
        [{"text": "🗑 Bekor qilish", "callback_data": "c:clear"}]])


def customers(user, text="", debt=False):
    items = api(user, "/api/customers")["items"]
    if debt and not api(user, "/api/settings").get("person_debt"):
        items = [c for c in items if (c.get("kind") or "firm") == "firm"]
    t = text.strip().lower()
    if t:
        items = [c for c in items if t in c["name"].lower() or t in (c.get("phone") or "")]
    items.sort(key=lambda c: ((c.get("kind") or "firm") != "firm", c["name"].lower()))
    return items


def ask_customer(chat, s, user, debt=False):
    s["wait"] = {"step": "customer", "debt": debt}
    items = customers(user, debt=debt)[:12]
    rows = [[{"text": cust_label(c) + (f" · qarz {money(c['balance'])}" if c.get("balance") else ""),
              "callback_data": f"cu:{c['id']}"}] for c in items]
    if not debt:
        rows.append([{"text": "Oddiy xaridor (tanlamaslik)", "callback_data": "cu:0"}])
    send(chat, ("Qarzga kimga? " if debt else "Xaridorni tanlang ") + "yoki ismini yozing:"
         + ("\n<i>Oddiy xaridorga qarz o'chirilgan — faqat firmalar.</i>" if debt and not api(user, "/api/settings").get("person_debt") else ""),
         inline=rows)


# ---------------- amallar ----------------
def do_stock(chat, s, user):
    prods = api(user, "/api/products")
    both = not user.location and not ONLY
    lines = ["<b>Qoldiq</b> " + ("(sklad / do'kon)" if both else f"— {LOCS[s['loc']]}")]
    for p in prods:
        w, sh = float(p["wh_stock"]), float(p["stock"])
        if both and (w or sh):
            lines.append(f"• {h(p['name'])}: <b>{qty(w, p['unit'])}</b> / {qty(sh, p['unit'])}")
        elif not both and stock_of(p, s["loc"]):
            lines.append(f"• {h(p['name'])}: <b>{qty(stock_of(p, s['loc']), p['unit'])}</b>")
    if len(lines) == 1:
        lines.append("Hech narsa yo'q")
    text = "\n".join(lines)
    for i in range(0, len(text), 3900):
        send(chat, text[i:i + 3900])


def _summary(t, user) -> str:
    return (f"Sotuvlar: {t['count']} ta · Tushum: <b>{money(t['revenue'])}</b>\n"
            f"Naqd {money(t['cash'])} · Karta {money(t['card'])} · Qarz {money(t['debt'])}\n"
            f"Go'sht: {qty(t['kg_sold'], 'kg')}" + (f" · Foyda: {money(t['profit'])}" if user.role == "admin" else ""))


def do_today(chat, s, user):
    if user.location or ONLY:
        loc = user.location or ONLY
        d = api(user, f"/api/reports/dashboard?days=1&location={loc}")
        return send(chat, f"📊 <b>Bugun — {LOCS[loc]}</b>\n" + _summary(d["today"], user)
                    + ("" if user.location else f"\n\nXaridorlar umumiy qarzi: <b>{money(d['total_debt'])}</b>"))
    parts = []
    for loc in ("sklad", "shop", ""):
        d = api(user, f"/api/reports/dashboard?days=1&location={loc}")
        parts.append(f"<b>{LOCS.get(loc, 'Jami')}</b>\n" + _summary(d["today"], user))
    send(chat, "📊 <b>Bugun</b>\n\n" + "\n\n".join(parts) + f"\n\nXaridorlar umumiy qarzi: <b>{money(d['total_debt'])}</b>")


def do_sales(chat, s, user):
    today = date.today().isoformat()
    r = api(user, f"/api/sales?date_from={today}&date_to={today}&limit=40")
    if not r["items"]:
        return send(chat, "Bugun sotuv yo'q")
    lines = [f"🧾 <b>Bugungi sotuvlar</b> ({r['totals']['count']} ta, {money(r['totals']['total'])} so'm)"]
    for x in r["items"][:30]:
        who = ("🏢 " if x["customer_kind"] == "firm" else "👤 ") + h(x["customer"]) if x["customer"] else "oddiy xaridor"
        parts = [(n, x.get(k) or 0) for n, k in (("naqd", "paid_cash"), ("karta", "paid_card"), ("o'tkazma", "paid_transfer"),
                                                    ("boshqa", "paid_other"), ("qarz", "debt"))]
        parts = [(n, v) for n, v in parts if v]
        pay = parts[0][0] if len(parts) == 1 else ", ".join(f"{n} {money(v)}" for n, v in parts) or "—"
        lines.append(f"\n<b>№{h(x['no'])}</b> {hm(x['created_at'])} · {LOCS[x['location']]}{' · ❌bekor' if x['status'] == 'void' else ''}\n"
                     f"{h(x['items_text'])}\n{money(x['total'])} so'm ({pay}) → {who} · sotdi: {h(x['user'])}")
    text = "\n".join(lines)
    for i in range(0, len(text), 3900):
        send(chat, text[i:i + 3900])


def do_moves(chat, s, user):
    d1 = (date.today() - timedelta(days=6)).isoformat()
    rows = api(user, f"/api/stock/moves?date_from={d1}&date_to={date.today().isoformat()}&limit=300")
    rows = [m for m in rows if m["kind"] in ("in", "writeoff", "adjust") or (m["kind"] in ("transfer", "produce") and m["qty"] < 0)
            or (m["kind"] == "produce" and m["qty"] > 0)]
    if not rows:
        return send(chat, "So'nggi 7 kunda kirim yoki ko'chirish yo'q")
    lines = ["🚚 <b>Harakatlar (7 kun)</b>"]
    for m in rows[:35]:
        if m["kind"] == "transfer":
            dst = "shop" if m["location"] == "sklad" else "sklad"
            lines.append(f"\n🔁 {hm(m['created_at'])} <b>{h(m['product'])}</b> {qty(-m['qty'], m['unit'])}\n"
                         f"{LOCS[m['location']]} → {LOCS[dst]} · olib ketdi: <b>{h(m['receiver'] or '—')}</b> · berdi: {h(m['user'])}")
        elif m["kind"] == "produce":
            lines.append(f"\n🍳 {hm(m['created_at'])} {LOCS[m['location']]} · <b>{h(m['product'])}</b> "
                         f"{'+' if m['qty'] > 0 else ''}{qty(m['qty'], m['unit'])}\n{h(m['note'])} · {h(m['user'])}")
        else:
            icon = {"in": "📥", "writeoff": "🗑", "adjust": "⚖️"}[m["kind"]]
            extra = f" · {h(m['supplier'])}" if m["supplier"] else ""
            lines.append(f"\n{icon} {hm(m['created_at'])} {m['kind_text']} · {LOCS[m['location']]}\n"
                         f"<b>{h(m['product'])}</b> {'+' if m['qty'] > 0 else ''}{qty(m['qty'], m['unit'])}{extra} · {h(m['user'])}")
    text = "\n".join(lines)
    for i in range(0, len(text), 3900):
        send(chat, text[i:i + 3900])


def checkout(chat, s, user, pay):
    total = sum(round(l["qty"] * l["price"]) for l in s["cart"])
    cust = s["cust"]
    body = {"items": [{"product_id": l["id"], "qty": l["qty"], "price": l["price"]} for l in s["cart"]],
            "location": s["loc"], "note": "Telegram bot",
            "paid_cash": total if pay == "cash" else 0, "paid_card": total if pay == "card" else 0,
            "customer_id": cust["id"] if cust else None}
    try:
        r = api(user, "/api/sales", body)
    except ApiError as e:
        return send(chat, f"❌ {h(e)}")
    s["cart"], s["cust"], s["wait"] = [], None, None
    send(chat, f"✅ Chek № <b>{h(r.get('no') or r['id'])}</b> saqlandi — {money(r['total'])} so'm"
               + (f"\nXaridor: {h(cust_label(cust))}" if cust else "")
               + (f"\nQarz: {money(r['debt'])}" if r.get("debt") else ""), kb=menu(s, user))


def do_transfer(chat, s, user, w, receiver):
    p, q = w["product"], w["qty"]
    other = "shop" if s["loc"] == "sklad" else "sklad"
    try:
        r = api(user, "/api/stock/transfer", {"product_id": p["id"], "qty": q, "from_loc": s["loc"], "to_loc": other,
                                              "receiver": receiver, "note": w.get("note", "")})
    except ApiError as e:
        return send(chat, f"❌ {h(e)}")
    s["wait"] = None
    if ONLY:
        return send(chat, f"✅ {h(p['name'])}: {qty(q, p['unit'])} do'konga berildi"
                          + (f"\nOlib ketdi: <b>{h(receiver)}</b>" if receiver else "")
                          + f"\nSkladda qoldi: {qty(stock_of(r, s['loc']), p['unit'])}")
    send(chat, f"✅ {h(p['name'])}: {qty(q, p['unit'])} {LOCS[s['loc']]} → {LOCS[other]}"
               + (f"\nOlib ketdi: <b>{h(receiver)}</b>" if receiver else "")
               + f"\nSklad: {qty(r['wh_stock'], p['unit'])} · Do'kon: {qty(r['stock'], p['unit'])}")


def on_text(chat: int, user, text: str):
    s = st(chat, user)
    if text.startswith("/start") or text == "/menu":
        s["wait"] = None
        where = LOCS[user.location] if user.location else "hammasi"
        return send(chat, f"Salom, {h(user.full_name or user.username)}! ({ROLE_TEXT.get(user.role, user.role)}, {where})\n"
                          f"Joy: <b>{LOCS[s['loc']]}</b>. Pastdagi tugmalardan foydalaning.", kb=menu(s, user))
    if text in (B_EXIT, "/logout", "/chiqish"):
        logout(user.telegram_id)
        chats.pop(chat, None)
        return send(chat, "Chiqdingiz. Qayta kirish uchun /start", kb={"remove_keyboard": True})
    if text.startswith(B_LOC):
        if user.location or ONLY:
            return send(chat, f"Siz faqat {LOCS[user.location]} bilan ishlaysiz", kb=menu(s, user))
        s["loc"] = "shop" if s["loc"] == "sklad" else "sklad"
        s["cart"], s["cust"], s["wait"] = [], None, None
        return send(chat, f"Joy: <b>{LOCS[s['loc']]}</b>", kb=menu(s, user))
    simple = {B_STOCK: do_stock, B_TODAY: do_today, B_SALES: do_sales, B_MOVES: do_moves}
    if text in simple:
        s["wait"] = None
        return simple[text](chat, s, user)
    if text == B_SELL:
        if s["cart"]:
            return show_cart(chat, s)
        return ask_product(chat, s, "sell", f"🛒 Sotish — {LOCS[s['loc']]}")
    if text == B_IN:
        return ask_product(chat, s, "in", f"📥 Kirim — {LOCS[s['loc']]}")
    if text in (B_MOVE, B_GIVE):
        other = "shop" if s["loc"] == "sklad" else "sklad"
        if ONLY:
            return ask_product(chat, s, "move", f"🚚 Do'konga berish (skladdan ayiriladi)")
        return ask_product(chat, s, "move", f"🔁 Ko'chirish: {LOCS[s['loc']]} → {LOCS[other]}")

    w = s.get("wait")
    if not w or w["step"] == "product":
        return show_matches(chat, s, user, text) if text.strip() else None
    if w["step"] == "qty":
        p = w["product"]
        q, price = parse_qty(text, p["unit"])
        if not q or q <= 0:
            return send(chat, "Miqdorni to'g'ri yozing: <i>2,5</i> yoki <i>500g</i>" + (" (dona — butun son)" if p["unit"] == "dona" else ""))
        a = w["action"]
        if a == "sell":
            s["cart"].append({"id": p["id"], "name": p["name"], "unit": p["unit"], "qty": q, "price": price or p["price"]})
            s["wait"] = None
            return show_cart(chat, s)
        if a == "in":
            s["wait"] = {"step": "supplier", "product": p, "qty": q, "cost": price}
            return send(chat, "Kimdan keldi? (yetkazib beruvchi) — yoki «-»")
        if a == "move":
            s["wait"] = {"step": "receiver", "product": p, "qty": q}
            return send(chat, "Kim olib ketyapti? (ism, mashina raqami) — yoki «-»")
    if w["step"] == "supplier":
        p, q = w["product"], w["qty"]
        sup = "" if text.strip() == "-" else text.strip()
        try:
            r = api(user, "/api/stock/in", {"product_id": p["id"], "qty": q, "cost_price": w["cost"], "location": s["loc"],
                                           "supplier": sup, "note": "Telegram bot"})
        except ApiError as e:
            return send(chat, f"❌ {h(e)}")
        s["wait"] = None
        return send(chat, f"✅ Kirim: {h(p['name'])} +{qty(q, p['unit'])}" + (f" ({h(sup)})" if sup else "")
                          + f"\n{LOCS[s['loc']]}da endi: <b>{qty(stock_of(r, s['loc']), p['unit'])}</b>")
    if w["step"] == "receiver":
        return do_transfer(chat, s, user, w, "" if text.strip() == "-" else text.strip())
    if w["step"] == "customer":
        found = customers(user, text, debt=w.get("debt"))
        if not found:
            return send(chat, "Xaridor topilmadi, boshqacha yozing.")
        return send(chat, "Tanlang:", inline=[[{"text": cust_label(c), "callback_data": f"cu:{c['id']}"}] for c in found[:10]])


def on_callback(chat: int, user, data: str):
    s = st(chat, user)
    w = s.get("wait") or {}
    if data.startswith("p:"):
        pid = int(data[2:])
        p = next((x for x in api(user, "/api/products") if x["id"] == pid), None)
        if not p:
            return send(chat, "Tovar topilmadi")
        action = w.get("action", "sell")
        s["wait"] = {"step": "qty", "action": action, "product": p}
        hint = {"sell": f"Narx: {money(p['price'])}/{'kg' if p['unit'] == 'kg' else 'dona'}. Boshqa narxda sotish uchun: <i>2,5 75000</i>",
                "in": f"Tannarxni ham yozish mumkin: <i>50 68000</i> (hozir {money(p.get('cost_price') or 0)})",
                "move": ""}[action]
        return send(chat, f"<b>{h(p['name'])}</b> — {LOCS[s['loc']]}da {qty(stock_of(p, s['loc']), p['unit'])}\n"
                          f"Miqdorni yozing ({'kg yoki gramm: 1,5 / 500g' if p['unit'] == 'kg' else 'dona'}).\n{hint}")
    if data == "c:add":
        return ask_product(chat, s, "sell", "➕ Yana tovar")
    if data == "c:cust":
        return ask_customer(chat, s, user)
    if data == "c:clear":
        s["cart"], s["cust"], s["wait"] = [], None, None
        return send(chat, "Savat tozalandi", kb=menu(s, user))
    if data.startswith("pay:"):
        if not s["cart"]:
            return send(chat, "Savat bo'sh")
        if data == "pay:debt":
            if not s["cust"] or (s["cust"].get("kind") == "person" and not api(user, "/api/settings").get("person_debt")):
                return ask_customer(chat, s, user, debt=True)
        return checkout(chat, s, user, data[4:])
    if data.startswith("cu:"):
        cid = int(data[3:])
        debt = w.get("debt")
        s["wait"] = None
        s["cust"] = next(({"id": c["id"], "name": c["name"], "kind": c.get("kind") or "firm"}
                          for c in api(user, "/api/customers")["items"] if c["id"] == cid), None) if cid else None
        if debt and s["cust"]:
            return checkout(chat, s, user, "debt")
        return show_cart(chat, s)


def handle(upd: dict):
    if "callback_query" in upd:
        q = upd["callback_query"]
        try:
            tg("answerCallbackQuery", callback_query_id=q["id"])
        except Exception:
            pass
        chat, frm, kind, payload, mid = q["message"]["chat"]["id"], q["from"], "cb", q.get("data", ""), None
    else:
        msg = upd.get("message") or {}
        if "text" not in msg:
            return
        chat, frm, kind, payload, mid = msg["chat"]["id"], msg["from"], "msg", msg["text"], msg.get("message_id")
    user = user_for(frm["id"])
    if not user:
        return on_guest(chat, frm, kind, payload, mid)
    try:
        (on_callback if kind == "cb" else on_text)(chat, user, payload)
    except ApiError as e:
        send(chat, f"❌ {h(e)}")


def on_guest(chat, frm, kind, text, mid):
    """Kirmagan odam: parol so'raladi. Parolli xabar chatdan o'chiriladi."""
    if kind != "msg":
        return
    if text.startswith("/"):
        return send(chat, "Go'sht Sklad. 🔐 Parolni yozing:", kb={"remove_keyboard": True})
    now = time.time()
    recent = [t for t in fails.get(frm["id"], []) if now - t < 900]
    fails[frm["id"]] = recent
    if len(recent) >= 5:
        return send(chat, "Ko'p marta noto'g'ri parol. 15 daqiqadan keyin urinib ko'ring.")
    if mid:
        try:
            tg("deleteMessage", chat_id=chat, message_id=mid)
        except Exception:
            pass
    user, err = login(frm["id"], frm, text.strip())
    if err:
        return send(chat, err)
    if not user:
        fails[frm["id"]].append(now)
        return send(chat, f"❌ Parol noto'g'ri ({5 - len(fails[frm['id']])} urinish qoldi).")
    fails.pop(frm["id"], None)
    on_text(chat, user, "/start")


# ---------------- nazorat: disk va kunlik zaxira egasining Telegramiga ----------------
BACKUP_HOUR = int(os.environ.get("BOT_BACKUP_HOUR", "21"))   # har kuni shu soatdan keyin (server vaqti)
DISK_MIN_FREE_GB = float(os.environ.get("DISK_MIN_FREE_GB", "2"))


def _admin_chats() -> list[int]:
    from sqlalchemy import select
    from app.models import User
    with _db() as db:
        return [u.telegram_id for u in db.scalars(select(User).where(User.role == "admin", User.is_active,
                                                                      User.telegram_id.is_not(None)))]


def _state_file():
    from app.config import DATA_DIR
    return DATA_DIR / "bot_state.json"


def _state() -> dict:
    try:
        return json.loads(_state_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(s: dict):
    _state_file().write_text(json.dumps(s), encoding="utf-8")


import threading as _th
_state_lock = _th.Lock()


def _update_state(**kv):
    """Bir nechta oqim (zaxira, sotuv xabarlari) bir faylga yozadi — bir-birining yozganini o'chirmasin."""
    with _state_lock:
        s = _state()
        s.update(kv)
        _save_state(s)


def send_file(chat: int, name: str, data: bytes, caption: str = ""):
    """Telegram sendDocument (multipart) — tashqi kutubxonasiz."""
    b = "----gs" + os.urandom(8).hex()
    parts = []
    for k, v in (("chat_id", str(chat)), ("caption", caption), ("parse_mode", "HTML")):
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{b}\r\nContent-Disposition: form-data; name="document"; filename="{name}"\r\n'
                 f'Content-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    req = urllib.request.Request(TG + "sendDocument", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={b}"})
    with urllib.request.urlopen(req, timeout=120, context=SSL_CTX) as r:
        return json.loads(r.read())


def daily_backup(force: bool = False) -> int:
    """Bazaning izchil nusxasi (gzip) egasi(lar)ning Telegramiga — server buzilsa ham ma'lumot qoladi."""
    import gzip
    import sqlite3
    import tempfile
    from app.services import backup as bk
    src = bk.db_path()
    chats_ = _admin_chats()
    if not src or not src.exists() or not chats_:
        return 0
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d) / "copy.db"
        s, t = sqlite3.connect(src), sqlite3.connect(tmp)
        try:
            s.backup(t)
        finally:
            t.close(); s.close()
        data = gzip.compress(tmp.read_bytes(), 9)
    if len(data) > 45 * 1024 * 1024:
        for c in chats_:
            send(c, "⚠️ Baza nusxasi Telegram uchun juda katta (45 MB dan ortiq) — zaxirani boshqa usulda olish kerak.")
        return 0
    name = f"gosht_sklad_{date.today():%Y-%m-%d}.db.gz"
    n = 0
    for c in chats_:
        try:
            send_file(c, name, data, f"🗄 Kunlik zaxira nusxa · {date.today():%d.%m.%Y}\n"
                                     "Saqlab qo'ying. Server buzilsa, shu fayldan tiklanadi. Begonaga yubormang.")
            n += 1
        except Exception as e:
            print("zaxira yuborilmadi:", e)
    return n


def check_disk() -> str:
    import shutil
    from app.config import DATA_DIR
    u = shutil.disk_usage(DATA_DIR)
    free_gb, pct = u.free / 1024 ** 3, u.used * 100 / u.total
    if free_gb < DISK_MIN_FREE_GB or pct >= 92:
        return f"⚠️ <b>Server diski to'lmoqda</b>: {pct:.0f}% band, {free_gb:.1f} GB bo'sh.\nDisk to'lsa, sotuvlar saqlanmay qoladi — joy bo'shatish kerak."
    return ""


def watchdog():
    from datetime import datetime
    while True:
        try:
            st_ = _state()
            now = datetime.now()
            if now.hour >= BACKUP_HOUR and st_.get("backup") != date.today().isoformat():
                if daily_backup():
                    _update_state(backup=date.today().isoformat())
            msg = check_disk()
            if msg and time.time() - st_.get("disk_alert", 0) > 12 * 3600:
                for c in _admin_chats():
                    send(c, msg)
                _update_state(disk_alert=time.time())
        except Exception as e:
            print("nazorat:", repr(e))
        time.sleep(1800)


# ---------------- har bir sotuv / xarajat egasiga ----------------
FEED_BATCH = 12   # bir martada shundan ko'p kelsa (internet yo'q edi) — bitta umumiy xabar


def _feed_chats(db) -> list[int]:
    from app.services import settings as stt
    cfg = stt.get_all(db)
    if cfg.get("bot_notify_sales") is False:
        return []
    out = list(_admin_chats())
    for x in str(cfg.get("bot_notify_extra") or "").replace(";", ",").split(","):
        x = x.strip()
        if x.lstrip("-").isdigit() and int(x) not in out:
            out.append(int(x))
    return out


def _who(u) -> str:
    return h((u.full_name or u.username) if u else "—")


def _left(p, loc) -> str:
    if p is None:
        return ""
    v = p.wh_stock if loc == "sklad" else p.stock
    return f" <i>(qoldi {qty(v or 0, p.unit)})</i>"


def sale_msg(s, db) -> str:
    from app.models import Product
    loc = s.location or "shop"
    lines = [f"🧾 <b>Sotuv № {h(s.no or s.id)}</b> · {LOCS.get(loc, loc)} · {s.created_at:%d.%m %H:%M}",
             f"👤 Sotuvchi: {_who(s.user)}"]
    for i in s.items:
        p = db.get(Product, i.product_id) if i.product_id else None
        lines.append(f"• {h(i.name)} — {qty(i.qty, i.unit)} × {money(i.price)} = <b>{money(i.total)}</b>{_left(p, loc)}")
    if s.discount:
        lines.append(f"Chegirma: −{money(s.discount)}")
    lines.append(f"<b>Jami: {money(s.total)} so'm</b>")
    pay = [f"💵 naqd {money(s.paid_cash)}" if s.paid_cash else "", f"💳 karta {money(s.paid_card)}" if s.paid_card else "",
           f"🏦 o'tkazma {money(s.paid_transfer)}" if s.paid_transfer else "",
           f"📱 boshqa {money(s.paid_other)}" if s.paid_other else "",
           f"📒 qarz {money(s.debt)}" if s.debt else ""]
    lines.append(" · ".join(x for x in pay if x) or "—")
    if s.customer:
        lines.append(f"🤝 Xaridor: {h(s.customer.name)}")
    profit = s.total - sum(int(i.cost_price * i.qty) for i in s.items)
    lines.append(f"📈 Foyda: {money(profit)}")
    if s.status == "void":
        lines.append("❌ <b>Bu chek bekor qilingan</b>")
    return "\n".join(lines)


def expense_msg(e) -> str:
    from app.routers.expenses import KINDS
    loc = e.location or "shop"
    what = h(e.worker) if e.kind != "other" else h(e.category or "xarajat")
    t = (f"💸 <b>{KINDS.get(e.kind, e.kind)}</b> · {LOCS.get(loc, loc)} · {e.created_at:%d.%m %H:%M}\n"
         f"{what}: <b>{money(e.amount)} so'm</b>")
    if e.note:
        t += f"\n📝 {h(e.note)}"
    return t + f"\n👤 Kiritdi: {_who(e.user)}"


def product_msg(p, db) -> str:
    from sqlalchemy import select
    from app.models import StockMove
    mv = db.scalars(select(StockMove).where(StockMove.product_id == p.id).order_by(StockMove.id).limit(1)).first()
    u = "kg" if p.unit == "kg" else "dona"
    t = (f"🆕 <b>Yangi tovar qo'shildi: {h(p.name)}</b> (PLU {p.plu})\n"
         f"Sotish narxi: <b>{money(p.price)}</b> / {u} · tannarx {money(p.cost_price)}")
    if mv:
        loc = mv.location or "shop"
        t += f"\n📥 {LOCS.get(loc, loc)}ga keldi: {qty(mv.qty, p.unit)}"
        if mv.user:
            t += f"\n👤 Qo'shdi: {_who(mv.user)}"
    return t + "\n<i>Narxi to'g'rimi — tekshirib qo'ying.</i>"


def produce_msg(mv, db) -> str:
    """Tayyorlash: tayyor mahsulot (+) va shu ref bilan olingan xom ashyo (−)."""
    from sqlalchemy import select
    from app.models import StockMove
    p = mv.product
    ins = [x for x in db.scalars(select(StockMove).where(StockMove.ref == mv.ref, StockMove.qty < 0)) if x.ref]
    loc = mv.location or "shop"
    t = [f"🍖 <b>Tayyorlandi: {h(p.name)} +{qty(mv.qty, p.unit)}</b> · {LOCS.get(loc, loc)} · {mv.created_at:%d.%m %H:%M}"]
    t += [f"• {h(x.product.name)} — {qty(-x.qty, x.product.unit)} olindi" for x in ins]
    t.append(f"1 {'kg' if p.unit == 'kg' else 'dona'} tannarxi: {money(mv.cost_price)} · sotish narxi {money(p.price)}")
    if mv.user:
        t.append(f"👤 {_who(mv.user)}")
    return "\n".join(t)


def feed_once() -> int:
    from sqlalchemy import func, select
    from app.models import Expense, Product, Sale, StockMove
    st_ = _state()
    sent = 0
    with _db() as db:
        top_s = db.scalar(select(func.max(Sale.id))) or 0
        top_e = db.scalar(select(func.max(Expense.id))) or 0
        top_r = db.scalar(select(func.max(Sale.rev))) or 0
        top_p = db.scalar(select(func.max(Product.id))) or 0
        top_m = db.scalar(select(func.max(StockMove.id))) or 0
        if "feed_sale" not in st_:   # birinchi ishga tushish: eski sotuvlarni yubormaymiz
            _update_state(feed_sale=top_s, feed_exp=top_e, feed_rev=top_r, feed_prod=top_p, feed_mv=top_m)
            return 0
        if "feed_mv" not in st_:     # 1.3.10 dan yangilanganda
            st_["feed_mv"] = top_m
            _update_state(feed_mv=top_m)
        if "feed_prod" not in st_:   # 1.3.8 dan yangilanganda
            st_["feed_prod"] = top_p
            _update_state(feed_prod=top_p)
        chats_ = _feed_chats(db)
        new = list(db.scalars(select(Sale).where(Sale.id > st_["feed_sale"]).order_by(Sale.id).limit(500)))
        voids = list(db.scalars(select(Sale).where(Sale.id <= st_["feed_sale"], Sale.rev > st_.get("feed_rev", 0),
                                                   Sale.rev <= top_r, Sale.status == "void").order_by(Sale.id).limit(50)))
        exps = list(db.scalars(select(Expense).where(Expense.id > st_.get("feed_exp", 0)).order_by(Expense.id).limit(200)))
        prods = list(db.scalars(select(Product).where(Product.id > st_["feed_prod"]).order_by(Product.id).limit(50)))
        msgs = [product_msg(p, db) for p in prods]
        made = list(db.scalars(select(StockMove).where(StockMove.id > st_["feed_mv"], StockMove.id <= top_m,
                                                       StockMove.kind == "produce", StockMove.qty > 0).order_by(StockMove.id).limit(50)))
        msgs += [produce_msg(x, db) for x in made]
        if len(new) > FEED_BATCH:
            done = [x for x in new if x.status == "done"]
            by_loc = {}
            for x in done:
                by_loc.setdefault(x.location or "shop", []).append(x)
            t = [f"📥 <b>{len(new)} ta sotuv keldi</b> (kompyuter internetsiz ishlagan bo'lsa, bittada keladi)"]
            for loc, xs in by_loc.items():
                t.append(f"{LOCS.get(loc, loc)}: {len(xs)} ta chek, <b>{money(sum(x.total for x in xs))} so'm</b> "
                         f"(naqd {money(sum(x.paid_cash for x in xs))}, karta {money(sum(x.paid_card for x in xs))}, "
                         f"o'tkazma/boshqa {money(sum((x.paid_transfer or 0) + (x.paid_other or 0) for x in xs))}, "
                         f"qarz {money(sum(x.debt for x in xs))})")
            t.append(f"{new[0].created_at:%d.%m %H:%M} — {new[-1].created_at:%d.%m %H:%M}")
            msgs.append("\n".join(t))
            msgs += [sale_msg(x, db) for x in new[-3:]]
        else:
            msgs += [sale_msg(x, db) for x in new]
        for x in voids:
            msgs.append(f"❌ <b>Chek № {h(x.no or x.id)} bekor qilindi</b> · {LOCS.get(x.location or 'shop')} · "
                        f"{money(x.total)} so'm" + (f"\nSabab: {h(x.note)}" if x.note else ""))
        msgs += [expense_msg(e) for e in exps]
        for m in msgs:
            for c in chats_:
                send(c, m)
                sent += 1
        _update_state(feed_mv=max(top_m, st_["feed_mv"]),
                      feed_prod=prods[-1].id if prods else st_["feed_prod"],
                      feed_sale=new[-1].id if new else st_["feed_sale"],
                      feed_exp=exps[-1].id if exps else st_.get("feed_exp", 0),
                      feed_rev=max(top_r, st_.get("feed_rev", 0)))
    return sent


def feeder():
    while True:
        try:
            feed_once()
        except Exception as e:
            print("sotuv xabari:", repr(e))
        time.sleep(20)


def main():
    if not TOKEN:
        print("TELEGRAM_BOT_TOKEN berilmagan — bot ishga tushmadi.")
        while True:  # konteyner qayta-qayta o'chib yonmasligi uchun
            time.sleep(3600)
    while True:   # internet bo'lmasa — kutib qayta urinadi
        try:
            if WEBAPP.startswith("https://"):
                tg("setChatMenuButton", menu_button={"type": "web_app", "text": "Admin panel", "web_app": {"url": WEBAPP + "/tg"}})
            else:
                tg("setChatMenuButton", menu_button={"type": "commands"})
                print("WEBAPP_URL https emas — WebApp tugmasi o'chirilgan, bot chat orqali ishlaydi.")
            tg("setMyCommands", commands=[{"command": "start", "description": "Menyu"}])
            me = tg("getMe")["result"]
            break
        except urllib.error.HTTPError as e:
            if e.code == 401:
                print("TELEGRAM_BOT_TOKEN noto'g'ri (401)"); time.sleep(3600)
            else:
                print("Telegram:", e); time.sleep(10)
        except Exception as e:
            print("Telegram'ga ulanib bo'lmadi:", e); time.sleep(10)
    print(f"Bot ishlayapti: @{me['username']}  (API: {API_URL})")
    import threading
    threading.Thread(target=watchdog, name="watchdog", daemon=True).start()
    threading.Thread(target=feeder, name="feeder", daemon=True).start()
    offset = 0
    while True:
        try:
            res = tg("getUpdates", offset=offset, timeout=30, allowed_updates=["message", "callback_query"])
            for upd in res.get("result", []):
                offset = upd["update_id"] + 1
                try:
                    handle(upd)
                except Exception as e:
                    print("xato:", repr(e))
        except Exception as e:  # tarmoq uzilsa kutib qayta urinadi
            print("tarmoq:", e)
            time.sleep(5)


if __name__ == "__main__":
    main()
