from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import get_db, locked
from ..models import Product, Sale, SaleItem, StockMove, User
from ..security import admin_only, current_user, loc_guard, no_keeper, user_loc
from ..services import settings as st
from .common import add_stock, customer_debt, customer_or_404, loc_check, period, sale_out, seller_view, stock_of, to_qty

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
    customer_id: int | None = None
    note: str = ""
    location: str = "shop"     # shop (do'kon) | sklad


@router.post("")
@locked
def create_sale(data: SaleIn, db: Session = Depends(get_db), user: User = Depends(no_keeper)):
    if not data.items:
        raise HTTPException(400, "Savatcha bo'sh")
    if min(data.discount, data.paid_cash, data.paid_card) < 0:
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
    card = int(data.paid_card)
    if card > total:
        raise HTTPException(400, "Karta summasi umumiy summadan oshmasin")
    cash_given = int(data.paid_cash)
    cash = min(cash_given, total - card)
    change = cash_given - cash
    debt = total - card - cash
    if debt > 0 and not customer:
        raise HTTPException(400, "Qarzga sotish uchun xaridorni tanlang")
    if debt > 0 and customer.kind == "person" and not st.get_all(db).get("person_debt"):
        raise HTTPException(400, "Oddiy xaridorga qarzga berish o'chirilgan (Sozlamalar). Qarz faqat firmaga")
    sale.subtotal, sale.discount, sale.total = subtotal, discount, total
    sale.paid_cash, sale.paid_card, sale.debt = cash, card, debt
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


@router.get("")
def list_sales(date_from: str | None = None, date_to: str | None = None, customer_id: int | None = None,
               status: str = "", only_debt: bool = False, q: str = "", limit: int = 500, location: str = "",
               db: Session = Depends(get_db), user: User = Depends(current_user)):
    d1, d2 = period(date_from, date_to, 0)
    stmt = select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2)
    if customer_id:
        stmt = stmt.where(Sale.customer_id == customer_id)
    if status:
        stmt = stmt.where(Sale.status == status)
    if only_debt:
        stmt = stmt.where(Sale.debt > 0)
    location = user_loc(user, location)
    if location:
        stmt = stmt.where(Sale.location == loc_check(location))
    if q.strip():
        stmt = select(Sale).where(Sale.no == q.strip().upper())
    rows = list(db.scalars(stmt.order_by(Sale.created_at.desc(), Sale.id.desc()).limit(min(limit, 5000))))
    done = [s for s in rows if s.status == "done"]
    return {"items": [sale_out(s) for s in rows],
            "totals": {"count": len(done), "total": sum(s.total for s in done),
                       "cash": sum(s.paid_cash for s in done), "card": sum(s.paid_card for s in done),
                       "debt": sum(s.debt for s in done)}}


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
