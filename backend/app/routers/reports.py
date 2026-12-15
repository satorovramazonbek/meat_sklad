import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import DebtPayment, Product, Sale, SaleItem, StockMove, User
from ..security import admin_only, current_user, user_loc
from .common import loc_check, period

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _lw(loc: str) -> list:
    """Joylashuv filtri: "" = hammasi, shop = do'kon, sklad = sklad."""
    return [Sale.location == loc_check(loc)] if loc else []


def _summary(db: Session, d1: datetime, d2: datetime, loc: str = "") -> dict:
    sales = list(db.scalars(select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2,
                                               Sale.status == "done", *_lw(loc))))
    cost = sum(int(i.cost_price * i.qty) for s in sales for i in s.items)
    revenue = sum(s.total for s in sales)
    pays = db.execute(select(func.coalesce(func.sum(DebtPayment.cash), 0),
                             func.coalesce(func.sum(DebtPayment.card), 0))
                      .where(DebtPayment.created_at >= d1, DebtPayment.created_at < d2)).one()
    cash, card, debt = (sum(s.paid_cash for s in sales), sum(s.paid_card for s in sales),
                        sum(s.debt for s in sales))
    kg = sum(i.qty for s in sales for i in s.items if i.unit == "kg")
    return {"count": len(sales), "revenue": revenue, "cash": cash, "card": card, "debt": debt,
            "discount": sum(s.discount for s in sales), "cost": cost, "profit": revenue - cost,
            "debt_paid_cash": int(pays[0]), "debt_paid_card": int(pays[1]),
            "cash_in": cash + int(pays[0]), "card_in": card + int(pays[1]),
            "kg_sold": float(kg), "avg_check": revenue // len(sales) if sales else 0}


def _by_product(db: Session, d1, d2, loc: str = "") -> list[dict]:
    rows = db.execute(select(SaleItem.product_id, SaleItem.name, SaleItem.unit, func.sum(SaleItem.qty),
                             func.sum(SaleItem.total), func.sum(SaleItem.cost_price * SaleItem.qty))
                      .join(Sale).where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))
                      .group_by(SaleItem.product_id, SaleItem.name, SaleItem.unit)
                      .order_by(func.sum(SaleItem.total).desc())).all()
    return [{"product_id": pid, "name": n, "unit": u, "qty": float(q or 0), "total": int(t or 0),
             "profit": int((t or 0) - Decimal(c or 0))} for pid, n, u, q, t, c in rows]


def _by_day(db: Session, d1: datetime, d2: datetime, loc: str = "") -> list[dict]:
    days: dict[str, dict] = {}
    cur = d1.date()
    while cur < d2.date():
        days[cur.isoformat()] = {"date": cur.isoformat(), "total": 0, "cash": 0, "card": 0, "debt": 0, "count": 0}
        cur += timedelta(days=1)
    for s in db.scalars(select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))):
        d = days.get(s.created_at.date().isoformat())
        if d:
            d["total"] += s.total
            d["cash"] += s.paid_cash
            d["card"] += s.paid_card
            d["debt"] += s.debt
            d["count"] += 1
    return list(days.values())


def _by_user(db: Session, d1, d2, loc: str = "") -> list[dict]:
    rows = db.execute(select(User.full_name, User.username, func.count(Sale.id), func.sum(Sale.total))
                      .join(Sale, Sale.user_id == User.id)
                      .where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))
                      .group_by(User.id, User.full_name, User.username)).all()
    return [{"name": fn or un, "count": n, "total": int(t or 0)} for fn, un, n, t in rows]


def _total_debt(db: Session) -> int:
    d = db.scalar(select(func.coalesce(func.sum(Sale.debt), 0)).where(Sale.status == "done"))
    p = db.scalar(select(func.coalesce(func.sum(DebtPayment.cash + DebtPayment.card), 0)))
    return int(d) - int(p)


@router.get("/dashboard")
def dashboard(days: int = 14, location: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    loc = user_loc(user, location)
    today = date.today()
    t1, t2 = datetime.combine(today, time.min), datetime.combine(today + timedelta(days=1), time.min)
    y1 = t1 - timedelta(days=1)
    prods = list(db.scalars(select(Product).where(Product.is_active)))
    stk = (lambda p: p.wh_stock or 0) if loc == "sklad" else (lambda p: p.stock)
    low = sorted([p for p in prods if stk(p) <= p.min_stock], key=stk)
    return {
        "today": _summary(db, t1, t2, loc),
        "yesterday": _summary(db, y1, t1, loc),
        "chart": _by_day(db, t1 - timedelta(days=days - 1), t2, loc),
        "top": _by_product(db, t1, t2, loc)[:8],
        "total_debt": _total_debt(db),
        "stock_value": int(sum(max(stk(p), 0) * p.cost_price for p in prods)),
        "stock_kg": float(sum(stk(p) for p in prods if p.unit == "kg")),
        "products": len(prods),
        "low": [{"id": p.id, "name": p.name, "unit": p.unit, "stock": float(stk(p)),
                 "min_stock": float(p.min_stock)} for p in low[:12]],
    }


@router.get("/summary")
def summary(date_from: str | None = None, date_to: str | None = None, location: str = "",
            db: Session = Depends(get_db), _=Depends(admin_only)):
    d1, d2 = period(date_from, date_to, 6)
    loc = location
    return {"summary": _summary(db, d1, d2, loc), "by_product": _by_product(db, d1, d2, loc),
            "by_day": _by_day(db, d1, d2, loc), "by_user": _by_user(db, d1, d2, loc),
            "total_debt": _total_debt(db)}


@router.get("/export.xlsx")
def export(date_from: str | None = None, date_to: str | None = None, db: Session = Depends(get_db),
           _=Depends(admin_only)):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from .customers import _stats
    from ..models import Customer

    d1, d2 = period(date_from, date_to, 6)
    wb = Workbook()

    def sheet(title, header, rows, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title
        ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="7A2E2E")
        for r in rows:
            ws.append(r)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = max(12, min(45, max(len(str(c.value or "")) for c in col) + 2))
        ws.freeze_panes = "A2"

    s = _summary(db, d1, d2)
    sheet("Umumiy", ["Ko'rsatkich", "Qiymat"], [
        ["Davr", f"{d1:%d.%m.%Y} — {(d2 - timedelta(days=1)):%d.%m.%Y}"], ["Cheklar soni", s["count"]],
        ["Tushum", s["revenue"]], ["Naqd", s["cash"]], ["Karta", s["card"]], ["Qarzga", s["debt"]],
        ["Chegirma", s["discount"]], ["Tannarx", s["cost"]], ["Foyda", s["profit"]],
        ["Qarz to'lovi (naqd)", s["debt_paid_cash"]], ["Qarz to'lovi (karta)", s["debt_paid_card"]],
        ["Sotilgan kg", s["kg_sold"]], ["Umumiy qarzdorlik", _total_debt(db)]], first=True)
    sales = db.scalars(select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2).order_by(Sale.id))
    sheet("Cheklar", ["Chek", "Sana", "Sotuvchi", "Xaridor", "Tovarlar", "Jami", "Chegirma", "Naqd", "Karta",
                      "Qarz", "Holat"],
          [[x.id, x.created_at.strftime("%d.%m.%Y %H:%M"), x.user.full_name or x.user.username if x.user else "",
            x.customer.name if x.customer else "", ", ".join(f"{i.name} {float(i.qty):g}" for i in x.items),
            x.total, x.discount, x.paid_cash, x.paid_card, x.debt,
            "Bekor" if x.status == "void" else "Bajarildi"] for x in sales])
    sheet("Tovarlar bo'yicha", ["Tovar", "Birlik", "Miqdor", "Summa", "Foyda"],
          [[r["name"], r["unit"], r["qty"], r["total"], r["profit"]] for r in _by_product(db, d1, d2)])
    stats = _stats(db)
    sheet("Xaridorlar va qarz", ["Xaridor", "Telefon", "Xaridlar", "Jami", "Naqd", "Karta", "Qarzga olgan",
                                 "To'lagan", "Qoldiq qarz"],
          [[c.name, c.phone, st.get("sales_count", 0), st.get("total", 0), st.get("cash", 0), st.get("card", 0),
            st.get("debt_taken", 0), st.get("paid", 0), st.get("balance", 0)]
           for c in db.scalars(select(Customer).order_by(Customer.name)) for st in [stats.get(c.id, {})]])
    pays = db.scalars(select(DebtPayment).where(DebtPayment.created_at >= d1, DebtPayment.created_at < d2)
                      .order_by(DebtPayment.id))
    sheet("Qarz to'lovlari", ["Sana", "Xaridor ID", "Naqd", "Karta", "Izoh"],
          [[p.created_at.strftime("%d.%m.%Y %H:%M"), p.customer_id, p.cash, p.card, p.note] for p in pays])
    sheet("Ombor", ["Tovar", "PLU", "Birlik", "Qoldiq", "Tannarx", "Sotish narxi", "Qiymati"],
          [[p.name, p.plu, p.unit, float(p.stock), p.cost_price, p.price, int(p.stock * p.cost_price)]
           for p in db.scalars(select(Product).where(Product.is_active).order_by(Product.name))])
    moves = db.scalars(select(StockMove).where(StockMove.created_at >= d1, StockMove.created_at < d2,
                                               StockMove.kind.in_(["in", "writeoff", "adjust"])).order_by(StockMove.id))
    sheet("Kirim-chiqim", ["Sana", "Tovar", "Turi", "Miqdor", "Tannarx", "Yetkazuvchi", "Izoh"],
          [[m.created_at.strftime("%d.%m.%Y %H:%M"), m.product.name, m.kind, float(m.qty), m.cost_price,
            m.supplier, m.note] for m in moves])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    name = f"hisobot_{d1:%Y%m%d}_{(d2 - timedelta(days=1)):%Y%m%d}.xlsx"
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})
