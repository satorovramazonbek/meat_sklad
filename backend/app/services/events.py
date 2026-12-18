"""Operatsiyalar jurnali (Event): har bir muhim biznes amali shu yerga yoziladi — o'sha tranzaksiyada,
asosiy yozuv bilan birga (biri saqlanib, ikkinchisi yo'qolmaydi). Event sinxron bilan serverga boradi (uid — event ID),
Telegram xabari ham shundan yuboriladi (notify.py).

Turlari:
  sale.created, sale.voided, sale.returned, debt.paid, debt.payment_voided,
  stock.in, stock.out, stock.adjust, stock.transfer, production.created, production.voided,
  product.created, product.price_changed, expense.created, expense.deleted
"""
import json

from ..config import APP_MODE
from ..models import Event

KINDS = {
    "sale.created": "Sotuv", "sale.voided": "Sotuv bekor qilindi", "sale.returned": "Mahsulot qaytarildi",
    "debt.paid": "Qarz to'lovi", "debt.payment_voided": "Qarz to'lovi bekor qilindi",
    "stock.in": "Kirim", "stock.out": "Chiqim (hisobdan)", "stock.adjust": "Qoldiq tuzatildi",
    "stock.transfer": "Ko'chirish", "production.created": "Ishlab chiqarish", "production.voided": "Ishlab chiqarish bekor",
    "product.created": "Yangi tovar", "product.price_changed": "Narx o'zgardi",
    "expense.created": "Xarajat", "expense.deleted": "Xarajat o'chirildi",
}


def device_id() -> str:
    if APP_MODE != "local":
        return "server"
    from . import sync
    return sync.load().get("device_id") or ""


def who(u) -> dict:
    return {"id": u.id, "name": u.full_name or u.username, "username": u.username, "role": u.role} if u else {}


def emit(db, kind: str, *, ref: str = "", location: str = "shop", user=None, amount: int = 0, title: str = "",
         data: dict | None = None) -> Event:
    """Jurnalga yozadi (commit chaqiruvchida — asosiy amal bilan birga)."""
    e = Event(kind=kind, ref=ref or "", location=location or "shop", device=device_id(), amount=int(amount or 0),
              title=(title or KINDS.get(kind, kind))[:255], user_id=user.id if user else None,
              data=json.dumps({**(data or {}), "user": who(user)}, ensure_ascii=False, default=str))
    db.add(e)
    _kick_after_commit(db)
    return e


def _kick_after_commit(db):
    """Kompyuterda: amal saqlangan zahoti — serverga yuborish (bir necha soniyada, «jonli» qoldiq) va Telegram xabari.
    Hamma amal uchun bir xil: sotuv, tovar qo'shish, kirim, ko'chirish, ishlab chiqarish, xarajat va h.k."""
    from ..config import APP_MODE
    if APP_MODE != "local" or db.info.get("_ev_kick"):
        return
    from sqlalchemy import event as sa_event

    def _after(_s):
        db.info.pop("_ev_kick", None)
        try:
            from . import sync
            sync.kick()
        except Exception:
            pass

    def _rollback(_s):
        db.info.pop("_ev_kick", None)
        if sa_event.contains(db, "after_commit", _after):
            sa_event.remove(db, "after_commit", _after)

    db.info["_ev_kick"] = True
    sa_event.listen(db, "after_commit", _after, once=True)
    sa_event.listen(db, "after_soft_rollback", _rollback, once=True)


# ---- tayyor payload'lar ----
def sale_data(s, shop_name: str = "") -> dict:
    return {
        "store": {"name": shop_name, "location": s.location or "shop"},
        "sale_uid": s.uid, "receipt_no": s.no or str(s.id), "created_at": s.created_at.isoformat(timespec="seconds"),
        "products": [{"product_id": i.product_id, "name": i.name, "quantity": float(i.qty), "unit": i.unit,
                      "unit_price": i.price, "total": i.total} for i in s.items],
        "subtotal": s.subtotal, "discount": s.discount, "total_amount": s.total,
        "payment": {"cash": s.paid_cash, "card": s.paid_card, "transfer": s.paid_transfer or 0,
                    "other": s.paid_other or 0, "debt": s.debt,
                    "total_paid": s.total - s.debt, "total_debt": s.debt,
                    "status": "paid" if not s.debt else ("debt" if s.debt == s.total else "partial")},
        "customer": {"id": s.customer_id, "name": s.customer.name, "phone": s.customer.phone} if s.customer else None,
    }
