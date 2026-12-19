"""Kompyuter (local) tomoni: server bilan ikki tomonlama sinxronlash, belgilangan oraliqda (standart 20 daqiqa).

Sozlamalar DATA_DIR/sync.json da (bazada emas — kalit boshqa tomonga ketmasin).
Bir sikl: 1) o'zgarishlarni yuborish (push)  2) serverdagi o'zgarishlarni olish (pull).
"""
import gzip
import os
import json
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

from ..config import DATA_DIR

CONF = DATA_DIR / "sync.json"
# Server manzili (hozircha). Domen almashsa — shu yerda va xizmat oynasida o'zgartiriladi.
DEFAULT_URL = os.getenv("SYNC_DEFAULT_URL", "https://sklad.ramazonbek.uz")
INTERVALS = [0, 5, 10, 20, 30, 60, 120]   # daqiqa; 0 = faqat qo'lda
DEFAULT = {"url": "", "key": "", "interval_minutes": 20, "last_ok": None, "last_attempt": None,
           "last_error": "", "last_push_rev": 0, "last_pull_rev": 0, "last_stats": {}}
_lock = threading.Lock()
_started = False


def _preset_path():
    import sys
    if os.environ.get("SYNC_PRESET"):          # sinov uchun (exe'da — o'rnatuvchi qo'ygan fayl exe yonida)
        return Path(os.environ["SYNC_PRESET"])
    return Path(sys.executable).parent / "sync_preset.json" if getattr(sys, "frozen", False) else None


def enroll_from_preset() -> bool:
    """O'rnatuvchidagi bir martalik kod (exe yonidagi sync_preset.json): serverdan kalitni oladi, keyin faylni o'chiradi.
    Kod serverda bir marta ishlaydi — fayl yoki o'rnatuvchi nusxalansa ham, kalit qayta olinmaydi."""
    p = _preset_path()
    if not p or not p.exists():
        return False
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    url, code = str(d.get("url") or DEFAULT_URL).strip().rstrip("/"), str(d.get("code") or "").strip()
    if not code:
        p.unlink(missing_ok=True)
        return False
    # eski o'rnatishda kalit qolgan bo'lsa ham kodni ishlatamiz: kalit eskirgan/noto'g'ri bo'lishi mumkin —
    # «ulangan» o'rnatuvchi o'rnatilgan bo'lsa, kompyuter albatta shu serverga qayta ulansin (ma'lumot o'zgarmaydi)
    req = urllib.request.Request(url + "/api/sync/enroll", data=json.dumps({"code": code}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            got = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        if e.code in (403, 404, 410):   # kod o'lik — boshqa urinish foydasiz
            p.unlink(missing_ok=True)
        return False
    except Exception:
        return False                    # internet yo'q — keyinroq yana urinadi
    if not got.get("key"):
        return False
    update(url=(got.get("url") or url), key=got["key"])
    p.unlink(missing_ok=True)
    return True


def load() -> dict:
    try:
        c = {**DEFAULT, **json.loads(CONF.read_text(encoding="utf-8"))}
    except Exception:
        c = dict(DEFAULT)
    if c.get("interval_minutes") not in INTERVALS:
        c["interval_minutes"] = 20
    if not c.get("device_id"):   # har bir kompyuterning o'z ID'si (bir marta yaratiladi)
        import uuid
        c["device_id"] = "pc-" + uuid.uuid4().hex[:12]
        try:
            _save(c)
        except OSError:
            pass
    return c


def _save(c: dict):
    tmp = CONF.with_suffix(".tmp")
    tmp.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(CONF)


def set_chats(chats) -> None:
    """Serverdan kelgan Telegram qabul qiluvchilar ro'yxati (ruxsat tekshiruvi bilan har 30 soniyada)."""
    if not isinstance(chats, list):
        return
    with _lock:
        c = load()
        new = [int(x) for x in chats]
        if c.get("tg_chats") != new:
            c["tg_chats"] = new
            _save(c)


def update(url=None, key=None, interval_minutes=None) -> dict:
    with _lock:
        c = load()
        if url is not None:
            url = url.strip().rstrip("/")
            if url and not url.startswith(("http://", "https://")):
                url = "https://" + url
            if url != c["url"]:
                c["last_push_rev"], c["last_pull_rev"] = 0, 0   # yangi server — hammasi qaytadan
            c["url"] = url
        if key is not None and key.strip():
            c["key"] = key.strip()
        if interval_minutes is not None:
            if int(interval_minutes) not in INTERVALS:
                raise ValueError("Oraliq noto'g'ri")
            c["interval_minutes"] = int(interval_minutes)
        _save(c)
        return c


def public(c: dict | None = None) -> dict:
    c = c or load()
    nxt = None
    if c["interval_minutes"] and c["url"] and c["key"]:
        base = c["last_ok"] or c["last_attempt"]
        nxt = (datetime.fromisoformat(base) + timedelta(minutes=c["interval_minutes"])).isoformat(timespec="seconds") \
            if base else datetime.now().isoformat(timespec="seconds")
    return {"url": c["url"], "default_url": DEFAULT_URL, "has_key": bool(c["key"]), "interval_minutes": c["interval_minutes"],
            "intervals": INTERVALS, "last_ok": c["last_ok"], "last_attempt": c["last_attempt"],
            "last_error": c["last_error"], "last_stats": c.get("last_stats") or {}, "next": nxt,
            "url_note": c.get("url_note", ""), "telegram": _tg_status(c)}


def _tg_status(c: dict) -> dict:
    from . import notify
    return {"has_token": bool(c.get("tg_token")), **notify.status}


def _request(c: dict, method: str, path: str, body: dict | None = None) -> dict:
    data = gzip.compress(json.dumps(body, ensure_ascii=False).encode()) if body is not None else None
    from ..version import VERSION
    headers = {"X-Sync-Key": c["key"], "Accept-Encoding": "gzip", "X-Device-Id": c.get("device_id", ""),
               "X-App-Version": VERSION}
    if data is not None:
        headers.update({"Content-Type": "application/json", "Content-Encoding": "gzip"})
    req = urllib.request.Request(c["url"] + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                raw = gzip.decompress(raw)
            return json.loads(raw or b"{}")
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        try:
            detail = json.loads(detail).get("detail", detail)
        except ValueError:
            pass
        raise RuntimeError(f"Server rad etdi ({e.code}): {detail}")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Serverga ulanib bo'lmadi: {e.reason}")


def sync_now() -> dict:
    """Bir to'liq sikl. Natija sync.json ga yoziladi."""
    from ..db import SessionLocal
    from . import replica
    with _lock:
        c = load()
        c["last_attempt"] = datetime.now().isoformat(timespec="seconds")
        try:
            if not c["url"] or not c["key"]:
                raise RuntimeError("Server manzili va kalitini kiriting")
            # 1) yuborish
            db = SessionLocal()
            try:
                upto = replica.current_rev(db.connection())
                out = replica.export(db, c["last_push_rev"], upto)
            finally:
                db.close()
            sent = sum(len(v) for v in out["tables"].values()) + len(out["tombstones"])
            if sent:
                r = _request(c, "POST", "/api/sync/push", out)
                # serverda bu push'dan oldin boshqa o'zgarish bo'lmagan bo'lsa — o'zimiznikini qayta olmaymiz
                clean = not (r.get("skipped") or r.get("merged") or r.get("conflicts"))
                if clean and r.get("rev_before") == c["last_pull_rev"] and r.get("rev_after"):
                    c["last_pull_rev"] = int(r["rev_after"])
            c["last_push_rev"] = upto
            _save(c)
            # 2) olish
            got = _request(c, "GET", f"/api/sync/pull?since={int(c['last_pull_rev'])}")
            received = sum(len(v) for v in got.get("tables", {}).values()) + len(got.get("tombstones", []))
            stats = {}
            if received:
                db = SessionLocal()
                try:
                    stats = replica.apply(db, got, local=True)
                finally:
                    db.close()
            c["last_pull_rev"] = int(got.get("rev") or c["last_pull_rev"])
            _adopt_url(c, got.get("server_url"))
            if "license" in got:
                from . import license as lic
                lic.apply_remote(got["license"])
            if isinstance(got.get("tg_chats"), list):
                c["tg_chats"] = [int(x) for x in got["tg_chats"]]
            if got.get("tg_token") and got["tg_token"] != c.get("tg_token"):
                c["tg_token"] = got["tg_token"]   # Telegram xabarlarini kompyuter o'zi yuboradi (notify.py)
            c["last_ok"], c["last_error"] = c["last_attempt"], ""
            try:
                _reconcile(c)
            except Exception as e:   # solishtirish xatosi sinxronni buzmasin
                c["reconcile_error"] = str(e)[:200]
            c["last_stats"] = {"sent": sent, "received": received, "conflicts": stats.get("conflicts", [])[:20]}
        except Exception as e:
            c["last_error"] = str(e)
        _save(c)
        return public(c)


RECONCILE_EVERY = timedelta(hours=1)
RECONCILE_DAYS = 14


def _reconcile(c: dict, force: bool = False) -> dict:
    """Server bilan solishtirish: so'nggi kunlardagi yozuvlarning uid'lari serverda bormi? Yo'qlarini qayta yuborish
    navbatiga qo'yadi (rev oshiriladi — keyingi sinxronda ketadi). Soatiga bir marta."""
    from sqlalchemy import select, update
    from ..db import SessionLocal
    from ..models import DebtPayment, Event, Expense, Product, Production, ReturnItem, Sale, SaleItem, SaleReturn, StockMove
    from . import replica
    last = c.get("reconciled_at")
    if not force and last and datetime.now() - datetime.fromisoformat(last) < RECONCILE_EVERY:
        return {}
    since = datetime.now() - timedelta(days=RECONCILE_DAYS)
    models = [Sale, SaleReturn, DebtPayment, Expense, StockMove, Production, Event]
    db = SessionLocal()
    try:
        tables = {m.__tablename__: list(db.scalars(select(m.uid).where(m.created_at >= since))) for m in models}
        tables["products"] = list(db.scalars(select(Product.uid)))
        # chek qatorlari ham (chek qaytsa-yu qatorlari qaytmasa — tannarx va mahsulot statistikasi noto'g'ri bo'ladi)
        tables["sale_items"] = list(db.scalars(select(SaleItem.uid).join(Sale, Sale.id == SaleItem.sale_id)
                                               .where(Sale.created_at >= since)))
        tables["return_items"] = list(db.scalars(select(ReturnItem.uid).join(SaleReturn, SaleReturn.id == ReturnItem.return_id)
                                                 .where(SaleReturn.created_at >= since)))
        r = _request(c, "POST", "/api/sync/reconcile", {"tables": tables})
        missing = r.get("missing") or {}
        n = 0
        if missing:
            rev = replica.next_rev(db.connection())
            for tbl, uids in missing.items():
                m = replica.BY_TABLE.get(tbl)
                if m is None:
                    continue
                for i in range(0, len(uids), 500):
                    n += db.execute(update(m).where(m.uid.in_(uids[i:i + 500])).values(rev=rev)).rowcount
            db.commit()
        c["reconciled_at"] = datetime.now().isoformat(timespec="seconds")
        c["reconcile"] = {"checked": r.get("checked", 0), "resent": n}
        if n:
            kick()
        return c["reconcile"]
    finally:
        db.close()


def _adopt_url(c: dict, new: str | None):
    """Server o'z manzilini aytdi (WEBAPP_URL). Boshqacha bo'lsa — yangi manzil o'sha serverga
    (shu kalit bilan) javob berishini tekshirib, unga o'tamiz. Ma'lumot holati (rev) o'zgarmaydi: server o'sha."""
    new = (new or "").strip().rstrip("/")
    if not new or new == c["url"]:
        return
    if not (new.startswith("https://") or (new.startswith("http://") and c["url"].startswith("http://"))):
        return  # https'dan http'ga tushmaymiz
    try:
        _request({**c, "url": new}, "GET", "/api/sync/pull?since=999999999999")
    except Exception:
        return  # yangi manzil hali ishlamayapti — eskisida qolamiz, keyingi sinxronda yana urinamiz
    c["url_note"] = f"Server manzili yangilandi: {c['url']} → {new} ({datetime.now():%d.%m.%Y %H:%M})"
    c["url"] = new


def _due(c: dict) -> bool:
    if not c["interval_minutes"] or not c["url"] or not c["key"]:
        return False
    if not c["last_attempt"]:
        return True
    last = datetime.fromisoformat(c["last_attempt"])
    wait = timedelta(minutes=min(5, c["interval_minutes"])) if c["last_error"] else timedelta(minutes=c["interval_minutes"])
    return datetime.now() - last >= wait


_wake = threading.Event()
_kicked = {"at": 0.0}


def kick():
    """Amal bo'ldi — bir necha soniyada serverga yuborish (CEO qoldiq va sotuvni jonli ko'radi).
    Internet bo'lmasa — oddiy jadval bo'yicha keyinroq yuboriladi."""
    _kicked["at"] = time.time()
    _wake.set()
    from . import notify
    notify.kick()   # Telegram xabari — sinxronni kutmasdan, darhol


KICK_BATCH = 5   # amaldan keyin shuncha soniya kutib yuboriladi (kassada ketma-ket urilgan cheklar bitta so'rovda)


def _kick_due(c: dict) -> bool:
    if not _kicked["at"] or not c["interval_minutes"] or not c["url"] or not c["key"]:
        return False
    if time.time() - _kicked["at"] < KICK_BATCH:   # ketma-ket amallarni bitta yuborishga yig'amiz
        return False
    if c["last_error"] and c["last_attempt"]:  # internet yo'q — har sotuvda qayta urinmaymiz
        return datetime.now() - datetime.fromisoformat(c["last_attempt"]) >= timedelta(minutes=2)
    return True


def _loop():
    time.sleep(2)
    try:   # dastur ochilishi bilan foydalanish huquqini tekshiramiz
        from . import license as lic
        lic.check_now()
    except Exception:
        pass
    time.sleep(13)
    while True:
        try:
            enroll_from_preset()
        except Exception:
            pass
        try:
            from . import license as lic
            lic.maybe_check()          # foydalanish huquqi — internet bo'lsa har daqiqada
        except Exception:
            pass
        try:
            c = load()
            if _due(c) or _kick_due(c):
                _kicked["at"] = 0.0
                sync_now()
        except Exception:
            pass
        from . import license as _lic
        _wake.wait(min(30, _lic.CHECK_EVERY) if not _kicked["at"] else KICK_BATCH + 1)
        _wake.clear()


def start_background():
    global _started
    if not _started:
        _started = True
        threading.Thread(target=_loop, name="sync", daemon=True).start()
