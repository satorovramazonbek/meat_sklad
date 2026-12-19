from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import WRITE_LOCK, get_db, locked
from ..models import LOCATIONS, Product, StockMove, User, new_uid
from ..services import events
from ..services import settings as st
from ..security import current_user, intake_only, loc_guard, mover, staff_only, user_loc
from ..config import ONLY_LOC
from .common import add_stock, loc_check, period, product_out, seller_view, stock_of, to_qty

router = APIRouter(prefix="/api/stock", tags=["stock"])

KINDS = {"in": "Kirim", "sale": "Sotuv", "void": "Bekor qilingan sotuv", "writeoff": "Hisobdan chiqarish",
         "adjust": "Inventarizatsiya", "transfer": "Ko'chirish", "produce": "Tayyorlash",
         "produce_void": "Tayyorlash bekor qilindi"}


class StockIn(BaseModel):
    product_id: int
    qty: float
    cost_price: int | None = None
    price: int | None = None          # yangi sotish narxi (tovar yana kelganda narx o'zgargan bo'lsa)
    supplier: str = ""
    note: str = ""
    location: str = "shop"


class ProduceItem(BaseModel):
    product_id: int
    qty: float


class ProduceIn(BaseModel):
    """Tayyorlash: do'kon xom ashyosidan yarim tayyor mahsulot (masalan, 2 kg mol go'shti -> katlet)."""
    output_id: int
    output_qty: float
    inputs: list[ProduceItem]
    note: str = ""
    location: str = "shop"
    unit_cost: int | None = None   # 1 birlik tannarxi qo'lda (bo'sh — xom ashyodan hisoblanadi)


class WriteOff(BaseModel):
    product_id: int
    qty: float
    note: str = ""
    location: str = "shop"


class Adjust(BaseModel):
    product_id: int
    actual: float
    note: str = ""
    location: str = "shop"


class TransferIn(BaseModel):
    product_id: int
    qty: float
    from_loc: str = "sklad"
    to_loc: str = "shop"
    receiver: str = ""      # kim olib ketdi (haydovchi, xodim)
    note: str = ""


def _pdata(p: Product, q, loc: str) -> dict:
    return {"product_id": p.id, "product_uid": p.uid, "name": p.name, "unit": p.unit, "quantity": float(q),
            "location": loc, "stock_after": float(stock_of(p, loc))}


def _price_event(db, p: Product, old: int, user, loc: str = "shop"):
    events.emit(db, "product.price_changed", ref=p.uid, location=loc, user=user, amount=p.price,
                title=f"Narx o'zgardi: {p.name} {old:,} → {p.price:,}".replace(",", " "),
                data={"product_id": p.id, "name": p.name, "unit": p.unit, "old_price": old, "new_price": p.price})


def _product(db: Session, pid: int) -> Product:
    p = db.get(Product, pid, with_for_update={"of": Product})
    if not p:
        raise HTTPException(404, "Tovar topilmadi")
    return p


@router.post("/in")
@locked
def stock_in(data: StockIn, db: Session = Depends(get_db), user: User = Depends(intake_only)):
    p = _product(db, data.product_id)
    q = to_qty(data.qty, p.unit)
    if q <= 0:
        raise HTTPException(400, "Miqdor 0 dan katta bo'lsin")
    loc = loc_check(data.location)
    loc_guard(user, loc)
    cost = p.cost_price if data.cost_price is None else int(data.cost_price)
    old = max(Decimal(p.stock) + Decimal(p.wh_stock or 0), Decimal(0))
    if old + q > 0:  # o'rtacha tannarx (do'kon + sklad)
        p.cost_price = int(((old * p.cost_price) + q * cost) / (old + q))
    if data.price is not None and user.role == "keeper":
        data.price = None          # omborchi sotish narxini o'zgartirmaydi (faqat egasi/mudir)
    if data.price is not None:
        if data.price < 0:
            raise HTTPException(400, "Narx manfiy bo'lmaydi")
        pass
    old_price = p.price
    if data.price is not None:
        p.price = int(data.price)
    add_stock(p, loc, q)
    mv = StockMove(product_id=p.id, kind="in", qty=q, cost_price=cost, supplier=data.supplier.strip(),
                   note=data.note.strip(), user_id=user.id, location=loc)
    db.add(mv)
    db.flush()
    events.emit(db, "stock.in", ref=mv.uid, location=loc, user=user, amount=int(q * cost),
                title=f"Kirim: {p.name} +{float(q):g} {'kg' if p.unit == 'kg' else 'dona'}",
                data={**_pdata(p, q, loc), "cost_price": cost, "price": p.price, "total_cost": int(q * cost),
                      "supplier": mv.supplier, "note": mv.note})
    if p.price != old_price:
        _price_event(db, p, old_price, user, loc)
    db.commit()
    return product_out(p)


@router.post("/writeoff")
@locked
def write_off(data: WriteOff, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    p = _product(db, data.product_id)
    q = to_qty(data.qty, p.unit)
    loc = loc_check(data.location)
    loc_guard(user, loc)
    if q <= 0 or q > stock_of(p, loc):
        raise HTTPException(400, f"Miqdor 0 dan katta va qoldiqdan ({float(stock_of(p, loc)):g}) oshmasin")
    add_stock(p, loc, -q)
    mv = StockMove(product_id=p.id, kind="writeoff", qty=-q, cost_price=p.cost_price,
                   note=data.note.strip() or "Hisobdan chiqarildi", user_id=user.id, location=loc)
    db.add(mv)
    db.flush()
    events.emit(db, "stock.out", ref=mv.uid, location=loc, user=user, amount=int(q * p.cost_price),
                title=f"Chiqim: {p.name} −{float(q):g} {'kg' if p.unit == 'kg' else 'dona'}",
                data={**_pdata(p, q, loc), "note": mv.note})
    db.commit()
    return product_out(p)


@router.post("/adjust")
@locked
def adjust(data: Adjust, db: Session = Depends(get_db), user: User = Depends(staff_only)):
    p = _product(db, data.product_id)
    actual = to_qty(data.actual, p.unit)
    if actual < 0:
        raise HTTPException(400, "Haqiqiy qoldiq manfiy bo'lmaydi")
    loc = loc_check(data.location)
    loc_guard(user, loc)
    diff = actual - stock_of(p, loc)
    if diff:
        add_stock(p, loc, diff)
        mv = StockMove(product_id=p.id, kind="adjust", qty=diff, cost_price=p.cost_price,
                       note=data.note.strip() or "Inventarizatsiya", user_id=user.id, location=loc)
        db.add(mv)
        db.flush()
        events.emit(db, "stock.adjust", ref=mv.uid, location=loc, user=user, amount=int(diff * p.cost_price),
                    title=f"Qoldiq tuzatildi: {p.name} {'+' if diff > 0 else ''}{float(diff):g}",
                    data={**_pdata(p, diff, loc), "actual": float(actual), "note": mv.note})
        db.commit()
    return product_out(p)


@router.post("/transfer")
@locked
def transfer(data: TransferIn, db: Session = Depends(get_db), user: User = Depends(mover)):
    """Ko'chirish: odatda skladdan do'konga. Ikki harakat bitta `ref` bilan bog'lanadi."""
    p = _product(db, data.product_id)
    src = loc_check(data.from_loc)
    dst = data.to_loc if ONLY_LOC else loc_check(data.to_loc)   # alohida bazada do'kon — faqat "qayerga" yozuvi
    if dst not in LOCATIONS:
        raise HTTPException(400, "Joylashuv noto'g'ri (shop yoki sklad)")
    if src == dst:
        raise HTTPException(400, "Qayerdan va qayerga bir xil bo'lmasin")
    if user.role == "seller":   # sotuvchining «Sklad» bo'limi: skladdagi tovarni do'konga beradi
        if not (src == "sklad" and dst == "shop"):
            raise HTTPException(403, "Sotuvchi faqat skladdan do'konga bera oladi")
    else:
        loc_guard(user, src)
    q = to_qty(data.qty, p.unit)
    if q <= 0:
        raise HTTPException(400, "Miqdor 0 dan katta bo'lsin")
    if q > stock_of(p, src) and not st.get_all(db).get("allow_negative_stock"):
        raise HTTPException(400, f"{LOCATIONS[src]}da yetarli emas: qoldiq {float(stock_of(p, src)):g}")
    ref = new_uid()
    who = data.receiver.strip()[:120]
    if ONLY_LOC:
        # Do'konning bazasi alohida: skladdan ayiriladi, tarixda "Do'konga ... berildi" qoladi, do'kon qoldig'iga tegilmaydi
        u = "kg" if p.unit == "kg" else "dona"
        note = f"{LOCATIONS[dst]}ga {float(q):g} {u} berildi" + (f" · {data.note.strip()}" if data.note.strip() else "")
        add_stock(p, src, -q)
        db.add(StockMove(product_id=p.id, kind="transfer", qty=-q, cost_price=p.cost_price, note=note,
                         user_id=user.id, location=src, ref=ref, supplier=who))
        events.emit(db, "stock.transfer", ref=ref, location=src, user=user, amount=int(q * p.cost_price), title=note,
                    data={**_pdata(p, q, src), "from": src, "to": dst, "receiver": who})
        db.commit()
        return product_out(p)
    u = "kg" if p.unit == "kg" else "dona"
    note = f"{LOCATIONS[dst]}ga {float(q):g} {u} berildi" + (f" · {data.note.strip()}" if data.note.strip() else "")
    add_stock(p, src, -q)
    add_stock(p, dst, q)
    db.add(StockMove(product_id=p.id, kind="transfer", qty=-q, cost_price=p.cost_price, note=note,
                     user_id=user.id, location=src, ref=ref, supplier=who))
    db.add(StockMove(product_id=p.id, kind="transfer", qty=q, cost_price=p.cost_price, note=note,
                     user_id=user.id, location=dst, ref=ref, supplier=who))
    events.emit(db, "stock.transfer", ref=ref, location=src, user=user, amount=int(q * p.cost_price),
                title=f"{p.name}: {note}", data={**_pdata(p, q, src), "from": src, "to": dst, "receiver": who})
    db.commit()
    return product_out(p)


@router.post("/produce")
def produce(data: ProduceIn, db: Session = Depends(get_db), user: User = Depends(intake_only)):
    """Eski manzil (bot va eski sahifalar uchun) — Ishlab chiqarish moduliga yo'naltiriladi."""
    from .productions import InputIn, ProductionIn, create_production
    with WRITE_LOCK:
        pr = create_production(db, user, ProductionIn(output_id=data.output_id, output_qty=data.output_qty,
                                                      inputs=[InputIn(product_id=i.product_id, qty=i.qty) for i in data.inputs],
                                                      location=data.location, note=data.note, unit_cost=data.unit_cost))
        return {"product": product_out(db.get(Product, pr.output_id)), "unit_cost": pr.unit_cost,
                "total_cost": pr.total_cost, "production_id": pr.id, "no": pr.no}


def _kind_text(m) -> str:
    if m.kind == "transfer":   # ko'chirish: chiqqan joyda «Do'konga berildi», kelgan joyda «Skladdan keldi»
        other = "shop" if m.location == "sklad" else "sklad"
        return f"{LOCATIONS[other]}ga berildi" if m.qty < 0 else f"{LOCATIONS[other]}dan keldi"
    return KINDS.get(m.kind, m.kind)


@router.get("/moves")
def moves(product_id: int | None = None, kind: str = "", location: str = "", date_from: str | None = None,
          date_to: str | None = None, limit: int = 500, db: Session = Depends(get_db),
          user: User = Depends(current_user)):
    if not (user.role == "seller" and location == "sklad"):   # sotuvchi «Sklad» bo'limida sklad tarixini ko'radi
        location = user_loc(user, location)
    d1, d2 = period(date_from, date_to, 30)
    stmt = select(StockMove).where(StockMove.created_at >= d1, StockMove.created_at < d2)
    if product_id:
        stmt = stmt.where(StockMove.product_id == product_id)
    if kind:
        stmt = stmt.where(StockMove.kind == kind)
    if location:
        stmt = stmt.where(StockMove.location == loc_check(location))
    rows = db.scalars(stmt.order_by(StockMove.created_at.desc(), StockMove.id.desc()).limit(min(limit, 5000)))
    return seller_view(user, [{"id": m.id, "created_at": m.created_at.isoformat(timespec="seconds"),
             "product_id": m.product_id, "product": m.product.name, "unit": m.product.unit,
             "kind": m.kind, "kind_text": _kind_text(m), "qty": float(m.qty),
             "location": m.location or "shop", "location_text": LOCATIONS.get(m.location or "shop"),
             "cost_price": m.cost_price, "sum": int(abs(m.qty) * m.cost_price),
             "supplier": m.supplier, "receiver": m.supplier if m.kind == "transfer" else "", "note": m.note, "sale_id": m.sale_id, "sale_no": m.sale.no if m.sale else None,
             "user": (m.user.full_name or m.user.username) if m.user else ""} for m in rows])
