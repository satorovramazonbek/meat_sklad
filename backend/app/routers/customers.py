from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import get_db, locked
from ..models import Customer, DebtPayment, Sale, SaleReturn, User
from ..services import events
from ..security import admin_only, current_user, loc_guard, no_keeper, user_loc
from .common import PAY_OK, PAY_SUM, customer_debt, customer_or_404, debt_alloc, loc_check, pay_amount

router = APIRouter(prefix="/api/customers", tags=["customers"])


class CustomerIn(BaseModel):
    name: str
    kind: str = "firm"      # firm | person
    phone: str = ""
    address: str = ""
    note: str = ""
    is_active: bool = True


class PaymentIn(BaseModel):
    cash: int = 0
    card: int = 0
    transfer: int = 0
    other: int = 0
    note: str = ""
    location: str = ""


class VoidIn(BaseModel):
    reason: str = ""


def _stats(db: Session) -> dict[int, dict]:
    sales = db.execute(select(Sale.customer_id, func.count(Sale.id), func.sum(Sale.total),
                              func.sum(Sale.paid_cash), func.sum(Sale.paid_card), func.sum(Sale.debt),
                              func.max(Sale.created_at), func.sum(Sale.paid_transfer), func.sum(Sale.paid_other))
                       .where(Sale.status == "done", Sale.customer_id.is_not(None))
                       .group_by(Sale.customer_id)).all()
    pays = dict(db.execute(select(DebtPayment.customer_id, func.sum(PAY_SUM)).where(PAY_OK)
                           .group_by(DebtPayment.customer_id)).all())
    out = {}
    for cid, n, total, cash, card, debt, last, tr, oth in sales:
        out[cid] = {"sales_count": n, "total": int(total or 0), "cash": int(cash or 0),
                    "card": int(card or 0), "transfer": int(tr or 0), "other": int(oth or 0), "debt_taken": int(debt or 0),
                    "last_sale": last.isoformat(timespec="seconds") if last else None}
    for cid, paid in pays.items():
        out.setdefault(cid, {"sales_count": 0, "total": 0, "cash": 0, "card": 0, "transfer": 0, "other": 0, "debt_taken": 0,
                             "last_sale": None})["paid"] = int(paid or 0)
    red = dict(db.execute(select(Sale.customer_id, func.sum(SaleReturn.debt_reduce)).join(Sale, Sale.id == SaleReturn.sale_id)
                          .where(Sale.status == "done", Sale.customer_id.is_not(None)).group_by(Sale.customer_id)).all())
    for cid, v in out.items():
        v.setdefault("paid", 0)
        v["returned"] = int(red.get(cid) or 0)     # qaytarilgan mahsulot qarzdan ayirgani
        v["balance"] = v["debt_taken"] - v["paid"] - v["returned"]
    return out


def _out(c: Customer, s: dict | None) -> dict:
    s = s or {"sales_count": 0, "total": 0, "cash": 0, "card": 0, "transfer": 0, "other": 0, "debt_taken": 0, "paid": 0, "returned": 0,
              "balance": 0, "last_sale": None}
    return {"id": c.id, "name": c.name, "kind": c.kind or "firm", "phone": c.phone, "address": c.address, "note": c.note,
            "is_active": c.is_active, "created_at": c.created_at.isoformat(timespec="seconds"), **s}


@router.get("")
def list_customers(q: str = "", only_debtors: bool = False, db: Session = Depends(get_db),
                   _=Depends(current_user)):
    stmt = select(Customer).where(Customer.is_active)
    if q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Customer.name.ilike(like), Customer.phone.ilike(like)))
    stats = _stats(db)
    rows = [_out(c, stats.get(c.id)) for c in db.scalars(stmt.order_by(Customer.name))]
    if only_debtors:
        rows = [r for r in rows if r["balance"] > 0]
    return {"items": rows, "total_debt": sum(max(r["balance"], 0) for r in rows)}


@router.post("")
def add_customer(data: CustomerIn, db: Session = Depends(get_db), _=Depends(current_user)):
    if not data.name.strip():
        raise HTTPException(400, "Nomini kiriting")
    c = Customer(name=data.name.strip(), phone=data.phone.strip(), address=data.address.strip(),
                 note=data.note.strip(), kind="person" if data.kind == "person" else "firm")
    db.add(c)
    db.commit()
    return _out(c, None)


@router.put("/{cid}")
def edit_customer(cid: int, data: CustomerIn, db: Session = Depends(get_db), _=Depends(admin_only)):
    c = customer_or_404(db, cid)
    if not data.name.strip():
        raise HTTPException(400, "Nomini kiriting")
    if not data.is_active and customer_debt(db, cid) > 0:
        raise HTTPException(400, "Qarzi bor xaridorni arxivlab bo'lmaydi")
    c.name, c.phone, c.address, c.note = (data.name.strip(), data.phone.strip(), data.address.strip(),
                                          data.note.strip())
    c.is_active = data.is_active
    c.kind = "person" if data.kind == "person" else "firm"
    db.commit()
    return _out(c, _stats(db).get(c.id))


@router.get("/{cid}")
def customer_detail(cid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    """Xaridor kartasi: har bir xarid (naqd / karta / qarz) va qarz to'lovlari vaqti bilan."""
    c = customer_or_404(db, cid)
    events = []
    alloc = debt_alloc(db, [cid])
    for s in db.scalars(select(Sale).where(Sale.customer_id == cid).order_by(Sale.created_at)):
        paid = alloc.get(s.id, 0)
        events.append({"type": "sale", "id": s.id, "no": s.no or str(s.id), "at": s.created_at, "status": s.status,
                       "location": s.location or "shop",
                       "total": s.total, "cash": s.paid_cash, "card": s.paid_card,
                       "transfer": s.paid_transfer or 0, "other": s.paid_other or 0, "debt": s.debt,
                       "debt_paid": paid if s.status == "done" else 0,
                       "debt_left": s.debt - paid if s.status == "done" else 0,
                       "discount": s.discount,
                       "user": (s.user.full_name or s.user.username) if s.user else "",
                       "items": [{"name": i.name, "unit": i.unit, "qty": float(i.qty), "price": i.price,
                                  "total": i.total} for i in s.items]})
    for p in db.scalars(select(DebtPayment).where(DebtPayment.customer_id == cid)):
        events.append({"type": "payment", "id": p.id, "at": p.created_at, "cash": p.cash, "card": p.card,
                       "transfer": p.transfer or 0, "other": p.other or 0, "location": p.location or "shop",
                       "amount": pay_amount(p), "note": p.note, "status": p.status or "done",
                       "voided_at": p.voided_at.isoformat(timespec="seconds") if p.voided_at else None,
                       "void_reason": p.void_reason or "",
                       "user": (p.user.full_name or p.user.username) if p.user else ""})
    for r in db.scalars(select(SaleReturn).join(Sale, Sale.id == SaleReturn.sale_id).where(Sale.customer_id == cid)):
        events.append({"type": "return", "id": r.id, "no": r.no, "sale_id": r.sale_id, "at": r.created_at,
                       "status": r.sale.status, "total": r.total, "debt_reduce": r.debt_reduce,
                       "refund": r.refund_cash + r.refund_card, "reason": r.reason,
                       "items": [{"name": i.name, "unit": i.unit, "qty": float(i.qty), "total": i.total} for i in r.items],
                       "user": (r.user.full_name or r.user.username) if r.user else ""})
    events.sort(key=lambda e: (e["at"], {"sale": 0, "return": 1}.get(e["type"], 2)))
    bal = 0
    for e in events:
        if e["type"] == "sale" and e["status"] == "done":
            bal += e["debt"]
        elif e["type"] == "payment" and e["status"] != "void":
            bal -= e["amount"]
        elif e["type"] == "return" and e["status"] == "done":
            bal -= e["debt_reduce"]
        e["balance"] = bal
        e["at"] = e["at"].isoformat(timespec="seconds")
    events.reverse()
    return {"customer": _out(c, _stats(db).get(c.id)), "events": events}


@router.post("/{cid}/payments")
@locked
def add_payment(cid: int, data: PaymentIn, db: Session = Depends(get_db), user: User = Depends(no_keeper)):
    """Qarz to'lovi — yangi operatsiya (dastlabki sotuv o'zgarmaydi). Bir nechta turda bo'lishi mumkin."""
    c = customer_or_404(db, cid)
    parts = (data.cash, data.card, data.transfer, data.other)
    if min(parts) < 0 or sum(parts) <= 0:
        raise HTTPException(400, "To'lov summasini kiriting")
    debt = customer_debt(db, cid)
    if sum(parts) > debt:
        raise HTTPException(400, f"To'lov qarzdan ({debt:,} so'm) oshmasin".replace(",", " "))
    loc = loc_check(user_loc(user, data.location) or "shop")
    loc_guard(user, loc)
    p = DebtPayment(customer_id=c.id, cash=data.cash, card=data.card, transfer=data.transfer, other=data.other,
                    location=loc, note=data.note.strip(), user_id=user.id)
    db.add(p)
    db.flush()
    events.emit(db, "debt.paid", ref=p.uid, location=loc, user=user, amount=sum(parts),
                title=f"Qarz to'lovi: {c.name}",
                data={"payment_uid": p.uid, "customer": {"id": c.id, "name": c.name, "phone": c.phone},
                      "payment": {"cash": p.cash, "card": p.card, "transfer": p.transfer, "other": p.other},
                      "amount": sum(parts), "debt_before": debt, "debt_after": debt - sum(parts), "note": p.note})
    db.commit()
    if APP_MODE == "local":
        from ..services import sync as sync_service
        sync_service.kick()
    return {"ok": True, "id": p.id, "balance": customer_debt(db, cid)}


def _void_payment(cid: int, pid: int, reason: str, db: Session, user=None) -> dict:
    p = db.get(DebtPayment, pid)
    if not p or p.customer_id != cid:
        raise HTTPException(404, "To'lov topilmadi")
    if p.status == "void":
        raise HTTPException(400, "To'lov allaqachon bekor qilingan")
    p.status, p.voided_at, p.void_reason = "void", datetime.now(), reason.strip()[:255]
    c = db.get(Customer, cid)
    events.emit(db, "debt.payment_voided", ref=p.uid, location=p.location or "shop", user=user, amount=pay_amount(p),
                title=f"Qarz to'lovi bekor qilindi: {c.name if c else cid}",
                data={"payment_uid": p.uid, "customer": c.name if c else None, "amount": pay_amount(p),
                      "paid_at": p.created_at.isoformat(timespec="seconds"), "reason": p.void_reason})
    db.commit()
    return {"ok": True, "balance": customer_debt(db, cid)}


@router.post("/{cid}/payments/{pid}/void")
@locked
def void_payment(cid: int, pid: int, data: VoidIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    """Xato to'lovni bekor qilish: yozuv o'chmaydi, tarixda «bekor» bo'lib qoladi, qarz qayta tiklanadi."""
    return _void_payment(cid, pid, data.reason, db, user)


@router.delete("/{cid}/payments/{pid}")
@locked
def del_payment(cid: int, pid: int, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    return _void_payment(cid, pid, "", db, user)   # eski mijozlar uchun: o'chirmaydi, bekor qiladi
