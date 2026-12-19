"""Sinxronlash API.

  Server (APP_MODE=server):  POST /api/sync/push, GET /api/sync/pull  — kompyuter X-Sync-Key bilan chaqiradi.
  Kompyuter (APP_MODE=local): /api/sync/config, /api/sync/now        — admin panelidan.
"""
import gzip
import hmac
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import APP_MODE, SYNC_KEY, TELEGRAM_BOT_TOKEN, WEBAPP_URL
from ..db import get_db
from ..security import admin_only
from ..services import enroll, replica, sync

router = APIRouter(prefix="/api/sync", tags=["sync"])
MAX_BODY = 300 * 1024 * 1024


def _local():
    if APP_MODE != "local":
        raise HTTPException(404, "Faqat kompyuterdagi dasturda")


def _server(request: Request):
    if APP_MODE != "server":
        raise HTTPException(404, "Bu server sinxronlashni qabul qilmaydi (APP_MODE=server emas)")
    if not SYNC_KEY:
        raise HTTPException(503, "Serverda SYNC_KEY sozlanmagan")
    if not hmac.compare_digest(request.headers.get("X-Sync-Key", ""), SYNC_KEY):
        raise HTTPException(403, "Kalit noto'g'ri")
    _seen_device(request)


_dev_lock = __import__("threading").Lock()


def _devices_path():
    from ..config import DATA_DIR
    return DATA_DIR / "devices.json"


def devices() -> dict:
    try:
        return json.loads(_devices_path().read_text(encoding="utf-8"))
    except Exception:
        return {}


def _seen_device(request: Request, **extra):
    """Qaysi kompyuter (qurilma ID) qachon ulangani — CEO «Do'kon kompyuteri ulanganmi?» ni ko'rsin."""
    did = (request.headers.get("X-Device-Id") or "").strip()[:40] or "eski-versiya"
    from datetime import datetime
    with _dev_lock:
        d = devices()
        cur = d.get(did, {})
        cur.update(last_seen=datetime.now().isoformat(timespec="seconds"),
                   ip=request.headers.get("X-Real-IP") or (request.client.host if request.client else ""),
                   version=(request.headers.get("X-App-Version") or cur.get("version") or "")[:20],
                   first_seen=cur.get("first_seen") or datetime.now().isoformat(timespec="seconds"), **extra)
        d[did] = cur
        tmp = _devices_path().with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_devices_path())


# ---------------- kompyuter ----------------
# Sinxron sozlamasi — xizmat (o'rnatuvchi) uchun. Kalit saqlangan bo'lsa, ko'rish va o'zgartirish
# uchun o'sha kalitni bilish kerak: do'kon admini ham uni ko'ra olmaydi va server manzilini almashtira olmaydi.
def _check_key(given: str):
    c = sync.load()
    if c["key"] and not hmac.compare_digest((given or "").strip().encode(), c["key"].encode()):
        time.sleep(1)  # taxmin qilib topishni sekinlashtiradi
        raise HTTPException(403, "Xizmat kaliti noto'g'ri")


@router.get("/config")
def get_config(_=Depends(admin_only)):
    _local()
    p = sync.public()
    if p["has_key"]:
        return {"locked": True, "has_key": True, "default_url": p["default_url"]}
    return p


class UnlockIn(BaseModel):
    current_key: str = ""


@router.post("/config/unlock")
def unlock(data: UnlockIn, _=Depends(admin_only)):
    _local()
    _check_key(data.current_key)
    return sync.public()


class SyncIn(BaseModel):
    url: str = ""
    key: str = ""
    interval_minutes: int = 20
    current_key: str = ""


@router.put("/config")
def put_config(data: SyncIn, _=Depends(admin_only)):
    _local()
    _check_key(data.current_key)
    try:
        return sync.public(sync.update(data.url, data.key, data.interval_minutes))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/now")
def now(_=Depends(admin_only)):
    _local()
    return sync.sync_now()


# ---------------- server ----------------
@router.post("/push")
async def push(request: Request, db: Session = Depends(get_db)):
    _server(request)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_BODY:
            raise HTTPException(413, "Juda katta")
    try:
        raw = gzip.decompress(bytes(body)) if request.headers.get("Content-Encoding") == "gzip" else bytes(body)
        payload = json.loads(raw)
    except (OSError, ValueError):
        raise HTTPException(400, "Ma'lumot buzilgan")
    def _do():   # og'ir ish — alohida oqimda (server boshqa so'rovlarga javob berishda davom etadi)
        from ..db import WRITE_LOCK
        with WRITE_LOCK:
            before = replica.current_rev(db.connection())
            stats = replica.apply(db, payload, local=False)
            after = replica.current_rev(db.connection())
            replica.mark_seen(db)
        # before..after — faqat shu push natijasi: kompyuter uni qaytadan yuklab olmasligi uchun
        return {"ok": True, "rev_before": before, "rev_after": after, **stats}
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_do)


@router.get("/pull")
def pull(request: Request, since: int = 0, db: Session = Depends(get_db)):
    _server(request)
    out = replica.export(db, since)
    if WEBAPP_URL:  # serverning joriy ochiq manzili — domen almashsa kompyuter o'zi yangisiga o'tadi
        out["server_url"] = WEBAPP_URL
    if TELEGRAM_BOT_TOKEN:  # kompyuter egasiga xabarni Telegramga o'zi yuboradi (faqat sinxron kaliti bilan beriladi)
        out["tg_token"] = TELEGRAM_BOT_TOKEN
    from ..services import license as lic
    out["license"] = lic.public(lic.server_state())   # exe'dan foydalanish huquqi
    from ..services import notify
    out["tg_chats"] = notify.chats(db)                  # Telegram xabarlari kimga (server — asosiy manba)
    data = json.dumps(out, ensure_ascii=False).encode()
    replica.mark_seen(db)
    if "gzip" in request.headers.get("Accept-Encoding", "") and len(data) > 1024:
        return Response(gzip.compress(data), media_type="application/json", headers={"Content-Encoding": "gzip"})
    return Response(data, media_type="application/json")


class EnrollIn(BaseModel):
    code: str


@router.get("/license")
def license_for_pc(request: Request, db: Session = Depends(get_db)):
    """Kompyuter har 30 soniyada so'raydi: dasturdan foydalanishga ruxsat bormi va Telegram xabarlari kimga
    (egasi botga kirsa yoki WebApp'da ID qo'shilsa — exe darhol bilsin, sinxronni kutmasin)."""
    _server(request)
    from ..services import license as lic
    from ..services import notify
    return {**lic.public(lic.server_state()), "chats": notify.chats(db)}


@router.post("/enroll")
def enroll_pc(data: EnrollIn):
    """Do'kon kompyuteri bir martalik kodni beradi — server bir marta kalitni qaytaradi, kod o'ladi."""
    if APP_MODE != "server" or not SYNC_KEY:
        raise HTTPException(404, "Bu server sinxronlashni qabul qilmaydi")
    if not enroll.redeem(data.code):
        time.sleep(1)
        raise HTTPException(410, "Ulanish kodi noto'g'ri, muddati o'tgan yoki allaqachon ishlatilgan")
    return {"key": SYNC_KEY, "url": WEBAPP_URL}



@router.post("/reconcile")
async def reconcile(request: Request, db: Session = Depends(get_db)):
    """Solishtirish: kompyuter so'nggi kunlardagi yozuvlarining uid'larini yuboradi — server qaysilari
    o'zida yo'qligini qaytaradi; kompyuter ularni qayta yuboradi (hech narsa yo'qolib qolmasin)."""
    _server(request)
    raw = await request.body()
    try:
        raw = gzip.decompress(raw) if request.headers.get("Content-Encoding") == "gzip" else raw
        payload = json.loads(raw)
    except (OSError, ValueError):
        raise HTTPException(400, "Ma'lumot buzilgan")
    from sqlalchemy import select
    missing, checked = {}, 0
    for tbl, uids in (payload.get("tables") or {}).items():
        m = replica.BY_TABLE.get(tbl)
        if m is None or not isinstance(uids, list):
            continue
        uids = [str(u) for u in uids][:20000]
        have = set()
        for i in range(0, len(uids), 500):
            have |= set(db.scalars(select(m.uid).where(m.uid.in_(uids[i:i + 500]))))
        checked += len(uids)
        lost = [u for u in uids if u not in have]
        if lost:
            missing[tbl] = lost
    _seen_device(request, reconciled_at=__import__("datetime").datetime.now().isoformat(timespec="seconds"),
                 reconcile_missing=sum(len(v) for v in missing.values()))
    return {"checked": checked, "missing": missing}


@router.get("/devices")
def list_devices(_=Depends(admin_only)):
    """CEO uchun: qaysi kompyuterlar qachon oxirgi marta server bilan bog'langan."""
    if APP_MODE != "server":
        c = sync.load()
        return {"items": [], "self": {"device_id": c.get("device_id"), "last_ok": c.get("last_ok"),
                                      "last_error": c.get("last_error")}}
    items = [{"device_id": k, **v} for k, v in devices().items()]
    items.sort(key=lambda x: x.get("last_seen") or "", reverse=True)
    return {"items": items}
