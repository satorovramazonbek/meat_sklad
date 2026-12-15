"""Sinxronlash API.

  Server (APP_MODE=server):  POST /api/sync/push, GET /api/sync/pull  — kompyuter X-Sync-Key bilan chaqiradi.
  Kompyuter (APP_MODE=local): /api/sync/config, /api/sync/now        — admin panelidan.
"""
import gzip
import hmac
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import APP_MODE, SYNC_KEY
from ..db import get_db
from ..security import admin_only
from ..services import replica, sync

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
@router.get("/config")
def get_config(_=Depends(admin_only)):
    _local()
    return sync.public()


class SyncIn(BaseModel):
    url: str = ""
    key: str = ""
    interval_minutes: int = 20


@router.put("/config")
def put_config(data: SyncIn, _=Depends(admin_only)):
    _local()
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
    before = replica.current_rev(db.connection())
    stats = replica.apply(db, payload, local=False)
    after = replica.current_rev(db.connection())
    replica.mark_seen(db)
    # before..after — faqat shu push natijasi: kompyuter uni qaytadan yuklab olmasligi uchun
    return {"ok": True, "rev_before": before, "rev_after": after, **stats}


@router.get("/pull")
def pull(request: Request, since: int = 0, db: Session = Depends(get_db)):
    _server(request)
    data = json.dumps(replica.export(db, since), ensure_ascii=False).encode()
    replica.mark_seen(db)
    if "gzip" in request.headers.get("Accept-Encoding", "") and len(data) > 1024:
        return Response(gzip.compress(data), media_type="application/json", headers={"Content-Encoding": "gzip"})
    return Response(data, media_type="application/json")
