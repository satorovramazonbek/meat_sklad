"""Ishlab chiqarish: do'kondagi xom ashyodan (go'sht, kg) yarim tayyor mahsulot (kotlet, dona) tayyorlash.

* Yarim tayyor mahsulot — Product.semi=True, faqat DONA. Sotuv narxi oldindan belgilanadi, tayyorlashda o'zgarmaydi.
* Bitta operatsiya: bir nechta xom ashyo (har biri qoldiqdan ayiriladi) -> N dona tayyor mahsulot (kirim).
  Miqdorlarni foydalanuvchi kiritadi, tizim taxmin qilmaydi.
* Tannarx: sarflangan xom ashyo qiymati (har birining o'rtacha tannarxi × miqdori) / dona soni.
* Bekor qilish (faqat egasi): xom ashyo qaytadi, tayyor mahsulot ayiriladi — teskari harakatlar bilan, tarix o'chmaydi.
"""
from datetime import datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import APP_MODE
from ..db import WRITE_LOCK, get_db
from ..models import LOCATIONS, Product, Production, Sale, SaleItem, StockMove, User, new_uid
from ..security import admin_only, current_user, intake_only, loc_guard, producer, user_loc
from ..services import events
from ..services import settings as st
from .common import add_stock, loc_check, period, product_out, seller_view, stock_of, to_qty

router = APIRouter(prefix="/api/productions", tags=["productions"])


class InputIn(BaseModel):
    product_id: int
    qty: float


class ProductionIn(BaseModel):
    output_id: int
    output_qty: float
    inputs: list[InputIn]
    location: str = "shop"
    out_location: str = ""          # tayyor mahsulot qayerga (masalan: xom ashyo skladdan, kotlet do'konga)
    note: str = ""
    unit_cost: int | None = None    # 1 dona tannarxi qo'lda (bo'sh — xom ashyodan hisoblanadi)


class VoidIn(BaseModel):
    reason: str = ""


def _unit(p) -> str:
    return "kg" if p.unit == "kg" else "dona"


def _inputs(db: Session, pr: Production) -> list[StockMove]:
    """Operatsiyada sarflangan xom ashyo (bekor qilish harakatlari kirmaydi)."""
    return list(db.scalars(select(StockMove).where(StockMove.ref == pr.uid, StockMove.kind == "produce",
                                                   StockMove.qty < 0).order_by(StockMove.id)))


def production_out(db: Session, pr: Production, full: bool = False) -> dict:
    ins = _inputs(db, pr)
    d = {"id": pr.id, "no": pr.no or str(pr.id), "created_at": pr.created_at.isoformat(timespec="seconds"),
         "output_id": pr.output_id, "output": pr.output.name if pr.output else pr.output_name,
         "output_qty": float(pr.output_qty), "unit": pr.output.unit if pr.output else "dona",
         "total_cost": pr.total_cost, "unit_cost": pr.unit_cost, "price": pr.price,
         "profit_per_unit": pr.price - pr.unit_cost, "location": pr.location or "shop", "note": pr.note,
         "status": pr.status, "user": (pr.user.full_name or pr.user.username) if pr.user else "",
         "inputs_text": ", ".join(f"{m.product.name} {float(-m.qty):g} {_unit(m.product)}" for m in ins if m.product)}
    if full:
        d["inputs"] = [{"product_id": m.product_id, "name": m.product.name if m.product else "—",
                        "unit": m.product.unit if m.product else "kg", "qty": float(-m.qty), "cost_price": m.cost_price,
                        "sum": int((-m.qty) * m.cost_price)} for m in ins]
        d["voided_at"] = pr.voided_at.isoformat(timespec="seconds") if pr.voided_at else None
        d["void_reason"] = pr.void_reason
        d["void_user"] = (pr.void_user.full_name or pr.void_user.username) if pr.void_user else ""
        d["moves"] = [{"name": m.product.name if m.product else "—", "unit": m.product.unit if m.product else "kg",
                       "qty": float(m.qty), "kind": m.kind, "note": m.note,
                       "created_at": m.created_at.isoformat(timespec="seconds"),
                       "user": (m.user.full_name or m.user.username) if m.user else ""}
                      for m in db.scalars(select(StockMove).where(StockMove.ref == pr.uid).order_by(StockMove.id))]
    return d


def create_production(db: Session, user: User, data: ProductionIn) -> Production:
    """Yagona yo'l: /api/productions va eski /api/stock/produce shu yerga keladi. Chaqiruvchi WRITE_LOCK ichida."""
    loc = loc_check(data.location)
    oloc = loc_check(data.out_location) if data.out_location else loc
    if user.role != "seller":       # sotuvchi skladdan ham beradi («Sklad» bo'limi)
        loc_guard(user, loc)
    out = db.get(Product, data.output_id)
    if not out or not out.is_active:
        raise HTTPException(404, "Yarim tayyor mahsulot topilmadi yoki faol emas")
    if not out.semi:
        raise HTTPException(400, f"«{out.name}» yarim tayyor mahsulot emas. Avval «Ishlab chiqarish → Yarim tayyor "
                                 "mahsulotlar» bo'limida yarating")
    if out.unit != "dona":
        raise HTTPException(400, f"«{out.name}» dona hisobida bo'lishi kerak")
    oq = to_qty(data.output_qty, "dona")
    if oq <= 0:
        raise HTTPException(400, f"Nechta {out.name} tayyorlanganini kiriting")
    if not data.inputs:
        raise HTTPException(400, "Nimadan tayyorlanganini kiriting (masalan, mol go'shti 2 kg)")
    allow_neg = st.get_all(db).get("allow_negative_stock")
    used, seen, short = [], set(), []
    for it in data.inputs:
        p = db.get(Product, it.product_id)
        if not p:
            raise HTTPException(404, "Xom ashyo topilmadi")
        if p.id == out.id:
            raise HTTPException(400, "Mahsulot o'zidan tayyorlanmaydi")
        if p.id in seen:
            raise HTTPException(400, f"«{p.name}» ikki marta yozilgan — miqdorini bitta qatorga jamlang")
        seen.add(p.id)
        q = to_qty(it.qty, p.unit)
        if q <= 0:
            raise HTTPException(400, f"«{p.name}» miqdorini kiriting")
        if q > stock_of(p, loc) and not allow_neg:
            short.append(f"«{p.name}»: kerak {float(q):g} {_unit(p)}, qoldiq {float(stock_of(p, loc)):g} {_unit(p)}")
        used.append((p, q))
    if short:   # hammasi tekshiriladi, birortasi yetmasa — hech narsa yozilmaydi
        raise HTTPException(400, f"{LOCATIONS[loc]}da xom ashyo yetarli emas: " + "; ".join(short))
    total = sum((q * p.cost_price for p, q in used), Decimal(0))
    unit_cost = int((total / oq).quantize(Decimal(1)))
    if data.unit_cost is not None:
        if data.unit_cost < 0:
            raise HTTPException(400, "Tannarx manfiy bo'lmasin")
        unit_cost = int(data.unit_cost)
    pr = Production(uid=new_uid(), output_id=out.id, output_name=out.name, output_qty=oq, total_cost=int(total),
                    unit_cost=unit_cost, price=out.price, location=loc, out_location=oloc if oloc != loc else "",
                    note=data.note.strip()[:255],
                    user_id=user.id)
    db.add(pr)
    db.flush()
    pr.no = ("T" if APP_MODE == "server" else "") + str(pr.id)
    note = data.note.strip()
    for p, q in used:
        add_stock(p, loc, -q)
        db.add(StockMove(product_id=p.id, kind="produce", qty=-q, cost_price=p.cost_price, ref=pr.uid, user_id=user.id,
                         location=loc, note=f"{out.name} uchun olindi (№ {pr.no})" + (f" · {note}" if note else "")))
    old = max(Decimal(out.stock) + Decimal(out.wh_stock or 0), Decimal(0))
    out.cost_price = int(((old * out.cost_price) + oq * unit_cost) / (old + oq))   # o'rtacha tannarx; sotuv narxi o'zgarmaydi
    add_stock(out, oloc, oq)
    src = ", ".join(f"{p.name} {float(q):g} {_unit(p)}" for p, q in used)
    db.add(StockMove(product_id=out.id, kind="produce", qty=oq, cost_price=unit_cost, ref=pr.uid, user_id=user.id,
                     location=oloc, note=f"Tayyorlandi (№ {pr.no}): {src}" + (f" · {LOCATIONS[loc]}dan olindi" if oloc != loc else "")
                     + (f" · {note}" if note else "")))
    events.emit(db, "production.created", ref=pr.uid, location=loc, user=user, amount=int(total),
                title=f"Tayyorlandi № {pr.no}: {out.name} +{float(oq):g} {_unit(out)}",
                data={"production_uid": pr.uid, "no": pr.no, "from": loc, "to": oloc,
                      "output": {"product_id": out.id, "name": out.name, "quantity": float(oq), "unit": out.unit,
                                 "stock_after": float(stock_of(out, oloc))},
                      "inputs": [{"product_id": p.id, "name": p.name, "quantity": float(q), "unit": p.unit,
                                  "cost_price": p.cost_price, "stock_after": float(stock_of(p, loc))} for p, q in used],
                      "total_cost": int(total), "unit_cost": unit_cost, "price": out.price, "note": note})
    db.commit()
    db.refresh(pr)
    return pr


@router.post("")
def add_production(data: ProductionIn, db: Session = Depends(get_db), user: User = Depends(producer)):
    with WRITE_LOCK:
        pr = create_production(db, user, data)
        return seller_view(user, {**production_out(db, pr, full=True), "product": product_out(db.get(Product, pr.output_id))})


@router.get("")
def list_productions(date_from: str | None = None, date_to: str | None = None, location: str = "",
                     product_id: int | None = None, status: str = "", limit: int = 500,
                     db: Session = Depends(get_db), user: User = Depends(intake_only)):
    d1, d2 = period(date_from, date_to, 29)
    q = select(Production).where(Production.created_at >= d1, Production.created_at < d2)
    loc = user_loc(user, location)
    if loc:
        q = q.where(Production.location == loc_check(loc))
    if product_id:
        q = q.where(Production.output_id == product_id)
    if status in ("done", "void"):
        q = q.where(Production.status == status)
    rows = list(db.scalars(q.order_by(Production.created_at.desc(), Production.id.desc()).limit(min(limit, 2000))))
    done = [r for r in rows if r.status == "done"]
    return {"items": [production_out(db, r) for r in rows],
            "totals": {"count": len(done), "qty": float(sum((r.output_qty for r in done), Decimal(0))),
                       "cost": sum(r.total_cost for r in done)}}


@router.get("/report")
def report(date_from: str | None = None, date_to: str | None = None, location: str = "",
           db: Session = Depends(get_db), user: User = Depends(intake_only)):
    """Har bir yarim tayyor mahsulot: tayyorlangan / sotilgan dona, tannarx, tushum, yalpi foyda, qoldiq."""
    d1, d2 = period(date_from, date_to, 29)
    loc = user_loc(user, location)
    if loc:
        loc_check(loc)
    is_admin = user.role == "admin"
    semis = list(db.scalars(select(Product).where(Product.semi).order_by(Product.name)))
    pq = select(Production.output_id, func.sum(Production.output_qty), func.sum(Production.total_cost),
                func.count(Production.id)).where(Production.status == "done", Production.created_at >= d1,
                                                 Production.created_at < d2).group_by(Production.output_id)
    sq = select(SaleItem.product_id, func.sum(SaleItem.qty), func.sum(SaleItem.total),
                func.sum(SaleItem.qty * SaleItem.cost_price)).join(Sale).where(
        Sale.status == "done", Sale.created_at >= d1, Sale.created_at < d2).group_by(SaleItem.product_id)
    if loc:
        pq, sq = pq.where(Production.location == loc), sq.where(Sale.location == loc)
    made = {pid: (q, c, n) for pid, q, c, n in db.execute(pq)}
    sold = {pid: (q, t, c) for pid, q, t, c in db.execute(sq)}
    rows = []
    for p in semis:
        mq, mc, mn = made.get(p.id, (0, 0, 0))
        sqty, stot, scost = sold.get(p.id, (0, 0, 0))
        r = {"product_id": p.id, "name": p.name, "price": p.price, "is_active": p.is_active,
             "stock": float(stock_of(p, loc) if loc else Decimal(p.stock) + Decimal(p.wh_stock or 0)),
             "made_qty": float(mq or 0), "made_count": int(mn or 0), "made_cost": int(mc or 0),
             "avg_unit_cost": int(Decimal(mc or 0) / Decimal(mq)) if mq else p.cost_price,
             "sold_qty": float(sqty or 0), "revenue": int(stot or 0)}
        if is_admin:
            r["cost_price"] = p.cost_price
            r["sold_cost"] = int(scost or 0)
            r["profit"] = int((stot or 0) - (scost or 0))
            r["margin_per_unit"] = p.price - r["avg_unit_cost"]
        rows.append(r)
    tot = {k: sum(r.get(k, 0) for r in rows) for k in ("made_qty", "made_cost", "sold_qty", "revenue", "sold_cost", "profit")}
    if not is_admin:
        tot.pop("sold_cost"); tot.pop("profit")
    return {"from": d1.date().isoformat(), "to": (d2 - timedelta(days=1)).isoformat(), "items": rows, "totals": tot}


@router.get("/{pid}")
def get_production(pid: int, db: Session = Depends(get_db), user: User = Depends(producer)):
    pr = db.get(Production, pid)
    if not pr:
        raise HTTPException(404, "Operatsiya topilmadi")
    if user.location and user.role != "seller" and pr.location != user.location:
        raise HTTPException(403, "Bu operatsiya boshqa joyga tegishli")
    return seller_view(user, production_out(db, pr, full=True))


@router.post("/{pid}/void")
def void_production(pid: int, data: VoidIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    """Bekor qilish: tayyor mahsulot qoldiqdan ayiriladi, xom ashyo qaytadi. Tayyor mahsulot sotilib ketgan
    (qoldiq yetmaydi) bo'lsa — bekor qilinmaydi: aks holda qoldiq manfiy bo'lib, hisob buziladi."""
    with WRITE_LOCK:
        pr = db.get(Production, pid)
        if not pr:
            raise HTTPException(404, "Operatsiya topilmadi")
        if pr.status == "void":
            raise HTTPException(400, "Bu operatsiya allaqachon bekor qilingan")
        if not data.reason.strip():
            raise HTTPException(400, "Bekor qilish sababini yozing")
        loc = pr.location or "shop"
        oloc = pr.out_location or loc
        out = db.get(Product, pr.output_id) if pr.output_id else None
        if out is None:
            raise HTTPException(400, "Tayyor mahsulot o'chirib yuborilgan — bekor qilib bo'lmaydi")
        if stock_of(out, oloc) < pr.output_qty:
            raise HTTPException(400, f"{out.name}: {float(pr.output_qty):g} dona tayyorlangan, hozir {LOCATIONS[oloc]}da "
                                     f"{float(stock_of(out, oloc)):g} dona qolgan (qolgani sotilgan). Bekor qilib bo'lmaydi")
        reason = data.reason.strip()[:200]
        # tayyor mahsulot: qoldiq va o'rtacha tannarx ortga
        total = max(Decimal(out.stock) + Decimal(out.wh_stock or 0), Decimal(0))
        rest = total - pr.output_qty
        if rest > 0:
            out.cost_price = max(int((total * out.cost_price - pr.output_qty * pr.unit_cost) / rest), 0)
        add_stock(out, oloc, -pr.output_qty)
        db.add(StockMove(product_id=out.id, kind="produce_void", qty=-pr.output_qty, cost_price=pr.unit_cost, ref=pr.uid,
                         user_id=user.id, location=oloc, note=f"Tayyorlash № {pr.no} bekor qilindi: {reason}"))
        for m in _inputs(db, pr):
            p = db.get(Product, m.product_id)
            if not p:
                continue
            q = -m.qty
            have = max(Decimal(p.stock) + Decimal(p.wh_stock or 0), Decimal(0))
            p.cost_price = int((have * p.cost_price + q * m.cost_price) / (have + q))
            add_stock(p, loc, q)
            db.add(StockMove(product_id=p.id, kind="produce_void", qty=q, cost_price=m.cost_price, ref=pr.uid,
                             user_id=user.id, location=loc, note=f"Tayyorlash № {pr.no} bekor qilindi — qaytdi: {reason}"))
        pr.status, pr.voided_at, pr.void_user_id, pr.void_reason = "void", datetime.now(), user.id, reason
        events.emit(db, "production.voided", ref=pr.uid, location=loc, user=user, amount=pr.total_cost,
                    title=f"Tayyorlash № {pr.no} bekor qilindi: {pr.output_name}",
                    data={"production_uid": pr.uid, "no": pr.no, "output": pr.output_name,
                          "quantity": float(pr.output_qty), "reason": reason})
        db.commit()
        db.refresh(pr)
        return production_out(db, pr, full=True)
