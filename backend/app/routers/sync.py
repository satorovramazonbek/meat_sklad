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
    data = json.dumps(out, ensure_ascii=False).encode()
    replica.mark_seen(db)
    if "gzip" in request.headers.get("Accept-Encoding", "") and len(data) > 1024:
        return Response(gzip.compress(data), media_type="application/json", headers={"Content-Encoding": "gzip"})
    return Response(data, media_type="application/json")


class EnrollIn(BaseModel):
    code: str


@router.post("/enroll")
def enroll_pc(data: EnrollIn):
    """Do'kon kompyuteri bir martalik kodni beradi — server bir marta kalitni qaytaradi, kod o'ladi."""
    if APP_MODE != "server" or not SYNC_KEY:
        raise HTTPException(404, "Bu server sinxronlashni qabul qilmaydi")
    if not enroll.redeem(data.code):
        time.sleep(1)
        raise HTTPException(410, "Ulanish kodi noto'g'ri, muddati o'tgan yoki allaqachon ishlatilgan")
    return {"key": SYNC_KEY, "url": WEBAPP_URL}

