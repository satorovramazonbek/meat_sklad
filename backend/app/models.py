"""Ma'lumotlar bazasi jadvallari.

Pul — butun so'm (BigInteger). Miqdor — Numeric(12,3): kg uchun 0.001 = 1 gramm,
dona uchun butun son.
"""
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric,
                        String, Text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

QTY = Numeric(12, 3)

# Joylashuvlar: do'kon (kassa) va sklad (ombor). Tovarlar ro'yxati umumiy, qoldig'i alohida.
LOCATIONS = {"shop": "Do'kon", "sklad": "Sklad"}


def new_uid() -> str:
    return uuid4().hex


def _src() -> str:
    """Yozuv qayerda yaratildi: pc — do'kon kompyuteri (exe), srv — server (WebApp, Telegram).
    Telegram xabarini o'sha joy yuboradi (exe o'zi; server faqat o'zinikini) — takror bo'lmasin."""
    from .config import APP_MODE
    return "pc" if APP_MODE == "local" else "srv"


class Synced:
    """Kompyuter <-> server sinxronlash uchun: umumiy noyob ID, o'zgarish raqami va vaqti."""
    uid: Mapped[str] = mapped_column(String(32), default=new_uid, unique=True, index=True)
    rev: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class User(Synced, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    full_name: Mapped[str] = mapped_column(String(120), default="")
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10), default="seller")  # admin | manager | seller  (keeper — eski, o'chirilgan)
    location: Mapped[str] = mapped_column(String(10), default="")      # "" = hammasi | shop | sklad
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True, nullable=True)
    theme: Mapped[str] = mapped_column(String(20), default="light")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class AppMeta(Base):
    """Bazaning versiya ma'lumotlari (migratsiya uchun)."""
    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
    rev: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Tombstone(Base):
    """O'chirilgan yozuv izi — o'chirish boshqa tomonga ham yetib borishi uchun."""
    __tablename__ = "tombstones"
    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(32), index=True)
    tbl: Mapped[str] = mapped_column(String(40))
    rev: Mapped[int] = mapped_column(BigInteger, default=0, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Category(Synced, Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class Product(Synced, Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    src: Mapped[str] = mapped_column(String(5), default=_src)
    name: Mapped[str] = mapped_column(String(120))
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    unit: Mapped[str] = mapped_column(String(10), default="kg")  # kg | dona
    price: Mapped[int] = mapped_column(BigInteger, default=0)      # 1 kg yoki 1 dona narxi
    cost_price: Mapped[int] = mapped_column(BigInteger, default=0)  # o'rtacha tannarx
    stock: Mapped[Decimal] = mapped_column(QTY, default=0)        # do'kon qoldig'i
    wh_stock: Mapped[Decimal] = mapped_column(QTY, default=0)     # sklad qoldig'i
    min_stock: Mapped[Decimal] = mapped_column(QTY, default=0)
    plu: Mapped[int] = mapped_column(Integer, unique=True)          # tarozi/yorliq kodi 1..99999
    barcode: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    semi: Mapped[bool] = mapped_column(Boolean, default=False)   # yarim tayyor (katlet, qiyma...): «Tayyorlash» orqali to'ladi
    home: Mapped[str] = mapped_column(String(10), default="")    # qayerga qo'shilgan: shop | sklad ("" — eski, ikkalasi)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    category: Mapped[Category | None] = relationship(lazy="joined")


class StockMove(Synced, Base):
    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    src: Mapped[str] = mapped_column(String(5), default=_src)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(12))  # in | sale | void | writeoff | adjust | transfer
    location: Mapped[str] = mapped_column(String(10), default="shop")  # shop | sklad
    ref: Mapped[str] = mapped_column(String(32), default="")           # ko'chirishning ikki qismi
    qty: Mapped[Decimal] = mapped_column(QTY)      # ishorali: + kirim, - chiqim
    cost_price: Mapped[int] = mapped_column(BigInteger, default=0)
    supplier: Mapped[str] = mapped_column(String(120), default="")
    note: Mapped[str] = mapped_column(String(255), default="")
    sale_id: Mapped[int | None] = mapped_column(ForeignKey("sales.id", ondelete="SET NULL"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    product: Mapped[Product] = relationship(lazy="joined")
    user: Mapped[User | None] = relationship(lazy="joined")
    sale: Mapped["Sale | None"] = relationship(lazy="select", foreign_keys=[sale_id])


class Customer(Synced, Base):
    """Hamkor xaridor (restoran, kafe ...) — qarz shu yerga yoziladi."""
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10), default="firm")   # firm (firma/hamkor) | person (oddiy xaridor)
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(String(200), default="")
    note: Mapped[str] = mapped_column(String(255), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class Sale(Synced, Base):
    __tablename__ = "sales"
    id: Mapped[int] = mapped_column(primary_key=True)
    src: Mapped[str] = mapped_column(String(5), default=_src)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    customer_id: Mapped[int | None] = mapped_column(ForeignKey("customers.id", ondelete="SET NULL"), index=True)
    subtotal: Mapped[int] = mapped_column(BigInteger, default=0)
    discount: Mapped[int] = mapped_column(BigInteger, default=0)
    total: Mapped[int] = mapped_column(BigInteger, default=0)
    paid_cash: Mapped[int] = mapped_column(BigInteger, default=0)
    paid_card: Mapped[int] = mapped_column(BigInteger, default=0)
    paid_transfer: Mapped[int] = mapped_column(BigInteger, default=0)   # bank o'tkazmasi (hisob raqamga)
    paid_other: Mapped[int] = mapped_column(BigInteger, default=0)      # boshqa: Click, Payme ...
    debt: Mapped[int] = mapped_column(BigInteger, default=0)            # naqd + karta + o'tkazma + boshqa + qarz = jami
    status: Mapped[str] = mapped_column(String(10), default="done")  # done | void
    location: Mapped[str] = mapped_column(String(10), default="shop")  # shop | sklad
    no: Mapped[str] = mapped_column(String(20), default="")            # chek raqami (kompyuter: 145, Telegram: T12)
    note: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    items: Mapped[list["SaleItem"]] = relationship(back_populates="sale", cascade="all, delete-orphan",
                                                   lazy="selectin")
    user: Mapped[User | None] = relationship(lazy="joined")
    customer: Mapped[Customer | None] = relationship(lazy="joined")


class SaleItem(Synced, Base):
    __tablename__ = "sale_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(10))
    qty: Mapped[Decimal] = mapped_column(QTY)
    price: Mapped[int] = mapped_column(BigInteger)
    cost_price: Mapped[int] = mapped_column(BigInteger, default=0)
    total: Mapped[int] = mapped_column(BigInteger)
    sale: Mapped[Sale] = relationship(back_populates="items")


class DebtPayment(Synced, Base):
    """Xaridorning qarzini to'lashi — alohida operatsiya; sotuv yozuvi o'zgarmaydi.
    O'chirilmaydi: xato bo'lsa status=void (tarixda qoladi, qarzga qo'shilmaydi)."""
    __tablename__ = "debt_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"), index=True)
    cash: Mapped[int] = mapped_column(BigInteger, default=0)
    card: Mapped[int] = mapped_column(BigInteger, default=0)
    transfer: Mapped[int] = mapped_column(BigInteger, default=0)
    other: Mapped[int] = mapped_column(BigInteger, default=0)
    location: Mapped[str] = mapped_column(String(10), default="shop")   # qayerda qabul qilindi
    status: Mapped[str] = mapped_column(String(10), default="done")     # done | void
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    void_reason: Mapped[str] = mapped_column(String(255), default="")
    note: Mapped[str] = mapped_column(String(255), default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    user: Mapped[User | None] = relationship(lazy="joined")


class Expense(Synced, Base):
    """Xarajat: xodimga avans/oylik, oylikdan ushlab qolish yoki boshqa xarajat (ijara, svet, transport...)."""
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    src: Mapped[str] = mapped_column(String(5), default=_src)
    kind: Mapped[str] = mapped_column(String(10), default="other")   # advance | salary | deduct | other
    worker: Mapped[str] = mapped_column(String(120), default="")      # xodim ismi (avans/oylik/ushlash uchun)
    category: Mapped[str] = mapped_column(String(60), default="")     # boshqa xarajat turi: ijara, svet ...
    amount: Mapped[int] = mapped_column(BigInteger, default=0)
    location: Mapped[str] = mapped_column(String(10), default="shop")  # shop | sklad
    note: Mapped[str] = mapped_column(String(255), default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    user: Mapped[User | None] = relationship(lazy="joined")


class Production(Synced, Base):
    """Ishlab chiqarish (yarim tayyor mahsulot tayyorlash) operatsiyasi.
    Xom ashyo chiqimi va tayyor mahsulot kirimi — shu yozuvning uid'i `ref` bo'lgan StockMove'lar."""
    __tablename__ = "productions"
    id: Mapped[int] = mapped_column(primary_key=True)
    no: Mapped[str] = mapped_column(String(20), default="")
    output_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), index=True)
    output_name: Mapped[str] = mapped_column(String(120), default="")
    output_qty: Mapped[Decimal] = mapped_column(QTY, default=0)
    total_cost: Mapped[int] = mapped_column(BigInteger, default=0)    # sarflangan xom ashyo qiymati
    unit_cost: Mapped[int] = mapped_column(BigInteger, default=0)     # 1 dona tannarxi
    price: Mapped[int] = mapped_column(BigInteger, default=0)         # o'sha paytdagi sotuv narxi (o'zgarmaydi)
    out_location: Mapped[str] = mapped_column(String(10), default="")  # tayyor mahsulot qayerga (bo'sh — location bilan bir)
    location: Mapped[str] = mapped_column(String(10), default="shop")
    note: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(10), default="done")    # done | void
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    void_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    void_reason: Mapped[str] = mapped_column(String(255), default="")
    output: Mapped[Product | None] = relationship(lazy="joined")
    user: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[user_id])
    void_user: Mapped[User | None] = relationship(lazy="joined", foreign_keys=[void_user_id])


class SaleReturn(Synced, Base):
    """Mahsulot qaytarish (chekning bir qismi yoki hammasi). Sotuv yozuvi o'zgarmaydi — qaytarish alohida operatsiya.
    Qaytgan summa avval shu chekning to'lanmagan qarzini kamaytiradi (debt_reduce), qolgani xaridorga qaytariladi."""
    __tablename__ = "sale_returns"
    id: Mapped[int] = mapped_column(primary_key=True)
    src: Mapped[str] = mapped_column(String(5), default=_src)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), index=True)
    no: Mapped[str] = mapped_column(String(20), default="")
    location: Mapped[str] = mapped_column(String(10), default="shop")
    total: Mapped[int] = mapped_column(BigInteger, default=0)          # qaytgan tovar qiymati (chegirma hisobga olingan)
    cost: Mapped[int] = mapped_column(BigInteger, default=0)           # ularning tannarxi
    refund_cash: Mapped[int] = mapped_column(BigInteger, default=0)    # xaridorga naqd qaytarildi
    refund_card: Mapped[int] = mapped_column(BigInteger, default=0)    # kartaga qaytarildi
    debt_reduce: Mapped[int] = mapped_column(BigInteger, default=0)    # qarzdan ayirildi
    reason: Mapped[str] = mapped_column(String(255), default="")
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    sale: Mapped[Sale] = relationship(lazy="joined")
    user: Mapped[User | None] = relationship(lazy="joined")
    items: Mapped[list["ReturnItem"]] = relationship(back_populates="ret", cascade="all, delete-orphan", lazy="selectin")


class ReturnItem(Synced, Base):
    __tablename__ = "return_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("sale_returns.id", ondelete="CASCADE"), index=True)
    sale_item_id: Mapped[int | None] = mapped_column(ForeignKey("sale_items.id", ondelete="SET NULL"), nullable=True)
    product_id: Mapped[int | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"), nullable=True)
    name: Mapped[str] = mapped_column(String(120))
    unit: Mapped[str] = mapped_column(String(10))
    qty: Mapped[Decimal] = mapped_column(QTY)
    price: Mapped[int] = mapped_column(BigInteger, default=0)
    total: Mapped[int] = mapped_column(BigInteger, default=0)
    cost_price: Mapped[int] = mapped_column(BigInteger, default=0)
    ret: Mapped[SaleReturn] = relationship(back_populates="items")


class Event(Synced, Base):
    """Operatsiyalar jurnali: har bir muhim biznes amali (sotuv, qaytarish, qarz to'lovi, kirim, narx o'zgarishi ...).
    uid — event ID (takrorsiz). Serverga sinxron bilan boradi. tg_* — faqat shu bazadagi Telegram yuborish holati
    (sinxron qilinmaydi): exe o'zi yaratganlarini, server o'zinikini yuboradi."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    src: Mapped[str] = mapped_column(String(5), default=_src)
    kind: Mapped[str] = mapped_column(String(30), index=True)           # sale.created, sale.returned, debt.paid ...
    ref: Mapped[str] = mapped_column(String(32), default="", index=True)  # bog'langan yozuvning uid'i
    location: Mapped[str] = mapped_column(String(10), default="shop")
    device: Mapped[str] = mapped_column(String(40), default="")
    amount: Mapped[int] = mapped_column(BigInteger, default=0)
    title: Mapped[str] = mapped_column(String(255), default="")
    data: Mapped[str] = mapped_column(Text, default="{}")               # JSON
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    tg_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)   # Telegramga yuborilgan vaqt
    tg_tries: Mapped[int] = mapped_column(Integer, default=0)
    tg_error: Mapped[str] = mapped_column(String(255), default="")
    user: Mapped[User | None] = relationship(lazy="joined")
