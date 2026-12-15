"""Namunaviy ma'lumotlar (birinchi sozlashda «demo» belgilansa)."""
import random
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from .models import Category, Customer, DebtPayment, Product, Sale, SaleItem, StockMove, User
from .security import hash_password

CATALOG = [
    ("Mol go'shti", [("Mol go'shti (lahm)", "kg", 120000, 98000), ("Mol go'shti (suyakli)", "kg", 95000, 78000),
                     ("Mol qiymasi", "kg", 110000, 90000), ("Mol jigari", "kg", 70000, 55000),
                     ("Mol tili", "dona", 85000, 68000)]),
    ("Qo'y go'shti", [("Qo'y go'shti", "kg", 125000, 103000), ("Qo'y qovurg'asi", "kg", 115000, 95000),
                      ("Dumba yog'i", "kg", 60000, 45000)]),
    ("Parranda", [("Tovuq (butun)", "kg", 38000, 30000), ("Tovuq soni", "kg", 42000, 34000),
                  ("Tovuq filesi", "kg", 52000, 43000), ("Bedana", "dona", 9000, 7000)]),
    ("Yarim tayyor", [("Manti qiymasi", "kg", 85000, 68000), ("Kolbasa (Doktorskaya)", "kg", 75000, 60000),
                      ("Kotlet (10 dona)", "dona", 45000, 36000)]),
]
CUSTOMERS = [("Lavita restorani", "+998 90 123 45 67"), ("Rayhon kafe", "+998 93 222 11 00"),
             ("Somsa markazi", "+998 97 555 44 33"), ("To'yxona «Bahor»", "+998 99 777 88 99")]


def seed_demo(db: Session, admin: User):
    seller = User(username="sotuvchi", full_name="Sotuvchi Aziz", password_hash=hash_password("1234"),
                  role="seller")
    db.add(seller)
    products, plu = [], 1
    for cname, items in CATALOG:
        cat = Category(name=cname)
        db.add(cat)
        db.flush()
        for name, unit, price, cost in items:
            stock = Decimal(random.randint(40, 180)) if unit == "kg" else Decimal(random.randint(20, 60))
            p = Product(name=name, category_id=cat.id, unit=unit, price=price, cost_price=cost, stock=stock,
                        min_stock=Decimal(15 if unit == "kg" else 10), plu=plu)
            plu += 1
            db.add(p)
            db.flush()
            db.add(StockMove(product_id=p.id, kind="in", qty=stock, cost_price=cost, supplier="Fermer xo'jaligi",
                             note="Boshlang'ich qoldiq", user_id=admin.id,
                             created_at=datetime.now() - timedelta(days=15)))
            if unit == "kg":   # sklad: katta zaxira
                wh = Decimal(random.randint(150, 600))
                p.wh_stock = wh
                db.add(StockMove(product_id=p.id, kind="in", qty=wh, cost_price=cost, supplier="Fermer xo'jaligi",
                                 note="Boshlang'ich qoldiq", user_id=admin.id, location="sklad",
                                 created_at=datetime.now() - timedelta(days=15)))
            products.append(p)
    customers = []
    for name, phone in CUSTOMERS:
        c = Customer(name=name, phone=phone)
        db.add(c)
        customers.append(c)
    db.flush()
    rnd = random.Random(7)
    now = datetime.now()
    for day in range(13, -1, -1):
        for _ in range(rnd.randint(6, 14)):
            at = (now - timedelta(days=day)).replace(hour=rnd.randint(8, 19), minute=rnd.randint(0, 59))
            if at > now:
                at = now - timedelta(minutes=rnd.randint(1, 120))
            cust = rnd.choice(customers) if rnd.random() < 0.25 else None
            s = Sale(user_id=rnd.choice([admin.id, seller.id]), customer_id=cust.id if cust else None,
                     created_at=at)
            for p in rnd.sample(products, rnd.randint(1, 3)):
                if p.unit == "kg":
                    q = Decimal(rnd.randint(300, 4000) if not cust else rnd.randint(5000, 30000)) / 1000
                else:
                    q = Decimal(rnd.randint(1, 4))
                if q > p.stock:
                    continue
                p.stock -= q
                total = int(p.price * q)
                s.items.append(SaleItem(product_id=p.id, name=p.name, unit=p.unit, qty=q, price=p.price,
                                        cost_price=p.cost_price, total=total))
            if not s.items:
                continue
            s.subtotal = s.total = sum(i.total for i in s.items)
            if cust:
                s.paid_cash = s.total * rnd.choice([0, 20, 30]) // 100
                s.paid_card = s.total * rnd.choice([0, 15, 20]) // 100
                s.debt = s.total - s.paid_cash - s.paid_card
            elif rnd.random() < 0.6:
                s.paid_cash = s.total
            else:
                s.paid_card = s.total
            db.add(s)
            db.flush()
            s.no = str(s.id)
            for i in s.items:
                db.add(StockMove(product_id=i.product_id, kind="sale", qty=-i.qty, cost_price=i.cost_price,
                                 sale_id=s.id, user_id=s.user_id, created_at=at))
            if cust and s.debt and rnd.random() < 0.5:
                db.add(DebtPayment(customer_id=cust.id, cash=s.debt // 2, card=0, note="Qisman to'lov",
                                   user_id=admin.id, created_at=at + timedelta(days=1) if day else at))
    db.commit()
