"""Operatsiyalar jurnali (CEO uchun): har bir biznes amali, serverga yuborilganmi, Telegramga ketganmi."""
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import get_db
from ..models import Event, User
from ..security import admin_only
from ..services.events import KINDS
from .common import loc_check, period

router = APIRouter(prefix="/api/events", tags=["events"])


def _sync_state():
    if APP_MODE != "local":
        return None
    from ..services import sync
    return sync.load()


def event_out(e: Event, sc: dict | None, full: bool = False) -> dict:
    d = {"id": e.id, "uid": e.uid, "kind": e.kind, "kind_name": KINDS.get(e.kind, e.kind), "title": e.title,
         "amount": e.amount, "location": e.location, "device": e.device, "src": e.src,
         "user": (e.user.full_name or e.user.username) if e.user else "",
         "created_at": e.created_at.isoformat(timespec="seconds"),
         "tg_at": e.tg_at.isoformat(timespec="seconds") if e.tg_at else None, "tg_error": e.tg_error,
         "tg_tries": e.tg_tries}
    if sc is not None:   # kompyuter: serverga yuborilganmi (shu yozuvning rev'i oxirgi yuborilgandan kichik)
        own = e.src == "pc"
        d["sync"] = ("sent" if (e.rev or 0) <= int(sc.get("last_push_rev") or 0) else "queued") if own else "from_server"
        d["tg"] = ("sent" if e.tg_at else ("error" if e.tg_error else "queued")) if own else "server"
    else:            # server: kompyuterdan kelgan yoki shu yerda bo'lgan
        d["sync"] = "received" if e.src == "pc" else "server"
        d["tg"] = ("sent" if e.tg_at else ("error" if e.tg_error else "queued")) if e.src != "pc" else "pc"
    if full:
        try:
            d["data"] = json.loads(e.data or "{}")
        except ValueError:
            d["data"] = {}
    return d


@router.get("")
def list_events(date_from: str | None = None, date_to: str | None = None, kind: str = "", location: str = "",
                status: str = "", q: str = "", limit: int = 500, db: Session = Depends(get_db), _=Depends(admin_only)):
    d1, d2 = period(date_from, date_to, 0)
    stmt = select(Event).where(Event.created_at >= d1, Event.created_at < d2)
    if kind:
        stmt = stmt.where(Event.kind.like(kind + "%")) if kind.endswith(".") else stmt.where(Event.kind == kind)
    if location:
        stmt = stmt.where(Event.location == loc_check(location))
    if q.strip():
        stmt = stmt.where(or_(Event.title.ilike(f"%{q.strip()}%"), Event.uid == q.strip()))
    sc = _sync_state()
    if status == "tg_error":
        stmt = stmt.where(Event.tg_at.is_(None), Event.tg_error != "")
    elif status == "queued":
        if sc is not None:
            stmt = stmt.where(Event.src == "pc", or_(Event.rev > int(sc.get("last_push_rev") or 0), Event.tg_at.is_(None)))
        else:
            stmt = stmt.where(Event.src != "pc", Event.tg_at.is_(None))
    rows = list(db.scalars(stmt.order_by(Event.id.desc()).limit(min(limit, 2000))))
    cnt = dict(db.execute(select(Event.kind, func.count(Event.id))
                          .where(Event.created_at >= d1, Event.created_at < d2).group_by(Event.kind)).all())
    items = [event_out(e, sc) for e in rows]
    out = {"items": items, "kinds": KINDS, "counts": cnt, "mode": APP_MODE}
    if sc is not None:
        from ..services import notify
        own_q = select(func.count(Event.id)).where(Event.src == "pc")
        out["queue"] = {"sync_pending": db.scalar(own_q.where(Event.rev > int(sc.get("last_push_rev") or 0))),
                        "tg_pending": db.scalar(own_q.where(Event.tg_at.is_(None))),
                        "last_sync_ok": sc.get("last_ok"), "last_sync_attempt": sc.get("last_attempt"),
                        "sync_error": sc.get("last_error"), "tg_error": notify.status.get("last_error"),
                        "device_id": sc.get("device_id"), "connected": bool(sc.get("key")),
                        "reconcile": sc.get("reconcile"), "reconciled_at": sc.get("reconciled_at")}
    return out


@router.get("/{eid}")
def get_event(eid: int, db: Session = Depends(get_db), _=Depends(admin_only)):
    e = db.get(Event, eid)
    if not e:
        raise HTTPException(404, "Topilmadi")
    return event_out(e, _sync_state(), full=True)
