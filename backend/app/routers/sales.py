from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Integer, distinct, func, select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import get_db, locked
from ..models import DebtPayment, Product, ReturnItem, Sale, SaleItem, SaleReturn, StockMove, User
from ..security import admin_only, current_user, loc_guard, no_keeper, staff_only, user_loc
from ..services import events
from ..services import settings as st
from .common import (PAY_OK, PAY_SUM, add_stock, returns_debt_by_sale, total_debt, customer_debt, customer_or_404, debt_alloc, loc_check, period,
                     sale_out, seller_view, stock_of, to_qty)

router = APIRouter(prefix="/api/sales", tags=["sales"])


class ItemIn(BaseModel):
    product_id: int
    qty: float
    price: int | None = None


class SaleIn(BaseModel):
    items: list[ItemIn]
    discount: int = 0
    paid_cash: int = 0       # mijoz bergan naqd (qaytim hisoblanadi)
    paid_card: int = 0
    paid_transfer: int = 0   # bank o'tkazmasi
    paid_other: int = 0      # Click, Payme va boshqa
    customer_id: int | None = None
    note: str = ""
    location: str = "shop"     # shop (do'kon) | sklad


@router.post("")
@locked
def create_sale(data: SaleIn, db: Session = Depends(get_db), user: User = Depends(no_keeper)):
    if not data.items:
        raise HTTPException(400, "Savatcha bo'sh")
    if min(data.discount, data.paid_cash, data.paid_card, data.paid_transfer, data.paid_other) < 0:
        raise HTTPException(400, "Summalar manfiy bo'lmaydi")
    settings = st.get_all(db)
    allow_negative = bool(settings.get("allow_negative_stock"))
    customer = customer_or_404(db, data.customer_id) if data.customer_id else None
    loc = loc_check(data.location)
    loc_guard(user, loc)
    if user.role == "seller" and loc != "shop":
        raise HTTPException(403, "Sotuvchi faqat do'kondan sotadi (skladdan — do'konga berish)")

    sale = Sale(user_id=user.id, customer_id=customer.id if customer else None, note=data.note.strip(),
                location=loc, customer=customer, user=user)
    subtotal = 0
    need: dict[int, Decimal] = {}
    for it in data.items:
        p = db.get(Product, it.product_id, with_for_update={"of": Product})
        if not p or not p.is_active:
            raise HTTPException(400, "Tovar topilmadi yoki arxivda")
        q = to_qty(it.qty, p.unit)
        if q <= 0:
            raise HTTPException(400, f"«{p.name}»: miqdor 0 dan katta bo'lsin")
        price = p.price if it.price is None else int(it.price)
        if price < 0:
            raise HTTPException(400, "Narx manfiy bo'lmaydi")
        total = int((Decimal(price) * q).quantize(Decimal(1)))
        need[p.id] = need.get(p.id, Decimal(0)) + q
        if not allow_negative and need[p.id] > stock_of(p, loc):
            unit = "kg" if p.unit == "kg" else "dona"
            where = "skladda" if loc == "sklad" else "omborda"
            raise HTTPException(400, f"«{p.name}» {where} yetarli emas: qoldiq {float(stock_of(p, loc)):g} {unit}")
        sale.items.append(SaleItem(product_id=p.id, name=p.name, unit=p.unit, qty=q, price=price,
                                   cost_price=p.cost_price, total=total))
        subtotal += total

    discount = min(int(data.discount), subtotal)
    total = subtotal - discount
    card, transfer, other = int(data.paid_card), int(data.paid_transfer), int(data.paid_other)
    if card + transfer + other > total:   # qaytim faqat naqddan beriladi
        raise HTTPException(400, "Karta, o'tkazma va boshqa to'lovlar yig'indisi umumiy summadan oshmasin")
    cash_given = int(data.paid_cash)
    cash = min(cash_given, total - card - transfer - other)
    change = cash_given - cash
    debt = total - card - transfer - other - cash
    if debt > 0 and not customer:
        raise HTTPException(400, "Qarzga sotish uchun xaridorni tanlang")
    if debt > 0 and customer.kind == "person" and not st.get_all(db).get("person_debt"):
        raise HTTPException(400, "Oddiy xaridorga qarzga berish o'chirilgan (Sozlamalar). Qarz faqat firmaga")
    sale.subtotal, sale.discount, sale.total = subtotal, discount, total
    sale.paid_cash, sale.paid_card, sale.paid_transfer, sale.paid_other, sale.debt = cash, card, transfer, other, debt
    assert cash + card + transfer + other + debt == total   # to'langan + qarz = umumiy summa
    db.add(sale)
    db.flush()
    sale.no = ("T" if APP_MODE == "server" else "") + str(sale.id)   # Telegram/serverdagi cheklar: T12
    for item in sale.items:
        p = db.get(Product, item.product_id)
        add_stock(p, loc, -item.qty)
        db.add(StockMove(product_id=p.id, kind="sale", qty=-item.qty, cost_price=item.cost_price,
                         sale_id=sale.id, user_id=user.id, location=loc))
    events.emit(db, "sale.created", ref=sale.uid, location=loc, user=user, amount=total,
                title=f"Sotuv № {sale.no}", data=events.sale_data(sale, settings.get("shop_name", "")))
    db.commit()
    db.refresh(sale)
    if APP_MODE == "local":   # egasi botda tezroq ko'rsin
        from ..services import sync as sync_service
        sync_service.kick()
    out = sale_out(sale, full=True)
    out["change"] = change
    if customer:
        out["customer_debt"] = customer_debt(db, customer.id)
    return seller_view(user, out)


PAY_COL = {"cash": Sale.paid_cash, "card": Sale.paid_card, "transfer": Sale.paid_transfer,
           "other": Sale.paid_other, "debt": Sale.debt}


@router.get("")
def list_sales(date_from: str | None = None, date_to: str | None = None, customer_id: int | None = None,
               status: str = "", only_debt: bool = False, q: str = "", limit: int = 500, location: str = "",
               user_id: int | None = None, product_id: int | None = None, pay: str = "",
               db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Sotuvlar: sana, joy, kassir, mahsulot, to'lov turi va holat bo'yicha filtr; jami ko'rsatkichlar."""
    d1, d2 = period(date_from, date_to, 0)
    stmt = select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2)
    if customer_id:
        stmt = stmt.where(Sale.customer_id == customer_id)
    if status:
        stmt = stmt.where(Sale.status == status)
    if only_debt:
        pay = "debt"
    if pay in PAY_COL:
        stmt = stmt.where(PAY_COL[pay] > 0)
    elif pay == "mixed":   # bir nechta to'lov turi bilan
        n = sum((c > 0).cast(Integer) for c in PAY_COL.values())
        stmt = stmt.where(n > 1)
    if user_id:
        stmt = stmt.where(Sale.user_id == user_id)
    if product_id:
        stmt = stmt.where(Sale.id.in_(select(SaleItem.sale_id).where(SaleItem.product_id == product_id)))
    location = user_loc(user, location)
    if location:
        stmt = stmt.where(Sale.location == loc_check(location))
    if q.strip():
        stmt = select(Sale).where(Sale.no == q.strip().upper())
        if location:
            stmt = stmt.where(Sale.location == location)
    rows = list(db.scalars(stmt.order_by(Sale.created_at.desc(), Sale.id.desc()).limit(min(limit, 5000))))
    done = [s for s in rows if s.status == "done"]
    void = [s for s in rows if s.status == "void"]
    alloc = debt_alloc(db, list({s.customer_id for s in rows if s.debt and s.customer_id})) if any(s.debt for s in rows) else {}
    items = []
    reduced = returns_debt_by_sale(db) if alloc else {}
    for s in rows:
        d = sale_out(s)
        if s.debt and s.status == "done":
            d["debt_paid"] = alloc.get(s.id, 0)
            d["debt_returned"] = reduced.get(s.id, 0)
            d["debt_left"] = max(0, s.debt - d["debt_paid"] - d["debt_returned"])
        items.append(d)
    # qarz to'lovlari shu davrda (sotuvdan alohida operatsiya)
    pq = select(func.coalesce(func.sum(DebtPayment.cash), 0), func.coalesce(func.sum(DebtPayment.card), 0),
                func.coalesce(func.sum(DebtPayment.transfer), 0), func.coalesce(func.sum(DebtPayment.other), 0)
                ).where(DebtPayment.created_at >= d1, DebtPayment.created_at < d2, PAY_OK)
    if location:
        pq = pq.where(DebtPayment.location == location)
    pc, pk, pt, po = (int(x) for x in db.execute(pq).one())
    all_debt = total_debt(db)
    rq = select(func.coalesce(func.sum(SaleReturn.total), 0), func.count(SaleReturn.id)).join(Sale, Sale.id == SaleReturn.sale_id) \
        .where(SaleReturn.created_at >= d1, SaleReturn.created_at < d2, Sale.status == "done")
    if location:
        rq = rq.where(SaleReturn.location == location)
    ret_total, ret_count = (int(x or 0) for x in db.execute(rq).one())
    cashiers = [{"id": i, "name": fn or un} for i, fn, un in db.execute(
        select(distinct(User.id), User.full_name, User.username).join(Sale, Sale.user_id == User.id).order_by(User.full_name))]
    tot = lambda f: sum(f(s) for s in done)
    return {"items": items, "cashiers": cashiers,
            "totals": {"count": len(done), "total": tot(lambda s: s.total), "discount": tot(lambda s: s.discount),
                       "cash": tot(lambda s: s.paid_cash), "card": tot(lambda s: s.paid_card),
                       "transfer": tot(lambda s: s.paid_transfer or 0), "other": tot(lambda s: s.paid_other or 0),
                       "debt": tot(lambda s: s.debt),
                       "void_count": len(void), "void_total": sum(s.total for s in void),
                       "returns": ret_total, "returns_count": ret_count,
                       "debt_paid": pc + pk + pt + po,
                       "debt_paid_by": {"cash": pc, "card": pk, "transfer": pt, "other": po},
                       "cash_in": tot(lambda s: s.paid_cash) + pc,
                       "card_in": tot(lambda s: s.paid_card) + pk,
                       "total_debt": all_debt}}


@router.get("/{sid}")
def get_sale(sid: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    s = db.get(Sale, sid)
    if not s:
        raise HTTPException(404, "Chek topilmadi")
    if user.location and (s.location or "shop") != user.location:
        raise HTTPException(403, "Bu chek boshqa joyga tegishli")
    out = sale_out(s, full=True)
    out.update(_returns_out(db, s))
    if s.customer_id:
        out["customer_debt"] = customer_debt(db, s.customer_id)
        if s.debt and s.status == "done":
            out["debt_paid"] = debt_alloc(db, [s.customer_id]).get(s.id, 0)
            out["debt_returned"] = returns_debt_by_sale(db).get(s.id, 0)
            out["debt_left"] = max(0, s.debt - out["debt_paid"] - out["debt_returned"])
    out["shop_name"] = st.get_all(db).get("shop_name", "")
    return seller_view(user, out)


class VoidIn(BaseModel):
    reason: str = ""


@router.post("/{sid}/void")
@locked
def void_sale(sid: int, data: VoidIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    """Chekni bekor qilish: tovar omborga qaytadi, qarz yozuvi ham bekor bo'ladi."""
    s = db.get(Sale, sid, with_for_update={"of": Sale})
    if not s:
        raise HTTPException(404, "Chek topilmadi")
    if s.status == "void":
        raise HTTPException(400, "Chek allaqachon bekor qilingan")
    if db.scalar(select(func.count(SaleReturn.id)).where(SaleReturn.sale_id == s.id)):
        raise HTTPException(400, "Bu chekdan mahsulot qaytarilgan — butun chekni bekor qilib bo'lmaydi. "
                                 "Qolgan mahsulotlarni «Qaytarish» orqali qaytaring")
    for it in s.items:
        p = db.get(Product, it.product_id, with_for_update={"of": Product}) if it.product_id else None
        if p:
            loc = s.location or "shop"
            add_stock(p, loc, it.qty)
            db.add(StockMove(product_id=p.id, kind="void", qty=it.qty, cost_price=it.cost_price,
                             sale_id=s.id, user_id=user.id, note=data.reason.strip(), location=loc))
    s.status, s.voided_at = "void", datetime.now()
    s.note = (s.note + " | Bekor: " + data.reason.strip()).strip(" |") if data.reason.strip() else s.note
    events.emit(db, "sale.voided", ref=s.uid, location=s.location or "shop", user=user, amount=s.total,
                title=f"Chek № {s.no or s.id} bekor qilindi",
                data={"sale_uid": s.uid, "receipt_no": s.no or str(s.id), "total_amount": s.total,
                      "reason": data.reason.strip(), "sale_created_at": s.created_at.isoformat(timespec="seconds"),
                      "payment": {"cash": s.paid_cash, "card": s.paid_card, "transfer": s.paid_transfer or 0,
                                  "other": s.paid_other or 0, "debt": s.debt},
                      "customer": s.customer.name if s.customer else None})
    db.commit()
    return sale_out(s, full=True)


# ---------------- mahsulot qaytarish ----------------
class ReturnLine(BaseModel):
    sale_item_id: int
    qty: float


class ReturnIn(BaseModel):
    items: list[ReturnLine]
    refund: str = "cash"     # cash | card — qarzdan ortgan summa qanday qaytariladi
    reason: str = ""


def returned_qty(db: Session, sale_id: int) -> dict[int, Decimal]:
    rows = db.execute(select(ReturnItem.sale_item_id, func.sum(ReturnItem.qty)).join(SaleReturn)
                      .where(SaleReturn.sale_id == sale_id).group_by(ReturnItem.sale_item_id)).all()
    return {sid: Decimal(str(q or 0)) for sid, q in rows if sid}


@router.post("/{sid}/return")
@locked
def return_items(sid: int, data: ReturnIn, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    """Chekdagi mahsulotning bir qismini (yoki hammasini) qaytarish. Sotuv yozuvi o'zgarmaydi — alohida operatsiya.
    Tovar omborga qaytadi; summa avval shu chekning to'lanmagan qarzidan ayiriladi, qolgani xaridorga qaytariladi."""
    s = db.get(Sale, sid, with_for_update={"of": Sale})
    if not s:
        raise HTTPException(404, "Chek topilmadi")
    if s.status != "done":
        raise HTTPException(400, "Bekor qilingan chekdan qaytarib bo'lmaydi")
    loc = s.location or "shop"
    loc_guard(user, loc)
    if not data.reason.strip():
        raise HTTPException(400, "Qaytarish sababini yozing")
    if data.refund not in ("cash", "card"):
        raise HTTPException(400, "Pul qaytarish usuli: naqd yoki karta")
    if not data.items:
        raise HTTPException(400, "Qaytariladigan mahsulotni tanlang")
    done = returned_qty(db, s.id)
    by_id = {i.id: i for i in s.items}
    factor = Decimal(s.total) / Decimal(s.subtotal) if s.subtotal else Decimal(1)   # chegirma ulushi
    ret = SaleReturn(sale_id=s.id, location=loc, reason=data.reason.strip()[:255], user_id=user.id)
    value = cost = 0
    seen = set()
    for ln in data.items:
        it = by_id.get(ln.sale_item_id)
        if not it:
            raise HTTPException(400, "Bu mahsulot shu chekda yo'q")
        if it.id in seen:
            raise HTTPException(400, f"«{it.name}» ikki marta tanlangan")
        seen.add(it.id)
        q = to_qty(ln.qty, it.unit)
        if q <= 0:
            continue
        left = Decimal(it.qty) - done.get(it.id, Decimal(0))
        if q > left:
            u = "kg" if it.unit == "kg" else "dona"
            raise HTTPException(400, f"«{it.name}»: qaytarish mumkin bo'lgan miqdor {float(left):g} {u}")
        tot = int((Decimal(it.total) * q / Decimal(it.qty) * factor).quantize(Decimal(1))) if it.qty else 0
        value += tot
        cost += int(Decimal(it.cost_price) * q)
        ret.items.append(ReturnItem(sale_item_id=it.id, product_id=it.product_id, name=it.name, unit=it.unit,
                                    qty=q, price=it.price, total=tot, cost_price=it.cost_price))
    if not ret.items:
        raise HTTPException(400, "Qaytariladigan miqdorni kiriting")
    # shu chekning hozirgi to'lanmagan qarzi
    debt_left = 0
    if s.debt and s.customer_id:
        debt_left = max(0, s.debt - debt_alloc(db, [s.customer_id]).get(s.id, 0)
                        - returns_debt_by_sale(db).get(s.id, 0))
    ret.total, ret.cost = value, cost
    ret.debt_reduce = min(value, debt_left)
    rest = value - ret.debt_reduce
    ret.refund_cash, ret.refund_card = (rest, 0) if data.refund == "cash" else (0, rest)
    db.add(ret)
    db.flush()
    n = db.scalar(select(func.count(SaleReturn.id)).where(SaleReturn.sale_id == s.id))
    ret.no = f"{s.no or s.id}-Q{n}"
    for ri in ret.items:
        p = db.get(Product, ri.product_id, with_for_update={"of": Product}) if ri.product_id else None
        if p:
            add_stock(p, loc, ri.qty)
            db.add(StockMove(product_id=p.id, kind="return", qty=ri.qty, cost_price=ri.cost_price, sale_id=s.id,
                             ref=ret.uid, user_id=user.id, location=loc, note=f"Qaytarildi (chek № {s.no or s.id})"))
    events.emit(db, "sale.returned", ref=ret.uid, location=loc, user=user, amount=value,
                title=f"Qaytarish № {ret.no} (chek № {s.no or s.id})",
                data={"return_uid": ret.uid, "return_no": ret.no, "sale_uid": s.uid, "receipt_no": s.no or str(s.id),
                      "products": [{"product_id": r.product_id, "name": r.name, "quantity": float(r.qty), "unit": r.unit,
                                    "unit_price": r.price, "total": r.total} for r in ret.items],
                      "total_amount": value, "refund": {"cash": ret.refund_cash, "card": ret.refund_card},
                      "debt_reduce": ret.debt_reduce, "reason": ret.reason,
                      "customer": s.customer.name if s.customer else None})
    db.commit()
    if APP_MODE == "local":
        from ..services import sync as sync_service
        sync_service.kick()
    out = sale_out(s, full=True)
    out.update(_returns_out(db, s))
    out["return"] = {"id": ret.id, "no": ret.no, "total": value, "refund_cash": ret.refund_cash,
                     "refund_card": ret.refund_card, "debt_reduce": ret.debt_reduce}
    if s.customer_id:
        out["customer_debt"] = customer_debt(db, s.customer_id)
    return seller_view(user, out)


def _returns_out(db: Session, s: Sale) -> dict:
    rets = list(db.scalars(select(SaleReturn).where(SaleReturn.sale_id == s.id).order_by(SaleReturn.id)))
    done = returned_qty(db, s.id)
    return {"returns": [{"id": r.id, "no": r.no, "created_at": r.created_at.isoformat(timespec="seconds"),
                         "total": r.total, "refund_cash": r.refund_cash, "refund_card": r.refund_card,
                         "debt_reduce": r.debt_reduce, "reason": r.reason,
                         "user": (r.user.full_name or r.user.username) if r.user else "",
                         "items": [{"name": i.name, "unit": i.unit, "qty": float(i.qty), "total": i.total} for i in r.items]}
                        for r in rets],
            "returned_total": sum(r.total for r in rets),
            "returned_qty": {i.id: float(done.get(i.id, 0)) for i in s.items}}
