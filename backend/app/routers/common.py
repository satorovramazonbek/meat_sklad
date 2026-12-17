from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import ONLY_LOC
from ..models import LOCATIONS, Customer, DebtPayment, Product, Sale, User


def to_qty(v, unit: str = "kg") -> Decimal:
    try:
        q = Decimal(str(v)).quantize(Decimal("0.001"))
    except (InvalidOperation, ValueError):
        raise HTTPException(400, "Miqdor noto'g'ri")
    if unit == "dona" and q != q.to_integral_value():
        raise HTTPException(400, "Dona tovar butun son bilan sotiladi")
    return q


def period(date_from: str | None, date_to: str | None, default_days: int = 0):
    today = date.today()
    d1 = date.fromisoformat(date_from) if date_from else today - timedelta(days=default_days)
    d2 = date.fromisoformat(date_to) if date_to else today
    return datetime.combine(d1, time.min), datetime.combine(d2 + timedelta(days=1), time.min)


def loc_check(loc: str) -> str:
    if loc not in LOCATIONS:
        raise HTTPException(400, "Joylashuv noto'g'ri (shop yoki sklad)")
    if ONLY_LOC and loc != ONLY_LOC:
        raise HTTPException(400, f"Bu serverda faqat {LOCATIONS[ONLY_LOC]} bilan ishlanadi")
    return loc


def stock_of(p: Product, loc: str) -> Decimal:
    return Decimal(p.wh_stock or 0) if loc == "sklad" else Decimal(p.stock or 0)


def add_stock(p: Product, loc: str, q: Decimal):
    if loc == "sklad":
        p.wh_stock = Decimal(p.wh_stock or 0) + q
    else:
        p.stock = Decimal(p.stock or 0) + q


def user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "full_name": u.full_name, "role": u.role, "location": u.location or "",
            "telegram_id": u.telegram_id, "theme": u.theme, "is_active": u.is_active}


def product_out(p: Product) -> dict:
    return {"id": p.id, "name": p.name, "category_id": p.category_id,
            "category": p.category.name if p.category else "", "unit": p.unit, "price": p.price,
            "cost_price": p.cost_price, "stock": float(p.stock), "wh_stock": float(p.wh_stock or 0),
            "min_stock": float(p.min_stock),
            "plu": p.plu, "barcode": p.barcode or "", "is_active": p.is_active, "semi": bool(p.semi),
            "low": p.stock <= p.min_stock}


def seller_view(user: User, rows):
    """Sotuvchi tannarx/foydani ko'rmaydi (interfeysda yashirin edi, endi API'da ham)."""
    if user.role != "seller":
        return rows
    def strip(d):
        if isinstance(d, dict):
            for k in ("cost_price", "cost", "profit", "sum", "stock_value"):
                d.pop(k, None)
            for v in d.values():
                if isinstance(v, (dict, list)):
                    strip(v)
        elif isinstance(d, list):
            for v in d:
                strip(v)
        return d
    return strip(rows)


def customer_debt(db: Session, customer_id: int, until: datetime | None = None) -> int:
    q1 = select(func.coalesce(func.sum(Sale.debt), 0)).where(Sale.customer_id == customer_id,
                                                             Sale.status == "done")
    q2 = select(func.coalesce(func.sum(DebtPayment.cash + DebtPayment.card), 0)).where(
        DebtPayment.customer_id == customer_id)
    if until is not None:
        q1 = q1.where(Sale.created_at <= until)
        q2 = q2.where(DebtPayment.created_at <= until)
    return int(db.scalar(q1)) - int(db.scalar(q2))


def sale_out(s: Sale, full: bool = False) -> dict:
    d = {"id": s.id, "no": s.no or str(s.id), "location": s.location or "shop",
         "created_at": s.created_at.isoformat(timespec="seconds"),
         "user": (s.user.full_name or s.user.username) if s.user else "",
         "customer_id": s.customer_id, "customer": s.customer.name if s.customer else "",
         "customer_kind": s.customer.kind if s.customer else "",
         "subtotal": s.subtotal, "discount": s.discount, "total": s.total,
         "paid_cash": s.paid_cash, "paid_card": s.paid_card, "debt": s.debt,
         "status": s.status, "note": s.note, "items_count": len(s.items),
         "voided_at": s.voided_at.isoformat(timespec="seconds") if s.voided_at else None}
    if full:
        d["items"] = [{"id": i.id, "product_id": i.product_id, "name": i.name, "unit": i.unit,
                       "qty": float(i.qty), "price": i.price, "total": i.total,
                       "cost_price": i.cost_price} for i in s.items]
    else:
        d["items_text"] = ", ".join(i.name for i in s.items[:4]) + ("…" if len(s.items) > 4 else "")
    return d


def customer_or_404(db: Session, cid: int) -> Customer:
    c = db.get(Customer, cid)
    if not c:
        raise HTTPException(404, "Xaridor topilmadi")
    return c
