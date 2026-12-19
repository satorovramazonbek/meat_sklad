import base64
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Product, Sale
from ..security import admin_only, current_user
from ..services import settings as st
from ..services.printers import label_bytes, receipt_bytes
from .common import customer_debt, to_qty

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _=Depends(current_user)):
    return st.public(st.get_all(db))


@router.put("/settings")
def put_settings(data: dict, db: Session = Depends(get_db), _=Depends(admin_only)):
    data.pop("ceo_tg", None)   # CEO faqat botda (egasi) o'rnatiladi
    if "weight_prefix" in data:
        p = str(data["weight_prefix"]).strip()
        if not (len(p) == 2 and p.isdigit() and p[0] == "2"):
            raise HTTPException(400, "Tarozi prefiksi 20..29 oralig'ida bo'lsin")
        data["weight_prefix"] = p
    from ..security import hash_password
    for k in st.BOT_PW:
        if k not in data:
            continue
        v = data[k]
        if v is None:                    # o'chirish
            data[k] = ""
        elif not str(v).strip():         # bo'sh — o'zgarmaydi
            data.pop(k)
        else:
            if len(str(v).strip()) < 6:
                raise HTTPException(400, "Bot paroli kamida 6 belgi bo'lsin")
            data[k] = hash_password(str(v).strip())
    return st.public(st.save(db, data))


# ---------- chop etish: baytlar desktop ilovaga beriladi ----------
@router.get("/print/receipt/{sid}")
def print_receipt(sid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    s = db.get(Sale, sid)
    if not s:
        raise HTTPException(404, "Chek topilmadi")
    debt = customer_debt(db, s.customer_id) if s.customer_id else None
    data = receipt_bytes(s, st.get_all(db), debt)
    return {"data": base64.b64encode(data).decode()}


class LabelIn(BaseModel):
    product_id: int
    qty: float
    copies: int = 1


class LabelsIn(BaseModel):
    labels: list[LabelIn]


def _label(db: Session, it: LabelIn, settings: dict):
    p = db.get(Product, it.product_id)
    if not p:
        raise HTTPException(404, "Tovar topilmadi")
    q = to_qty(it.qty, p.unit)
    if q <= 0:
        raise HTTPException(400, "Miqdor 0 dan katta bo'lsin")
    try:
        raw, code = label_bytes(p, q, settings, it.copies, datetime.now())
    except ValueError as e:
        raise HTTPException(400, str(e))
    total = int((Decimal(p.price) * q).quantize(Decimal(1)))
    return raw, {"code": code, "name": p.name, "unit": p.unit, "qty": float(q), "price": p.price,
                 "total": total, "copies": it.copies}


@router.post("/print/labels")
def print_labels(data: LabelsIn, db: Session = Depends(get_db), _=Depends(current_user)):
    settings = st.get_all(db)
    buf, info = bytearray(), []
    for it in data.labels:
        raw, meta = _label(db, it, settings)
        buf += raw
        info.append(meta)
    return {"data": base64.b64encode(bytes(buf)).decode(), "labels": info}


@router.get("/print/test-receipt")
def test_receipt(db: Session = Depends(get_db), _=Depends(current_user)):
    from types import SimpleNamespace as NS
    item = NS(name="Mol go'shti (sinov)", unit="kg", qty=Decimal("1.250"), price=95000, total=118750)
    sale = NS(id=0, created_at=datetime.now(), user=None, customer=None, status="done", items=[item],
              subtotal=118750, discount=0, total=118750, paid_cash=118750, paid_card=0, debt=0)
    return {"data": base64.b64encode(receipt_bytes(sale, st.get_all(db))).decode()}


@router.get("/print/test-label")
def test_label(db: Session = Depends(get_db), _=Depends(current_user)):
    from types import SimpleNamespace as NS
    p = NS(name="Mol go'shti (sinov)", unit="kg", plu=1, price=95000)
    raw, _code = label_bytes(p, Decimal("1.250"), st.get_all(db))
    return {"data": base64.b64encode(raw).decode()}
