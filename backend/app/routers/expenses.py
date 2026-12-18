"""Xarajatlar: xodimga avans / oylik, oylikdan ushlab qolish, boshqa xarajatlar (ijara, svet, transport...)."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import get_db
from ..models import Expense, User
from ..security import current_user, intake_only, loc_guard, user_loc
from ..services import events
from .common import loc_check, period

router = APIRouter(prefix="/api/expenses", tags=["expenses"])

# kassadan pul chiqadimi: avans/oylik/boshqa — ha; ushlab qolish — yo'q (faqat xodim hisobiga yoziladi)
KINDS = {"advance": "Avans (oylikdan bir qism)", "salary": "Oylik berildi",
         "deduct": "Oylikdan ushlab qolindi", "other": "Boshqa xarajat"}
CASH_OUT = ("advance", "salary", "other")


class ExpenseIn(BaseModel):
    kind: str = "other"
    worker: str = ""
    category: str = ""
    amount: int
    location: str = "shop"
    note: str = ""


def expense_out(e: Expense) -> dict:
    return {"id": e.id, "kind": e.kind, "kind_text": KINDS.get(e.kind, e.kind), "worker": e.worker,
            "category": e.category, "amount": e.amount, "location": e.location or "shop", "note": e.note,
            "user": (e.user.full_name or e.user.username) if e.user else "", "user_id": e.user_id,
            "created_at": e.created_at.isoformat(timespec="seconds")}


def _can_see(user: User):
    if user.role not in ("admin", "manager", "keeper"):
        raise HTTPException(403, "Xarajatlar sotuvchi uchun yopiq")


@router.get("")
def list_expenses(date_from: str | None = None, date_to: str | None = None, location: str = "", kind: str = "",
                  worker: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    _can_see(user)
    d1, d2 = period(date_from, date_to, 29)
    stmt = select(Expense).where(Expense.created_at >= d1, Expense.created_at < d2)
    location = user_loc(user, location)
    if location:
        stmt = stmt.where(Expense.location == loc_check(location))
    if kind:
        stmt = stmt.where(Expense.kind == kind)
    if worker.strip():
        stmt = stmt.where(Expense.worker == worker.strip())
    rows = list(db.scalars(stmt.order_by(Expense.created_at.desc(), Expense.id.desc()).limit(5000)))
    by_kind = {k: 0 for k in KINDS}
    workers: dict[str, dict] = {}
    for e in rows:
        by_kind[e.kind] = by_kind.get(e.kind, 0) + e.amount
        if e.worker:
            w = workers.setdefault(e.worker, {"worker": e.worker, "advance": 0, "salary": 0, "deduct": 0})
            if e.kind in w:
                w[e.kind] += e.amount
    names = sorted({n for (n,) in db.execute(select(Expense.worker).where(Expense.worker != "").distinct())}
                   | {u.full_name for u in db.scalars(select(User).where(User.is_active, User.full_name != ""))
                      if not u.username.startswith("tg")})
    cats = sorted({c for (c,) in db.execute(select(Expense.category).where(Expense.category != "").distinct())}
                  | {"Ijara", "Svet", "Gaz", "Suv", "Transport", "Soliq", "Xo'jalik mollari", "Ovqat"})
    return {"items": [expense_out(e) for e in rows], "by_kind": by_kind,
            "cash_out": sum(by_kind.get(k, 0) for k in CASH_OUT),
            "workers": sorted(workers.values(), key=lambda w: -(w["advance"] + w["salary"])),
            "kinds": KINDS, "names": names, "categories": cats}


@router.post("")
def add_expense(data: ExpenseIn, db: Session = Depends(get_db), user: User = Depends(intake_only)):
    if data.kind not in KINDS:
        raise HTTPException(400, "Xarajat turi noto'g'ri")
    if data.amount <= 0:
        raise HTTPException(400, "Summa 0 dan katta bo'lsin")
    loc = loc_check(data.location)
    loc_guard(user, loc)
    worker, cat = data.worker.strip()[:120], data.category.strip()[:60]
    if data.kind != "other" and not worker:
        raise HTTPException(400, "Xodim ismini kiriting")
    if data.kind == "other" and not cat and not data.note.strip():
        raise HTTPException(400, "Xarajat nimaga ketganini yozing (turi yoki izoh)")
    e = Expense(kind=data.kind, worker=worker if data.kind != "other" else "", category=cat if data.kind == "other" else "",
                amount=int(data.amount), location=loc, note=data.note.strip()[:255], user_id=user.id)
    db.add(e)
    db.flush()
    events.emit(db, "expense.created", ref=e.uid, location=loc, user=user, amount=e.amount,
                title=f"{KINDS[e.kind]}: {e.worker or e.category or 'xarajat'}",
                data={"expense_uid": e.uid, "kind": e.kind, "kind_name": KINDS[e.kind], "worker": e.worker,
                      "category": e.category, "amount": e.amount, "note": e.note})
    db.commit()
    db.refresh(e)
    if APP_MODE == "local":
        from ..services import sync as sync_service
        sync_service.kick()
    return expense_out(e)


@router.delete("/{eid}")
def del_expense(eid: int, db: Session = Depends(get_db), user: User = Depends(intake_only)):
    e = db.get(Expense, eid)
    if not e:
        raise HTTPException(404, "Topilmadi")
    # administrator — istalganini; boshqalar faqat o'zi kiritganini va 24 soat ichida (xatoni tuzatish uchun)
    if user.role != "admin" and (e.user_id != user.id or datetime.now() - e.created_at > timedelta(hours=24)):
        raise HTTPException(403, "Faqat o'zingiz kiritgan va 24 soatdan oshmagan yozuvni o'chira olasiz")
    events.emit(db, "expense.deleted", ref=e.uid, location=e.location or "shop", user=user, amount=e.amount,
                title=f"Xarajat o'chirildi: {KINDS.get(e.kind, e.kind)} {e.worker or e.category}",
                data={"expense_uid": e.uid, "kind": e.kind, "worker": e.worker, "category": e.category,
                      "amount": e.amount, "created_at": e.created_at.isoformat(timespec="seconds")})
    db.delete(e)
    db.commit()
    return {"ok": True}
