"""Egasiga Telegram xabarlari — operatsiyalar jurnalidan (Event): sotuv, bekor qilish, qaytarish, qarz to'lovi,
kirim/chiqim, ko'chirish, ishlab chiqarish, yangi tovar, narx o'zgarishi, xarajat.

Kim yuboradi:
  * Do'kon kompyuteri (exe, APP_MODE=local) — o'zida bo'lgan ishlar haqida (src="pc") Telegramga O'ZI yuboradi.
    Bot tokenini serverdan sinxron orqali oladi. Internet yo'q bo'lsa — event navbatda qoladi (tg_at bo'sh),
    internet kelganda yuboriladi; har urinish va xato evenda yoziladi.
  * Server boti (bot.py) — faqat serverda bo'lgan ishlar haqida (WebApp, Telegram bot).
Shu tufayli bitta xabar ikki marta kelmaydi.
"""
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta

from ..config import APP_MODE

LOCS = {"sklad": "Sklad", "shop": "Do'kon"}
TG_API = os.environ.get("TELEGRAM_API", "https://api.telegram.org").rstrip("/")   # testlar uchun almashtiriladi
FEED_BATCH = 12   # bir martada shundan ko'p sotuv bo'lsa (internet yo'q edi) — bitta umumiy xabar

try:
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CTX = ssl.create_default_context()


def h(s) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def money(v) -> str:
    return f"{int(v):,}".replace(",", " ")


def qty(v, unit) -> str:
    v = float(v)
    if unit == "kg":
        return f"{v:.3f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"
    return f"{v:g} dona"


def _who(u) -> str:
    return h((u.full_name or u.username) if u else "—")


def _left(p, loc) -> str:
    if p is None:
        return ""
    v = p.wh_stock if loc == "sklad" else p.stock
    return f" <i>(qoldi {qty(v or 0, p.unit)})</i>"


# ---------------- xabar matnlari ----------------
def sale_msg(s, db) -> str:
    from ..models import Product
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


# ---------------- kimga ----------------
def chats(db) -> list[int]:
    """Egasi(lar) — botga egasi paroli bilan kirgan Telegram akkauntlar — va Sozlamalardagi qo'shimcha ID'lar."""
    from sqlalchemy import select
    from ..models import User
    from . import settings as stt
    if APP_MODE == "local":   # kompyuter: ro'yxatni server beradi (har 30 soniyada) — yangi CEO darrov qo'shiladi
        from . import sync as sync_service
        srv = sync_service.load().get("tg_chats")
        if isinstance(srv, list):
            return [int(x) for x in srv]
    cfg = stt.get_all(db)
    if cfg.get("bot_notify_sales") is False:
        return []
    out = [u.telegram_id for u in db.scalars(select(User).where(User.role == "admin", User.is_active,
                                                                User.telegram_id.is_not(None)))]
    for x in str(cfg.get("bot_notify_extra") or "").replace(";", ",").split(","):
        x = x.strip()
        if x.lstrip("-").isdigit() and int(x) not in out:
            out.append(int(x))
    return out


# ---------------- event -> xabar ----------------
KIND_ICON = {"stock.in": "📥", "stock.out": "🗑", "stock.adjust": "🧮", "stock.transfer": "🚚"}


def _d(e) -> dict:
    try:
        return json.loads(e.data or "{}")
    except ValueError:
        return {}


def _at(e) -> str:
    return f"{e.created_at:%d.%m %H:%M}"


def _by(d) -> str:
    u = d.get("user") or {}
    return f"\n👤 {h(u.get('name'))}" if u.get("name") else ""


def _pay_line(pay: dict) -> str:
    parts = [("💵 naqd", "cash"), ("💳 karta", "card"), ("🏦 o'tkazma", "transfer"), ("📱 boshqa", "other"), ("📒 qarz", "debt")]
    return " · ".join(f"{n} {money(pay[k])}" for n, k in parts if pay.get(k)) or "—"


def event_msg(e, db, shop: str = "") -> str | None:
    from sqlalchemy import select
    from ..models import Product, Sale
    d, loc = _d(e), LOCS.get(e.location or "shop", e.location)
    k = e.kind
    if k == "sale.created":
        s = db.scalar(select(Sale).where(Sale.uid == e.ref))
        if s is not None:
            t = sale_msg(s, db)
        else:
            t = (f"🧾 <b>Sotuv № {h(d.get('receipt_no'))}</b> · {loc} · {_at(e)}\n"
                 + "\n".join(f"• {h(x['name'])} — {qty(x['quantity'], x['unit'])} × {money(x['unit_price'])} = <b>{money(x['total'])}</b>"
                             for x in d.get("products", []))
                 + f"\n<b>Jami: {money(d.get('total_amount', 0))} so'm</b>\n{_pay_line(d.get('payment') or {})}")
        pay = d.get("payment") or {}
        st = {"paid": "✅ to'liq to'langan", "partial": "🟡 qisman qarzga", "debt": "🔴 to'liq qarzga"}.get(pay.get("status"), "")
        return (f"🏪 {h(shop)}\n" if shop else "") + t + (f"\n{st}" if st else "")
    if k == "sale.voided":
        return (f"❌ <b>Chek № {h(d.get('receipt_no'))} bekor qilindi</b> · {loc} · {_at(e)}\n"
                f"Summa: <b>{money(d.get('total_amount', 0))} so'm</b> ({_pay_line(d.get('payment') or {})})"
                + (f"\n🤝 {h(d['customer'])}" if d.get("customer") else "")
                + (f"\nSabab: {h(d['reason'])}" if d.get("reason") else "") + _by(d))
    if k == "sale.returned":
        r = d.get("refund") or {}
        lines = [f"↩️ <b>Mahsulot qaytarildi</b> · chek № {h(d.get('receipt_no'))} · {loc} · {_at(e)}"]
        lines += [f"• {h(x['name'])} — {qty(x['quantity'], x['unit'])} = {money(x['total'])}" for x in d.get("products", [])]
        lines.append(f"<b>Qaytgan summa: {money(d.get('total_amount', 0))} so'm</b>")
        how = [f"qarzdan ayirildi {money(d['debt_reduce'])}" if d.get("debt_reduce") else "",
               f"naqd qaytarildi {money(r['cash'])}" if r.get("cash") else "",
               f"kartaga qaytarildi {money(r['card'])}" if r.get("card") else ""]
        lines.append(" · ".join(x for x in how if x) or "—")
        if d.get("customer"):
            lines.append(f"🤝 {h(d['customer'])}")
        if d.get("reason"):
            lines.append(f"Sabab: {h(d['reason'])}")
        return "\n".join(lines) + _by(d)
    if k == "debt.paid":
        c = d.get("customer") or {}
        return (f"💰 <b>Qarz to'landi: {money(d.get('amount', 0))} so'm</b> · {loc} · {_at(e)}\n"
                f"🤝 {h(c.get('name'))}\n{_pay_line(d.get('payment') or {})}\n"
                f"Qarz: {money(d.get('debt_before', 0))} → <b>{money(d.get('debt_after', 0))}</b>" + _by(d))
    if k == "debt.payment_voided":
        return (f"⚠️ <b>Qarz to'lovi bekor qilindi</b> · {_at(e)}\n🤝 {h(d.get('customer'))} · {money(d.get('amount', 0))} so'm"
                + (f"\nSabab: {h(d['reason'])}" if d.get("reason") else "") + _by(d))
    if k in ("stock.in", "stock.out", "stock.adjust"):
        p = db.get(Product, d.get("product_id")) if d.get("product_id") else None
        name = {"stock.in": "Kirim", "stock.out": "Hisobdan chiqarildi", "stock.adjust": "Qoldiq tuzatildi"}[k]
        sign = "+" if k == "stock.in" or (k == "stock.adjust" and d.get("quantity", 0) > 0) else ("−" if k == "stock.out" else "")
        t = (f"{KIND_ICON[k]} <b>{name}: {h(d.get('name'))} {sign}{qty(abs(d.get('quantity', 0)), d.get('unit'))}</b> · {loc} · {_at(e)}"
             + (f"\nKelish narxi: {money(d['cost_price'])} · jami <b>{money(d.get('total_cost') or e.amount)} so'm</b>"
                + (f"\nSotish narxi: {money(d['price'])}" if d.get("price") else "")
                if k == "stock.in" and d.get("cost_price") else "")
             + (f" · yetkazuvchi: {h(d['supplier'])}" if d.get("supplier") else "")
             + (f"\n📝 {h(d['note'])}" if d.get("note") else "")
             + (f"\nQoldiq: {qty((p.wh_stock if e.location == 'sklad' else p.stock) or 0, p.unit)}" if p else ""))
        return t + _by(d)
    if k == "stock.transfer":
        return (f"🚚 <b>{h(d.get('name'))}: {LOCS.get(d.get('from'), d.get('from'))} → {LOCS.get(d.get('to'), d.get('to'))} "
                f"{qty(d.get('quantity', 0), d.get('unit'))}</b> · {_at(e)}"
                + (f"\nOlib ketdi: {h(d['receiver'])}" if d.get("receiver") else "") + _by(d))
    if k == "production.created":
        o = d.get("output") or {}
        t = [f"🍖 <b>Tayyorlandi № {h(d.get('no'))}: {h(o.get('name'))} +{qty(o.get('quantity', 0), o.get('unit'))}</b> · {loc} · {_at(e)}"]
        fr, to = d.get("from"), d.get("to")
        t += [f"• {h(x['name'])} — {qty(x['quantity'], x['unit'])} olindi" + (f" ({LOCS.get(fr, fr).lower()}dan)" if fr and to and fr != to else "")
              for x in d.get("inputs", [])]
        if fr and to and fr != to:
            t.append(f"📍 {LOCS.get(fr, fr)}dan olindi → tayyor mahsulot {LOCS.get(to, to).lower()}ga")
        t.append(f"1 {'kg' if o.get('unit') == 'kg' else 'dona'} tannarxi: {money(d.get('unit_cost', 0))} · sotish narxi {money(d.get('price', 0))}")
        return "\n".join(t) + _by(d)
    if k == "production.voided":
        return (f"↩️ <b>Tayyorlash № {h(d.get('no'))} bekor qilindi</b>: {h(d.get('output'))} · {_at(e)}"
                + (f"\nSabab: {h(d['reason'])}" if d.get("reason") else "") + _by(d))
    if k == "product.created":
        u = "kg" if d.get("unit") == "kg" else "dona"
        t = (f"🆕 <b>Yangi tovar qo'shildi: {h(d.get('name'))}</b> (PLU {d.get('plu')})" + (" · yarim tayyor" if d.get("semi") else "")
             + f"\nSotish narxi: <b>{money(d.get('price', 0))}</b> / {u} · tannarx {money(d.get('cost_price', 0))}"
             + (f"\n📥 {loc}ga keldi: {qty(d['initial_stock'], d.get('unit'))}" if d.get("initial_stock") else f"\n📍 {loc}"))
        return t + _by(d).replace("👤", "👤 Qo'shdi:") + "\n<i>Narxi to'g'rimi — tekshirib qo'ying.</i>"
    if k == "product.price_changed":
        u = "kg" if d.get("unit") == "kg" else "dona"
        return (f"🏷 <b>Narx o'zgardi: {h(d.get('name'))}</b> · {_at(e)}\n"
                f"{money(d.get('old_price', 0))} → <b>{money(d.get('new_price', 0))}</b> / {u}" + _by(d))
    if k == "expense.created":
        what = h(d.get("worker")) if d.get("kind") != "other" else h(d.get("category") or "xarajat")
        return (f"💸 <b>{h(d.get('kind_name'))}</b> · {loc} · {_at(e)}\n{what}: <b>{money(d.get('amount', 0))} so'm</b>"
                + (f"\n📝 {h(d['note'])}" if d.get("note") else "") + _by(d).replace("👤", "👤 Kiritdi:"))
    if k == "expense.deleted":
        return (f"🗑 <b>Xarajat o'chirildi</b>: {h(d.get('worker') or d.get('category'))} {money(d.get('amount', 0))} so'm · {_at(e)}"
                + _by(d))
    return None


# ---------------- nimani yuborish ----------------
MAX_TRIES = 30       # Telegram xatosi (internet emas) bo'lsa — shuncha urinishdan keyin to'xtatiladi
BATCH = 15           # navbatda shundan ko'p bo'lsa (internet uzoq yo'q edi) — umumiy xabar + oxirgi 3 ta sotuv


def pending(db, pc: bool, limit: int = 500):
    from sqlalchemy import select
    from ..models import Event
    own = Event.src == "pc" if pc else Event.src != "pc"
    return list(db.scalars(select(Event).where(own, Event.tg_at.is_(None), Event.tg_tries < MAX_TRIES)
                           .order_by(Event.id).limit(limit)))


def deliver(db, pc: bool, send) -> int:
    """Navbatdagi eventlarni Telegramga yuboradi. send(chat, text) — internet yo'q bo'lsa Offline ko'taradi.
    Yuborilgani tg_at bilan belgilanadi (qayta yuborilmaydi); xato bo'lsa tg_error/tg_tries yoziladi."""
    from collections import Counter
    from . import settings as stt
    evs = pending(db, pc)
    status["pending"] = len(evs)
    if not evs:
        return 0
    to = chats(db)
    now = datetime.now()
    if not to:   # sozlamada o'chirilgan yoki egasi botga hali kirmagan — navbat to'planib qolmasin
        for e in evs:
            e.tg_at, e.tg_error = now, "yuborilmadi: qabul qiluvchi yo'q yoki xabarlar o'chirilgan"
        db.commit()
        status["pending"] = 0
        return 0
    shop = stt.get_all(db).get("shop_name", "")
    plan: list[tuple[list, str]] = []
    if len(evs) > BATCH:
        cnt = Counter(e.kind for e in evs)
        sales = [e for e in evs if e.kind == "sale.created"]
        t = [f"📥 <b>{len(evs)} ta operatsiya</b> (internet yo'q edi — bittada yuborildi)",
             f"{_at(evs[0])} — {_at(evs[-1])}"]
        if sales:
            t.append(f"🧾 Sotuvlar: {len(sales)} ta, <b>{money(sum(e.amount for e in sales))} so'm</b>")
        from .events import KINDS
        t += [f"• {KINDS.get(k, k)}: {n}" for k, n in cnt.items() if k != "sale.created"]
        t.append("<i>Batafsil: dasturda «Operatsiyalar jurnali».</i>")
        tail = sales[-3:]
        plan.append(([e for e in evs if e not in tail], "\n".join(t)))
        plan += [([e], event_msg(e, db, shop)) for e in tail]
    else:
        plan = [([e], event_msg(e, db, shop)) for e in evs]
    n = 0
    for group, text in plan:
        try:
            if text:
                for c in to:
                    send(c, text)
                    n += 1
        except Offline as ex:
            for e in group:
                e.tg_error = str(ex)[:255]
            db.commit()
            raise
        except Exception as ex:   # matn/format xatosi — shu event uchun, boshqalarni to'xtatmaydi
            for e in group:
                e.tg_tries = (e.tg_tries or 0) + 1
                e.tg_error = repr(ex)[:255]
            db.commit()
            continue
        for e in group:
            e.tg_at, e.tg_error = datetime.now(), ""
            e.tg_tries = (e.tg_tries or 0) + 1
        db.commit()
    status["pending"] = len(pending(db, pc))
    return n


# ---------------- kompyuter (exe): Telegramga to'g'ridan-to'g'ri ----------------
class Offline(Exception):
    pass


def tg_send(token: str, chat: int, text: str):
    req = urllib.request.Request(f"{TG_API}/bot{token}/sendMessage",
                                 data=json.dumps({"chat_id": chat, "text": text[:4000], "parse_mode": "HTML",
                                                  "disable_web_page_preview": True}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20, context=SSL_CTX) as r:
            r.read()
    except urllib.error.HTTPError as e:
        if e.code == 429 or e.code >= 500:
            raise Offline(f"Telegram {e.code}")
        if e.code == 401:
            raise Offline("bot tokeni noto'g'ri")
        # 400/403: bu chat botni bloklagan yoki topilmadi — boshqalarga yuborishda davom etamiz
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise Offline(str(e))


_lock = threading.Lock()
_wake = threading.Event()
status = {"last_ok": None, "last_error": "", "pending": 0}


def run_once(send=None) -> int:
    """Kompyuterda: navbatdagi eventlarni Telegramga yuboradi. Internet yo'q bo'lsa — keyingi safar (navbat bazada)."""
    from ..db import SessionLocal
    from . import sync as sync_service
    with _lock:
        token = sync_service.load().get("tg_token") or ""
        if not token and send is None:
            db = SessionLocal()
            try:
                status.update(pending=len(pending(db, True)), last_error="bot tokeni hali serverdan olinmagan")
            finally:
                db.close()
            return 0
        send = send or (lambda c, m: tg_send(token, c, m))
        db = SessionLocal()
        try:
            n = deliver(db, True, send)
        except Offline as e:
            status["last_error"] = str(e)
            return 0
        finally:
            db.close()
        status.update(last_ok=datetime.now().isoformat(timespec="seconds"), last_error="")
        return n


def kick():
    _wake.set()


def _loop():
    time.sleep(5)
    while True:
        try:
            run_once()
        except Exception as e:
            status["last_error"] = repr(e)
        busy = status["pending"] > 0
        _wake.wait(60 if busy else 15)   # internet yo'q bo'lsa — daqiqada bir urinish
        _wake.clear()
        time.sleep(2)   # bir nechta amalni bitta yuborishga yig'amiz


_started = False


def start_background():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_loop, name="notify", daemon=True).start()
