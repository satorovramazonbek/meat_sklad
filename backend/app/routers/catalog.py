from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Category, Product, SaleItem, StockMove, User
from ..security import admin_only, current_user, intake_only, loc_guard
from ..services import events
from ..services import settings as st
from ..services.barcode import parse_weight_code
from ..config import ONLY_LOC
from .common import add_stock, loc_check, product_out, seller_view, to_qty

router = APIRouter(prefix="/api", tags=["catalog"])


class CategoryIn(BaseModel):
    name: str


@router.get("/categories")
def categories(db: Session = Depends(get_db), _=Depends(current_user)):
    rows = db.execute(select(Category, func.count(Product.id)).outerjoin(
        Product, (Product.category_id == Category.id) & Product.is_active).group_by(Category.id)
        .order_by(Category.name)).all()
    return [{"id": c.id, "name": c.name, "products": n} for c, n in rows]


@router.post("/categories")
def add_category(data: CategoryIn, db: Session = Depends(get_db), _=Depends(admin_only)):
    name = data.name.strip()
    if not name:
        raise HTTPException(400, "Nom kiriting")
    if db.scalar(select(Category).where(Category.name == name)):
        raise HTTPException(400, "Bunday kategoriya bor")
    c = Category(name=name)
    db.add(c)
    db.commit()
    return {"id": c.id, "name": c.name}


@router.put("/categories/{cid}")
def edit_category(cid: int, data: CategoryIn, db: Session = Depends(get_db), _=Depends(admin_only)):
    c = db.get(Category, cid)
    if not c or not data.name.strip():
        raise HTTPException(400, "Noto'g'ri")
    c.name = data.name.strip()
    db.commit()
    return {"id": c.id, "name": c.name}


@router.delete("/categories/{cid}")
def del_category(cid: int, db: Session = Depends(get_db), _=Depends(admin_only)):
    c = db.get(Category, cid)
    if c:
        db.delete(c)
        db.commit()
    return {"ok": True}


class ProductIn(BaseModel):
    name: str
    category_id: int | None = None
    unit: str = "kg"
    price: int = 0
    cost_price: int = 0
    min_stock: float = 0
    plu: int | None = None
    barcode: str = ""
    is_active: bool = True
    initial_stock: float = 0
    location: str = ""          # boshlang'ich qoldiq qayerga: shop | sklad (bo'sh — do'kon)
    semi: bool = False          # yarim tayyor mahsulot (oldindan yaratiladi, «Tayyorlash» bilan to'ldiriladi)


@router.get("/products")
def products(q: str = "", category_id: int | None = None, active: bool = True, semi: bool | None = None,
             all: bool = False, location: str = "", db: Session = Depends(get_db), user: User = Depends(current_user)):
    stmt = select(Product) if all else select(Product).where(Product.is_active == active)
    if location:   # faqat shu joyning tovarlari: shu yerga qo'shilgan yoki shu yerda harakati bo'lgan
        loc = loc_check(location)
        here = select(StockMove.id).where(StockMove.product_id == Product.id, StockMove.location == loc).exists()
        anywhere = select(StockMove.id).where(StockMove.product_id == Product.id).exists()
        stmt = stmt.where(or_(Product.home == loc, here, and_(Product.home == "", ~anywhere)))
    if semi is not None:
        stmt = stmt.where(Product.semi == semi)
    if q.strip():
        like = f"%{q.strip()}%"
        conds = [Product.name.ilike(like), Product.barcode == q.strip()]
        if q.strip().isdigit():
            conds.append(Product.plu == int(q.strip()))
        stmt = stmt.where(or_(*conds))
    if category_id:
        stmt = stmt.where(Product.category_id == category_id)
    return seller_view(user, [product_out(p) for p in db.scalars(stmt.order_by(Product.name))])


@router.get("/products/next-plu")
def next_plu(db: Session = Depends(get_db), _=Depends(current_user)):
    return {"plu": (db.scalar(select(func.max(Product.plu))) or 0) + 1}


@router.get("/products/scan/{code}")
def scan(code: str, db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Skaner kodi: tarozi yorlig'i (og'irlik bilan) yoki tovarning o'z shtrix-kodi / PLU."""
    code = code.strip()
    conf = st.get_all(db)
    prefix = str(conf.get("weight_prefix", "22"))
    # Sozlamadagi prefiks — dasturning o'z yorliqlari (mahsulot har doim avtomatik).
    # Boshqa 20..29 — tarozi yorlig'i: sukut bo'yicha faqat kilo olinadi, mahsulotni sotuvchi tanlaydi.
    own = parse_weight_code(code, prefix)
    parsed = own or (parse_weight_code(code, code[:2]) if code[:1] == "2" else None)
    if parsed and not own and not conf.get("scale_auto_product"):
        if parsed[1] > 0:
            return {"product": None, "weight": parsed[1] / 1000, "plu": parsed[0], "from_label": True}
        parsed = None
    if parsed:
        plu, value = parsed
        p = db.scalar(select(Product).where(Product.plu == plu)) if plu else None
        if p:
            qty = value / 1000 if p.unit == "kg" else value
            return seller_view(user, {"product": product_out(p), "qty": qty, "from_label": True})
    p = db.scalar(select(Product).where(Product.barcode == code))
    if not p and code.isdigit() and len(code) <= 5:
        p = db.scalar(select(Product).where(Product.plu == int(code)))
    if not p and parsed and parsed[1] > 0:
        # Tarozi faqat og'irlik bergan (PLU 00000 yoki bazada yo'q): mahsulotni kassada tanlaydi
        return {"product": None, "weight": parsed[1] / 1000, "plu": parsed[0], "from_label": True}
    if not p:
        raise HTTPException(404, f"«{code}» kodli tovar topilmadi")
    return seller_view(user, {"product": product_out(p), "qty": None, "from_label": False})


def _check_unique(db: Session, p: Product, data: ProductIn):
    if data.unit not in ("kg", "dona"):
        raise HTTPException(400, "O'lchov birligi kg yoki dona bo'lishi kerak")
    if data.semi and data.unit != "dona":
        raise HTTPException(400, "Yarim tayyor mahsulot faqat DONA hisobida yuritiladi va sotiladi")
    if p.id and bool(p.semi) != bool(data.semi) and db.scalar(
            select(func.count(StockMove.id)).where(StockMove.product_id == p.id, StockMove.kind == "produce")):
        raise HTTPException(400, "Tayyorlash tarixi bor mahsulotning «yarim tayyor» belgisini o'zgartirib bo'lmaydi")
    if not data.name.strip():
        raise HTTPException(400, "Tovar nomini kiriting")
    # Bir xil tovar ikkinchi marta yaratilmasin — yana kelsa, mavjudiga kirim qilinadi
    same = db.scalar(select(Product).where(func.lower(func.trim(Product.name)) == data.name.strip().lower(),
                                           Product.id != (p.id or 0)))
    if same and (not p.id or (p.name or "").strip().lower() != data.name.strip().lower()):
        raise HTTPException(409, f"«{same.name}» nomli tovar allaqachon bor (PLU {same.plu}). Yangi yaratmang — "
                                 "unga «Kirim» qiling yoki tahrirlang")
    if data.price < 0 or data.cost_price < 0:
        raise HTTPException(400, "Narx manfiy bo'lmaydi")
    plu = data.plu or (db.scalar(select(func.max(Product.plu))) or 0) + 1
    if not 1 <= plu <= 99999:
        raise HTTPException(400, "PLU kodi 1..99999 oralig'ida bo'lsin")
    if db.scalar(select(Product).where(Product.plu == plu, Product.id != (p.id or 0))):
        raise HTTPException(400, f"PLU {plu} boshqa tovarda bor")
    bc = data.barcode.strip() or None
    if bc and db.scalar(select(Product).where(Product.barcode == bc, Product.id != (p.id or 0))):
        raise HTTPException(400, "Bu shtrix-kod boshqa tovarda bor")
    p.name, p.category_id, p.unit = data.name.strip(), data.category_id, data.unit
    p.price, p.cost_price, p.plu, p.barcode = data.price, data.cost_price, plu, bc
    p.min_stock, p.is_active, p.semi = to_qty(data.min_stock), data.is_active, bool(data.semi)


def stock_of_loc(p: Product, loc: str):
    return (p.wh_stock or 0) if loc == "sklad" else (p.stock or 0)


def _price_event(db, p: Product, old: int, user):
    events.emit(db, "product.price_changed", ref=p.uid, location=p.home or "shop", user=user, amount=p.price,
                title=f"Narx o'zgardi: {p.name} {old:,} → {p.price:,}".replace(",", " "),
                data={"product_id": p.id, "name": p.name, "unit": p.unit, "old_price": old, "new_price": p.price})


@router.post("/products")
def add_product(data: ProductIn, db: Session = Depends(get_db), user: User = Depends(intake_only)):
    """Yangi tovar: egasi, mudir yoki omborchi (umuman yangi tovar kelganda). Tahrirlash/o'chirish — faqat egasi."""
    loc = ONLY_LOC or loc_check(data.location or user.location or "shop")
    loc_guard(user, loc)
    p = Product(stock=0, home=loc)
    _check_unique(db, p, data)
    db.add(p)
    db.flush()
    if data.initial_stock:
        q = to_qty(data.initial_stock, p.unit)
        if q < 0:
            raise HTTPException(400, "Qoldiq manfiy bo'lmaydi")
        add_stock(p, loc, q)
        db.add(StockMove(product_id=p.id, kind="in", qty=q, cost_price=p.cost_price,
                         note="Yangi tovar: birinchi kirim", user_id=user.id, location=loc))
    u = "kg" if p.unit == "kg" else "dona"
    events.emit(db, "product.created", ref=p.uid, location=loc, user=user, amount=p.price,
                title=f"Yangi tovar: {p.name}" + (" (yarim tayyor)" if p.semi else ""),
                data={"product_id": p.id, "name": p.name, "unit": p.unit, "plu": p.plu, "barcode": p.barcode,
                      "price": p.price, "cost_price": p.cost_price, "semi": p.semi, "location": loc,
                      "category": p.category.name if p.category else "",
                      "initial_stock": float(stock_of_loc(p, loc)), "unit_name": u})
    db.commit()
    return product_out(p)


@router.put("/products/{pid}")
def edit_product(pid: int, data: ProductIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    p = db.get(Product, pid)
    if not p:
        raise HTTPException(404, "Tovar topilmadi")
    if p.unit != data.unit and (p.stock != 0 or (p.wh_stock or 0) != 0):
        raise HTTPException(400, "Qoldig'i bor tovarning o'lchov birligini o'zgartirib bo'lmaydi")
    old = p.price
    _check_unique(db, p, data)
    if p.price != old:
        _price_event(db, p, old, user)
    db.commit()
    return product_out(p)


class PriceIn(BaseModel):
    price: int


@router.put("/products/{pid}/price")
def set_price(pid: int, data: PriceIn, db: Session = Depends(get_db), user: User = Depends(admin_only)):
    """Kassadan: bazadagi sotish narxini yangilash."""
    p = db.get(Product, pid)
    if not p:
        raise HTTPException(404, "Tovar topilmadi")
    if data.price <= 0:
        raise HTTPException(400, "Narx 0 dan katta bo'lishi kerak")
    old = p.price
    p.price = data.price
    if p.price != old:
        _price_event(db, p, old, user)
    db.commit()
    return product_out(p)


@router.delete("/products/{pid}")
def del_product(pid: int, db: Session = Depends(get_db), _=Depends(admin_only)):
    p = db.get(Product, pid)
    if not p:
        raise HTTPException(404, "Tovar topilmadi")
    used = db.scalar(select(func.count(SaleItem.id)).where(SaleItem.product_id == pid))
    if used:
        p.is_active = False  # tarix saqlanadi
    else:
        db.delete(p)
    db.commit()
    return {"ok": True, "archived": bool(used)}
