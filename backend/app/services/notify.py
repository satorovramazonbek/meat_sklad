"""Egasiga Telegram xabarlari: har bir sotuv, bekor qilish, xarajat, yangi tovar, ishlab chiqarish.

Kim yuboradi:
  * Do'kon kompyuteri (exe, APP_MODE=local) — o'zida bo'lgan ishlar haqida (src="pc") Telegramga O'ZI yuboradi.
    Bot tokenini serverdan sinxron orqali oladi. Internet yo'q bo'lsa — navbatda turadi, internet kelganda yuboriladi.
  * Server boti (bot.py) — faqat serverda bo'lgan ishlar (WebApp, Telegram) va eski exe'lardan kelganlar haqida.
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


def void_msg(s) -> str:
    return (f"❌ <b>Chek № {h(s.no or s.id)} bekor qilindi</b> · {LOCS.get(s.location or 'shop')} · "
            f"{money(s.total)} so'm" + (f"\nSabab: {h(s.note)}" if s.note else ""))


def batch_msg(new) -> str:
    done = [x for x in new if x.status == "done"]
    by_loc = {}
    for x in done:
        by_loc.setdefault(x.location or "shop", []).append(x)
    t = [f"📥 <b>{len(new)} ta sotuv</b> (internet yo'q edi — bittada yuborildi)"]
    for loc, xs in by_loc.items():
        t.append(f"{LOCS.get(loc, loc)}: {len(xs)} ta chek, <b>{money(sum(x.total for x in xs))} so'm</b> "
                 f"(naqd {money(sum(x.paid_cash for x in xs))}, karta {money(sum(x.paid_card for x in xs))}, "
                 f"o'tkazma/boshqa {money(sum((x.paid_transfer or 0) + (x.paid_other or 0) for x in xs))}, "
                 f"qarz {money(sum(x.debt for x in xs))})")
    t.append(f"{new[0].created_at:%d.%m %H:%M} — {new[-1].created_at:%d.%m %H:%M}")
    return "\n".join(t)


def expense_msg(e) -> str:
    from ..routers.expenses import KINDS
    loc = e.location or "shop"
    what = h(e.worker) if e.kind != "other" else h(e.category or "xarajat")
    t = (f"💸 <b>{KINDS.get(e.kind, e.kind)}</b> · {LOCS.get(loc, loc)} · {e.created_at:%d.%m %H:%M}\n"
         f"{what}: <b>{money(e.amount)} so'm</b>")
    if e.note:
        t += f"\n📝 {h(e.note)}"
    return t + f"\n👤 Kiritdi: {_who(e.user)}"


def product_msg(p, db) -> str:
    from sqlalchemy import select
    from ..models import StockMove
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
    from ..models import StockMove
    p = mv.product
    ins = [x for x in db.scalars(select(StockMove).where(StockMove.ref == mv.ref, StockMove.qty < 0)) if x.ref]
    loc = mv.location or "shop"
    t = [f"🍖 <b>Tayyorlandi: {h(p.name)} +{qty(mv.qty, p.unit)}</b> · {LOCS.get(loc, loc)} · {mv.created_at:%d.%m %H:%M}"]
    t += [f"• {h(x.product.name)} — {qty(-x.qty, x.product.unit)} olindi" for x in ins]
    t.append(f"1 {'kg' if p.unit == 'kg' else 'dona'} tannarxi: {money(mv.cost_price)} · sotish narxi {money(p.price)}")
    if mv.user:
        t.append(f"👤 {_who(mv.user)}")
    return "\n".join(t)


# ---------------- kimga ----------------
def chats(db) -> list[int]:
    """Egasi(lar) — botga egasi paroli bilan kirgan Telegram akkauntlar — va Sozlamalardagi qo'shimcha ID'lar."""
    from sqlalchemy import select
    from ..models import User
    from . import settings as stt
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


# ---------------- nimani yuborish ----------------
def collect(db, st: dict, pc: bool) -> tuple[list[str], dict]:
    """st holatidan keyin bo'lgan ishlar uchun xabarlar va yangi holat.
    pc=True — faqat shu kompyuterda bo'lganlar (src='pc'); pc=False — qolgan hammasi (server)."""
    from sqlalchemy import func, select
    from ..models import Expense, Product, Sale, StockMove
    own = (lambda m: m.src == "pc") if pc else (lambda m: m.src != "pc")
    top = {"sale": db.scalar(select(func.max(Sale.id))) or 0, "exp": db.scalar(select(func.max(Expense.id))) or 0,
           "prod": db.scalar(select(func.max(Product.id))) or 0, "mv": db.scalar(select(func.max(StockMove.id))) or 0}
    # bekor qilish boshqa joyda bo'lib, sinxron bilan kechroq kelishi mumkin — vaqt emas, yuborilganlar ro'yxati bo'yicha
    recent = list(db.scalars(select(Sale).where(Sale.status == "void", Sale.voided_at >= datetime.now() - timedelta(days=3),
                                                own(Sale)).order_by(Sale.voided_at)))
    if "sale" not in st:   # birinchi ishga tushish: eski yozuvlar haqida yozmaymiz
        return [], {**top, "voided": [x.id for x in recent]}
    new = list(db.scalars(select(Sale).where(Sale.id > st["sale"], Sale.id <= top["sale"], own(Sale)).order_by(Sale.id).limit(500)))
    seen = set(st.get("voided", []))
    voids = [x for x in recent if x.id not in seen and x.id <= st["sale"]][:50]
    exps = list(db.scalars(select(Expense).where(Expense.id > st["exp"], Expense.id <= top["exp"], own(Expense)).order_by(Expense.id).limit(200)))
    prods = list(db.scalars(select(Product).where(Product.id > st["prod"], Product.id <= top["prod"], own(Product)).order_by(Product.id).limit(50)))
    made = list(db.scalars(select(StockMove).where(StockMove.id > st["mv"], StockMove.id <= top["mv"], StockMove.kind == "produce",
                                                   StockMove.qty > 0, own(StockMove)).order_by(StockMove.id).limit(50)))
    msgs = [product_msg(p, db) for p in prods] + [produce_msg(x, db) for x in made]
    if len(new) > FEED_BATCH:
        msgs.append(batch_msg(new))
        msgs += [sale_msg(x, db) for x in new[-3:]]
    else:
        msgs += [sale_msg(x, db) for x in new]
    msgs += [void_msg(x) for x in voids]
    msgs += [expense_msg(e) for e in exps]
    # yangi sotuv bo'lib, o'sha zahoti bekor qilingani ham shu ro'yxatga (alohida xabar shart emas — sotuv xabarida bor)
    keep = {x.id for x in recent}
    nxt = {**top, "voided": sorted((seen & keep) | {x.id for x in voids} | {x.id for x in new if x.status == "void"})}
    return msgs, nxt


# ---------------- kompyuter (exe): Telegramga to'g'ridan-to'g'ri ----------------
def _state_path():
    from ..config import DATA_DIR
    return DATA_DIR / "notify_state.json"


def _load_state() -> dict:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(s: dict):
    p = _state_path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(s), encoding="utf-8")
    tmp.replace(p)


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
    """Kompyuterda: yangi ishlar haqida Telegramga yuboradi. Internet yo'q bo'lsa — keyingi safar (navbat saqlanadi)."""
    from ..db import SessionLocal
    from . import sync as sync_service
    with _lock:
        token = sync_service.load().get("tg_token") or ""
        st = _load_state()
        db = SessionLocal()
        try:
            msgs, nxt = collect(db, st, pc=True)
            to = chats(db)
        finally:
            db.close()
        if not st:
            _save_state(nxt)
            return 0
        if not msgs or not to:
            _save_state(nxt)
            status["pending"] = 0
            return 0
        if not token and send is None:
            status.update(pending=len(msgs), last_error="bot tokeni hali serverdan olinmagan")
            return 0   # holat saqlanmaydi — token kelganda yuboriladi
        send = send or (lambda c, m: tg_send(token, c, m))
        n = 0
        try:
            for m in msgs:
                for c in to:
                    send(c, m)
                    n += 1
        except Offline as e:
            status.update(pending=len(msgs), last_error=str(e))
            return n   # holat o'zgarmaydi — internet kelganda hammasi yuboriladi
        _save_state(nxt)
        status.update(last_ok=datetime.now().isoformat(timespec="seconds"), last_error="", pending=0)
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
