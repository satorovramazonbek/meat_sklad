import io
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import DebtPayment, Expense, Product, ReturnItem, Sale, SaleItem, SaleReturn, StockMove, User
from ..security import admin_only, current_user, user_loc
from .common import PAY_OK, PAY_SUM, loc_check, period, seller_view, total_debt

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _lw(loc: str) -> list:
    """Joylashuv filtri: "" = hammasi, shop = do'kon, sklad = sklad."""
    return [Sale.location == loc_check(loc)] if loc else []


def _expenses(db: Session, d1: datetime, d2: datetime, loc: str = "") -> dict:
    """Xarajatlar turi bo'yicha; cash_out — kassadan chiqqan pul (ushlab qolish kirmaydi)."""
    q = select(Expense.kind, func.coalesce(func.sum(Expense.amount), 0)).where(
        Expense.created_at >= d1, Expense.created_at < d2).group_by(Expense.kind)
    if loc:
        q = q.where(Expense.location == loc_check(loc))
    out = {"advance": 0, "salary": 0, "deduct": 0, "other": 0}
    for k, v in db.execute(q):
        out[k] = int(v)
    out["cash_out"] = out["advance"] + out["salary"] + out["other"]
    return out


def _summary(db: Session, d1: datetime, d2: datetime, loc: str = "") -> dict:
    sales = list(db.scalars(select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2,
                                               Sale.status == "done", *_lw(loc))))
    cost = sum(int(i.cost_price * i.qty) for s in sales for i in s.items)
    revenue = sum(s.total for s in sales)
    pq = select(func.coalesce(func.sum(DebtPayment.cash), 0), func.coalesce(func.sum(DebtPayment.card), 0),
                func.coalesce(func.sum(DebtPayment.transfer), 0), func.coalesce(func.sum(DebtPayment.other), 0)
                ).where(DebtPayment.created_at >= d1, DebtPayment.created_at < d2, PAY_OK)
    if loc:
        pq = pq.where(DebtPayment.location == loc)
    pays = [int(x) for x in db.execute(pq).one()]
    cash, card, debt = (sum(s.paid_cash for s in sales), sum(s.paid_card for s in sales),
                        sum(s.debt for s in sales))
    transfer, other = sum(s.paid_transfer or 0 for s in sales), sum(s.paid_other or 0 for s in sales)
    kg = sum(i.qty for s in sales for i in s.items if i.unit == "kg")
    # qaytarishlar (shu davrda qilingan, bekor qilinmagan cheklar bo'yicha) — tushum va foydadan ayiriladi
    rq = select(SaleReturn).join(Sale, Sale.id == SaleReturn.sale_id).where(
        SaleReturn.created_at >= d1, SaleReturn.created_at < d2, Sale.status == "done")
    if loc:
        rq = rq.where(SaleReturn.location == loc)
    rets = list(db.scalars(rq))
    r_total, r_cost = sum(r.total for r in rets), sum(r.cost for r in rets)
    r_cash, r_card = sum(r.refund_cash for r in rets), sum(r.refund_card for r in rets)
    gross = revenue
    revenue, cost = gross - r_total, cost - r_cost
    kg -= sum(i.qty for r in rets for i in r.items if i.unit == "kg")
    return {"count": len(sales), "revenue": revenue, "gross": gross, "cash": cash, "card": card, "debt": debt,
            "returns": r_total, "returns_count": len(rets), "returns_cost": r_cost,
            "refund_cash": r_cash, "refund_card": r_card,
            "discount": sum(s.discount for s in sales), "cost": cost, "profit": revenue - cost,
            "transfer": transfer, "other": other,
            "debt_paid_cash": pays[0], "debt_paid_card": pays[1], "debt_paid_transfer": pays[2], "debt_paid_other": pays[3],
            "debt_paid": sum(pays),
            "cash_in": cash + pays[0] - r_cash, "card_in": card + pays[1] - r_card,
            "transfer_in": transfer + pays[2], "other_in": other + pays[3],
            "kg_sold": float(kg), "avg_check": gross // len(sales) if sales else 0}


def _by_product(db: Session, d1, d2, loc: str = "") -> list[dict]:
    rows = db.execute(select(SaleItem.product_id, SaleItem.name, SaleItem.unit, func.sum(SaleItem.qty),
                             func.sum(SaleItem.total), func.sum(SaleItem.cost_price * SaleItem.qty))
                      .join(Sale).where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))
                      .group_by(SaleItem.product_id, SaleItem.name, SaleItem.unit)
                      .order_by(func.sum(SaleItem.total).desc())).all()
    rq = (select(ReturnItem.product_id, ReturnItem.name, func.sum(ReturnItem.qty), func.sum(ReturnItem.total),
                 func.sum(ReturnItem.cost_price * ReturnItem.qty))
          .join(SaleReturn, SaleReturn.id == ReturnItem.return_id).join(Sale, Sale.id == SaleReturn.sale_id)
          .where(SaleReturn.created_at >= d1, SaleReturn.created_at < d2, Sale.status == "done", *_lw(loc))
          .group_by(ReturnItem.product_id, ReturnItem.name))
    ret = {(pid, n): (Decimal(str(q or 0)), int(t or 0), Decimal(str(c or 0))) for pid, n, q, t, c in db.execute(rq)}
    out = []
    for pid, n, u, q, t, c in rows:
        rq_, rt, rc = ret.get((pid, n), (Decimal(0), 0, Decimal(0)))
        q, t, c = Decimal(str(q or 0)) - rq_, int(t or 0) - rt, Decimal(str(c or 0)) - rc
        out.append({"product_id": pid, "name": n, "unit": u, "qty": float(q), "total": t,
                    "returned_qty": float(rq_), "returned": rt, "profit": int(t - c)})
    out.sort(key=lambda x: -x["total"])
    return out


def _by_day(db: Session, d1: datetime, d2: datetime, loc: str = "") -> list[dict]:
    days: dict[str, dict] = {}
    cur = d1.date()
    while cur < d2.date():
        days[cur.isoformat()] = {"date": cur.isoformat(), "total": 0, "cash": 0, "card": 0, "transfer": 0, "other": 0,
                                 "debt": 0, "count": 0}
        cur += timedelta(days=1)
    for s in db.scalars(select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))):
        d = days.get(s.created_at.date().isoformat())
        if d:
            d["total"] += s.total
            d["cash"] += s.paid_cash
            d["card"] += s.paid_card
            d["transfer"] += s.paid_transfer or 0
            d["other"] += s.paid_other or 0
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
    return total_debt(db)


@router.get("/dashboard")
def dashboard(days: int = 14, location: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    loc = user_loc(user, location)
    today = date.today()
    t1, t2 = datetime.combine(today, time.min), datetime.combine(today + timedelta(days=1), time.min)
    y1 = t1 - timedelta(days=1)
    prods = list(db.scalars(select(Product).where(Product.is_active)))
    stk = (lambda p: p.wh_stock or 0) if loc == "sklad" else (lambda p: p.stock)
    low = sorted([p for p in prods if stk(p) <= p.min_stock], key=stk)
    out = {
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
    if user.role != "admin":   # tannarx, foyda, ombor qiymati — faqat egasi
        for t in (out["today"], out["yesterday"]):
            t.pop("cost", None); t.pop("profit", None)
        for x in out["top"]:
            x.pop("profit", None)
        out.pop("stock_value", None)
    return out


@router.get("/summary")
def summary(date_from: str | None = None, date_to: str | None = None, location: str = "",
            db: Session = Depends(get_db), _=Depends(admin_only)):
    d1, d2 = period(date_from, date_to, 6)
    loc = location
    return {"summary": _summary(db, d1, d2, loc), "by_product": _by_product(db, d1, d2, loc),
            "by_day": _by_day(db, d1, d2, loc), "by_user": _by_user(db, d1, d2, loc),
            "total_debt": _total_debt(db)}


# ---------------- CEO: umumiy holat va statistika ----------------
def _pct(a, b):
    """O'zgarish foizi: oldingi davr 0 bo'lsa — None (taqqoslab bo'lmaydi)."""
    return None if not b else round((a - b) * 100 / b, 1)


def _stk_fn(loc: str):
    if loc == "sklad":
        return lambda p: float(p.wh_stock or 0)
    if loc == "shop":
        return lambda p: float(p.stock or 0)
    return lambda p: float(p.stock or 0) + float(p.wh_stock or 0)


def _bucket_key(d: date, group: str) -> str:
    if group == "week":
        return (d - timedelta(days=d.weekday())).isoformat()
    if group == "month":
        return d.isoformat()[:7]
    return d.isoformat()


def _buckets(d1: date, d2: date, group: str) -> list[str]:
    """[d1, d2) oralig'idagi barcha bo'laklar (bo'shlari ham — grafik uzilmasin)."""
    keys, cur = [], d1
    while cur < d2:
        k = _bucket_key(cur, group)
        if not keys or keys[-1] != k:
            keys.append(k)
        cur += timedelta(days=1)
    return keys


def _series(db: Session, d1: datetime, d2: datetime, loc: str, group: str, product_id: int | None = None) -> list[dict]:
    out = {k: {"key": k, "total": 0, "count": 0, "qty": 0.0} for k in _buckets(d1.date(), d2.date(), group)}
    if product_id:
        q = (select(Sale.created_at, SaleItem.total, SaleItem.qty).join(Sale)
             .where(SaleItem.product_id == product_id, Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc)))
        for at, tot, qn in db.execute(q):
            b = out.get(_bucket_key(at.date(), group))
            if b:
                b["total"] += int(tot or 0); b["qty"] += float(qn or 0); b["count"] += 1
    else:
        q = select(Sale.created_at, Sale.total).where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))
        for at, tot in db.execute(q):
            b = out.get(_bucket_key(at.date(), group))
            if b:
                b["total"] += int(tot or 0); b["count"] += 1
    rows = list(out.values())
    for r in rows:
        r["qty"] = round(r["qty"], 3)
    return rows


def _growth(rows: list[dict]):
    """Joriy bo'lak (kun/hafta/oy) oldingisiga nisbatan necha foiz."""
    return _pct(rows[-1]["total"], rows[-2]["total"]) if len(rows) >= 2 else None


def _period(db, d1, d2, p1, p2, loc) -> dict:
    cur, prev = _summary(db, d1, d2, loc), _summary(db, p1, p2, loc)
    keys = ("revenue", "count", "avg_check", "profit", "kg_sold", "cash", "card", "transfer", "other", "debt",
            "gross", "returns", "returns_count", "debt_paid", "cash_in", "card_in", "refund_cash", "refund_card")
    return {**{k: cur[k] for k in keys}, "prev": {k: prev[k] for k in keys},
            "change": {k: _pct(cur[k], prev[k]) for k in ("revenue", "count", "avg_check", "profit")}}


def _sold_qty(db: Session, d1, d2, loc: str) -> dict[int, float]:
    rows = db.execute(select(SaleItem.product_id, func.sum(SaleItem.qty)).join(Sale)
                      .where(Sale.created_at >= d1, Sale.created_at < d2, Sale.status == "done", *_lw(loc))
                      .group_by(SaleItem.product_id)).all()
    return {pid: float(q or 0) for pid, q in rows}


def _stock_rows(db: Session, loc: str, sold: dict, days: int) -> list[dict]:
    """Har tovar: qoldiq, sotuv tezligi (kuniga), necha kunga yetadi va holati."""
    stk = _stk_fn(loc)
    out = []
    for p in db.scalars(select(Product).where(Product.is_active).order_by(Product.name)):
        s, v = stk(p), sold.get(p.id, 0.0) / max(days, 1)
        left = round(s / v, 1) if v > 0 and s > 0 else None
        if s <= 0:
            st = "out"
        elif s <= float(p.min_stock or 0):
            st = "low"
        elif left is not None and left < 7:
            st = "fast"            # tez sotilyapti — zaxira bir haftaga yetmaydi
        else:
            st = "ok"
        out.append({"id": p.id, "name": p.name, "unit": p.unit, "stock": round(s, 3), "min_stock": float(p.min_stock or 0),
                    "sold": round(sold.get(p.id, 0.0), 3), "velocity": round(v, 3), "days_left": left, "status": st,
                    "value": int(max(s, 0) * p.cost_price)})
    return out


@router.get("/overview")
def overview(location: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    """CEO bosh sahifasi: bugun/kecha/hafta/oy (oldingi davrga nisbatan), TOP tovarlar, ombor, dinamika."""
    loc = user_loc(user, location)
    if loc:
        loc_check(loc)
    today = date.today()
    D = lambda d: datetime.combine(d, time.min)
    t1, t2 = D(today), D(today + timedelta(days=1))
    ws, ms = today - timedelta(days=today.weekday()), today.replace(day=1)
    pms = (ms - timedelta(days=1)).replace(day=1)
    elapsed = today - ms                                        # oy: oldingi oyning shuncha kuni bilan solishtiriladi
    pme = min(pms + elapsed + timedelta(days=1), ms)
    periods = {
        "today": _period(db, t1, t2, t1 - timedelta(days=1), t1, loc),
        "yesterday": _period(db, t1 - timedelta(days=1), t1, t1 - timedelta(days=2), t1 - timedelta(days=1), loc),
        "week": _period(db, D(ws), t2, D(ws) - timedelta(days=7), t2 - timedelta(days=7), loc),
        "month": _period(db, D(ms), t2, D(pms), D(pme), loc),
    }
    is_admin = user.role == "admin"
    if not is_admin:
        for v in periods.values():
            v.pop("profit", None); v["prev"].pop("profit", None); v["change"].pop("profit", None)
    else:
        rng = {"today": (t1, t2), "yesterday": (t1 - timedelta(days=1), t1), "week": (D(ws), t2), "month": (D(ms), t2)}
        for k, (a, b) in rng.items():
            ex = _expenses(db, a, b, loc)["cash_out"]
            periods[k]["expenses"], periods[k]["net"] = ex, periods[k]["profit"] - ex
    t30 = t2 - timedelta(days=30)
    top = _by_product(db, t30, t2, loc)[:10]
    tot = sum(x["total"] for x in top) or 1
    for i, x in enumerate(top, 1):
        x.update(rank=i, velocity=round(x["qty"] / 30, 3), share=round(x["total"] * 100 / tot, 1))
        if not is_admin:
            x.pop("profit", None)
    stock = _stock_rows(db, loc, _sold_qty(db, t2 - timedelta(days=14), t2, loc), 14)
    daily = _series(db, t2 - timedelta(days=30), t2, loc, "day")
    weekly = _series(db, D(ws) - timedelta(weeks=11), t2, loc, "week")
    m0 = date(ms.year - (1 if ms.month <= 11 else 0), (ms.month - 12) % 12 + 1, 1)   # 11 oy oldingi oyning 1-kuni
    monthly = _series(db, D(m0), t2, loc, "month")
    return {
        "location": loc, "periods": periods, "top": top,
        "stock": {"products": len(stock), "kg": round(sum(x["stock"] for x in stock if x["unit"] == "kg" and x["stock"] > 0), 3),
                  "pcs": round(sum(x["stock"] for x in stock if x["unit"] != "kg" and x["stock"] > 0), 3),
                  "value": sum(x["value"] for x in stock) if is_admin else None,
                  "out": [x for x in stock if x["status"] == "out"][:20],
                  "low": [x for x in stock if x["status"] == "low"][:20],
                  "fast": sorted([x for x in stock if x["status"] == "fast"], key=lambda x: x["days_left"])[:20],
                  "out_count": sum(x["status"] == "out" for x in stock), "low_count": sum(x["status"] == "low" for x in stock),
                  "fast_count": sum(x["status"] == "fast" for x in stock)},
        "charts": {"day": {"rows": daily, "growth": _growth(daily)}, "week": {"rows": weekly, "growth": _growth(weekly)},
                   "month": {"rows": monthly, "growth": _growth(monthly)}},
        "total_debt": _total_debt(db),
    }


@router.get("/stats")
def stats(date_from: str | None = None, date_to: str | None = None, location: str = "", group: str = "",
          product_id: int | None = None, db: Session = Depends(get_db), _=Depends(admin_only)):
    """Statistika sahifasi: tanlangan oraliq bo'yicha hammasi (oldingi teng davr bilan solishtirib)."""
    loc = location
    if loc:
        loc_check(loc)
    d1, d2 = period(date_from, date_to, 29)
    if d2 <= d1:
        raise HTTPException(400, "Sana oralig'i noto'g'ri")
    days = (d2 - d1).days
    group = group if group in ("day", "week", "month") else ("day" if days <= 31 else "week" if days <= 180 else "month")
    p1 = d1 - timedelta(days=days)
    cur, prev = _summary(db, d1, d2, loc), _summary(db, p1, d1, loc)
    by_prod = _by_product(db, d1, d2, loc)
    tot = sum(x["total"] for x in by_prod) or 1
    prev_rank = {x["product_id"]: i for i, x in enumerate(_by_product(db, p1, d1, loc), 1)}
    for i, x in enumerate(by_prod, 1):
        x.update(rank=i, prev_rank=prev_rank.get(x["product_id"]), velocity=round(x["qty"] / days, 3),
                 share=round(x["total"] * 100 / tot, 1))
    sold = {x["product_id"]: x for x in by_prod}
    actives = list(db.scalars(select(Product).where(Product.is_active)))
    least = sorted(({"product_id": p.id, "name": p.name, "unit": p.unit, "qty": sold[p.id]["qty"] if p.id in sold else 0.0,
                     "total": sold[p.id]["total"] if p.id in sold else 0} for p in actives), key=lambda x: (x["total"], x["qty"]))[:10]
    series = _series(db, d1, d2, loc, group)
    out = {"from": d1.date().isoformat(), "to": (d2 - timedelta(days=1)).isoformat(), "days": days, "group": group,
           "summary": cur, "prev": prev,
           "change": {k: _pct(cur[k], prev[k]) for k in ("revenue", "count", "avg_check", "profit", "kg_sold")},
           "series": series, "growth": _growth(series),
           "top": by_prod[:10], "least": least, "by_product": by_prod,
           "stock": _stock_rows(db, loc, {k: v["qty"] for k, v in sold.items()}, days),
           "by_user": _by_user(db, d1, d2, loc), "by_day": _by_day(db, d1, d2, loc), "total_debt": _total_debt(db)}
    ex = _expenses(db, d1, d2, loc)
    out["expenses"], out["net"] = ex, cur["profit"] - ex["cash_out"]
    out["prev_net"] = prev["profit"] - _expenses(db, p1, d1, loc)["cash_out"]
    if product_id:
        p = db.get(Product, product_id)
        if not p:
            raise HTTPException(404, "Tovar topilmadi")
        out["product"] = {"id": p.id, "name": p.name, "unit": p.unit, "series": _series(db, d1, d2, loc, group, product_id)}
    return out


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
        ["Tushum", s["revenue"]], ["Naqd", s["cash"]], ["Karta", s["card"]], ["Bank o'tkazmasi", s["transfer"]],
        ["Boshqa (Click, Payme)", s["other"]], ["Qarzga", s["debt"]],
        ["Chegirma", s["discount"]], ["Tannarx", s["cost"]], ["Foyda", s["profit"]],
        ["Qarz to'lovi (naqd)", s["debt_paid_cash"]], ["Qarz to'lovi (karta)", s["debt_paid_card"]],
        ["Qarz to'lovi (o'tkazma)", s["debt_paid_transfer"]], ["Qarz to'lovi (boshqa)", s["debt_paid_other"]],
        ["Sotilgan kg", s["kg_sold"]], ["Umumiy qarzdorlik", _total_debt(db)]], first=True)
    sales = db.scalars(select(Sale).where(Sale.created_at >= d1, Sale.created_at < d2).order_by(Sale.id))
    sheet("Cheklar", ["Chek", "Joy", "Sana", "Sotuvchi", "Xaridor", "Tovarlar", "Jami", "Chegirma", "Naqd", "Karta",
                      "O'tkazma", "Boshqa", "Qarz", "Holat", "UUID"],
          [[x.no or x.id, "Sklad" if x.location == "sklad" else "Do'kon", x.created_at.strftime("%d.%m.%Y %H:%M"),
            x.user.full_name or x.user.username if x.user else "",
            x.customer.name if x.customer else "", ", ".join(f"{i.name} {float(i.qty):g}" for i in x.items),
            x.total, x.discount, x.paid_cash, x.paid_card, x.paid_transfer or 0, x.paid_other or 0, x.debt,
            "Bekor" if x.status == "void" else "Bajarildi", x.uid] for x in sales])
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
    names = dict(db.execute(select(Customer.id, Customer.name)).all())
    sheet("Qarz to'lovlari", ["Sana", "Xaridor", "Naqd", "Karta", "O'tkazma", "Boshqa", "Izoh", "Holat"],
          [[p.created_at.strftime("%d.%m.%Y %H:%M"), names.get(p.customer_id, p.customer_id), p.cash, p.card,
            p.transfer or 0, p.other or 0, p.note, "Bekor: " + (p.void_reason or "") if p.status == "void" else "Bajarildi"]
           for p in pays])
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
