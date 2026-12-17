from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import Integer, distinct, func, select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import get_db, locked
from ..models import DebtPayment, Product, Sale, SaleItem, StockMove, User
from ..security import admin_only, current_user, loc_guard, no_keeper, user_loc
from ..services import settings as st
from .common import (PAY_OK, PAY_SUM, add_stock, customer_debt, customer_or_404, debt_alloc, loc_check, period,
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

    sale = Sale(user_id=user.id, customer_id=customer.id if customer else None, note=data.note.strip(),
                location=loc)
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
    for s in rows:
        d = sale_out(s)
        if s.debt and s.status == "done":
            d["debt_paid"] = alloc.get(s.id, 0)
            d["debt_left"] = s.debt - d["debt_paid"]
        items.append(d)
    # qarz to'lovlari shu davrda (sotuvdan alohida operatsiya)
    pq = select(func.coalesce(func.sum(DebtPayment.cash), 0), func.coalesce(func.sum(DebtPayment.card), 0),
                func.coalesce(func.sum(DebtPayment.transfer), 0), func.coalesce(func.sum(DebtPayment.other), 0)
                ).where(DebtPayment.created_at >= d1, DebtPayment.created_at < d2, PAY_OK)
    if location:
        pq = pq.where(DebtPayment.location == location)
    pc, pk, pt, po = (int(x) for x in db.execute(pq).one())
    all_debt = int(db.scalar(select(func.coalesce(func.sum(Sale.debt), 0)).where(Sale.status == "done"))) \
        - int(db.scalar(select(func.coalesce(func.sum(PAY_SUM), 0)).where(PAY_OK)))
    cashiers = [{"id": i, "name": fn or un} for i, fn, un in db.execute(
        select(distinct(User.id), User.full_name, User.username).join(Sale, Sale.user_id == User.id).order_by(User.full_name))]
    tot = lambda f: sum(f(s) for s in done)
    return {"items": items, "cashiers": cashiers,
            "totals": {"count": len(done), "total": tot(lambda s: s.total), "discount": tot(lambda s: s.discount),
                       "cash": tot(lambda s: s.paid_cash), "card": tot(lambda s: s.paid_card),
                       "transfer": tot(lambda s: s.paid_transfer or 0), "other": tot(lambda s: s.paid_other or 0),
                       "debt": tot(lambda s: s.debt),
                       "void_count": len(void), "void_total": sum(s.total for s in void),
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
    if s.customer_id:
        out["customer_debt"] = customer_debt(db, s.customer_id)
        if s.debt and s.status == "done":
            out["debt_paid"] = debt_alloc(db, [s.customer_id]).get(s.id, 0)
            out["debt_left"] = s.debt - out["debt_paid"]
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
    for it in s.items:
        p = db.get(Product, it.product_id, with_for_update={"of": Product}) if it.product_id else None
        if p:
            loc = s.location or "shop"
            add_stock(p, loc, it.qty)
            db.add(StockMove(product_id=p.id, kind="void", qty=it.qty, cost_price=it.cost_price,
                             sale_id=s.id, user_id=user.id, note=data.reason.strip(), location=loc))
    s.status, s.voided_at = "void", datetime.now()
    s.note = (s.note + " | Bekor: " + data.reason.strip()).strip(" |") if data.reason.strip() else s.note
    db.commit()
    return sale_out(s, full=True)
