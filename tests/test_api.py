"""API smoke testi.  DATABASE_URL=... python tests/test_api.py  (standart: vaqtinchalik SQLite)"""
import base64
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/t.db")
os.environ.setdefault("SECRET_KEY", "test-secret")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def run():
    with TestClient(app) as c:
        assert c.get("/api/status").json()["needs_setup"] is True
        tok = c.post("/api/setup", json={"username": "admin", "password": "admin", "shop_name": "Test"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}
        ok = lambda r: (r.status_code == 200) or sys.exit(f"FAIL {r.request.url}: {r.status_code} {r.text}")
        cat = c.post("/api/categories", headers=H, json={"name": "Mol go'shti"}).json()
        r = c.post("/api/products", headers=H, json={"name": "Mol go'shti", "category_id": cat["id"], "unit": "kg",
                                                     "price": 200000, "cost_price": 150000, "initial_stock": 60}); ok(r)
        beef = r.json()
        r = c.post("/api/products", headers=H, json={"name": "Bedana", "unit": "dona", "price": 9000, "cost_price": 7000,
                                                     "initial_stock": 10}); ok(r)
        quail = r.json()
        lav = c.post("/api/customers", headers=H, json={"name": "Lavita restorani", "phone": "+998901234567"}).json()

        # Misol: 50 kg = 10 mln; 2 mln naqd, 1.5 mln karta, qolgani qarz
        r = c.post("/api/sales", headers=H, json={"items": [{"product_id": beef["id"], "qty": 50}],
                                                 "paid_cash": 2_000_000, "paid_card": 1_500_000, "customer_id": lav["id"]}); ok(r)
        s = r.json()
        assert (s["total"], s["paid_cash"], s["paid_card"], s["debt"], s["customer_debt"]) == \
            (10_000_000, 2_000_000, 1_500_000, 6_500_000, 6_500_000), s
        # Qarzsiz xaridorsiz sotuv rad etiladi
        assert c.post("/api/sales", headers=H, json={"items": [{"product_id": beef["id"], "qty": 1}]}).status_code == 400
        # Qoldiqdan ko'p sotish rad etiladi
        assert c.post("/api/sales", headers=H, json={"items": [{"product_id": beef["id"], "qty": 11}],
                                                    "paid_cash": 10**8}).status_code == 400
        # Dona tovar kasr bilan sotilmaydi
        assert c.post("/api/sales", headers=H, json={"items": [{"product_id": quail["id"], "qty": 1.5}],
                                                    "paid_cash": 10**6}).status_code == 400
        # Gramm: 750 g, qaytim
        r = c.post("/api/sales", headers=H, json={"items": [{"product_id": beef["id"], "qty": 0.75}], "paid_cash": 200000}); ok(r)
        assert r.json()["total"] == 150000 and r.json()["change"] == 50000
        # Qarz to'lovi: 1 mln naqd + 0.5 mln karta
        r = c.post(f"/api/customers/{lav['id']}/payments", headers=H, json={"cash": 1_000_000, "card": 500_000}); ok(r)
        assert r.json()["balance"] == 5_000_000
        assert c.post(f"/api/customers/{lav['id']}/payments", headers=H, json={"cash": 10**9}).status_code == 400
        d = c.get(f"/api/customers/{lav['id']}", headers=H).json()
        assert [e["type"] for e in d["events"]] == ["payment", "sale"] and d["events"][0]["balance"] == 5_000_000
        assert d["customer"]["cash"] == 2_000_000 and d["customer"]["card"] == 1_500_000
        # Yorliq -> skaner
        r = c.post("/api/print/labels", headers=H, json={"labels": [{"product_id": beef["id"], "qty": 1.25, "copies": 2}]}); ok(r)
        code = r.json()["labels"][0]["code"]
        tspl = base64.b64decode(r.json()["data"]).decode()
        assert "EAN13" in tspl and "PRINT 1,2" in tspl
        sc = c.get(f"/api/products/scan/{code}", headers=H).json()
        assert sc["qty"] == 1.25 and sc["product"]["id"] == beef["id"]
        # Haqiqiy tarozi: prefiks 20, PLU 00000 (berilmagan), 1218 g -> faqat og'irlik
        sc = c.get("/api/products/scan/2000000012186", headers=H).json()
        assert sc["product"] is None and sc["weight"] == 1.218, sc
        # Prefiks 20 + PLU bor: sukut bo'yicha faqat kilo; sozlama yoqilsa mahsulot ham topiladi
        from app.services.barcode import ean13_check
        b20 = f"20{beef['plu']:05d}01218"; b20 += ean13_check(b20)
        sc = c.get(f"/api/products/scan/{b20}", headers=H).json()
        assert sc["product"] is None and sc["weight"] == 1.218, sc
        ok(c.put("/api/settings", headers=H, json={"scale_auto_product": True}))
        sc = c.get(f"/api/products/scan/{b20}", headers=H).json()
        assert sc["product"]["id"] == beef["id"] and sc["qty"] == 1.218, sc
        ok(c.put("/api/settings", headers=H, json={"scale_auto_product": False}))
        assert c.get("/api/products/scan/2000000012187", headers=H).status_code == 404   # nazorat raqami xato
        # Chek
        rc = base64.b64decode(c.get(f"/api/print/receipt/{s['id']}", headers=H).json()["data"])
        assert b"Qarzga" in rc and b"6 500 000" in rc
        # Hisobot, Excel
        sm = c.get("/api/reports/summary", headers=H).json()["summary"]
        assert sm["revenue"] == 10_150_000 and sm["debt"] == 6_500_000 and sm["debt_paid_card"] == 500_000
        x = c.get("/api/reports/export.xlsx", headers=H); ok(x)
        ok(c.get("/api/reports/dashboard", headers=H))
        # Kirim (o'rtacha tannarx), hisobdan chiqarish, inventarizatsiya
        ok(c.post("/api/stock/in", headers=H, json={"product_id": beef["id"], "qty": 10, "cost_price": 160000}))
        ok(c.post("/api/stock/writeoff", headers=H, json={"product_id": beef["id"], "qty": 0.5}))
        p = c.post("/api/stock/adjust", headers=H, json={"product_id": beef["id"], "actual": 18}).json()
        assert p["stock"] == 18
        # Bekor qilish: tovar qaytadi, qarz yo'qoladi
        ok(c.post(f"/api/sales/{s['id']}/void", headers=H, json={"reason": "test"}))
        assert c.get(f"/api/products?q=Mol", headers=H).json()[0]["stock"] == 68
        assert c.get("/api/customers", headers=H).json()["total_debt"] == 0
        # Sotuvchi admin sahifalariga kira olmaydi
        ok(c.post("/api/users", headers=H, json={"username": "sotuvchi", "password": "1234", "role": "seller"}))
        t2 = c.post("/api/auth/login", json={"username": "sotuvchi", "password": "1234"}).json()["token"]
        H2 = {"Authorization": "Bearer " + t2}
        assert c.get("/api/reports/summary", headers=H2).status_code == 403
        assert c.post("/api/stock/in", headers=H2, json={"product_id": beef["id"], "qty": 1}).status_code == 403
        ok(c.post("/api/sales", headers=H2, json={"items": [{"product_id": quail["id"], "qty": 2}], "paid_card": 18000}))
        # Bir xil nomli tovar ikkinchi marta yaratilmaydi (yana kelsa — kirim)
        r = c.post("/api/products", headers=H, json={"name": "  mol GO'SHTI ", "unit": "kg", "price": 1}); assert r.status_code == 409, r.text
        bp = c.get("/api/products", headers=H).json(); b0 = next(x for x in bp if x["id"] == beef["id"])
        r = c.post("/api/stock/in", headers=H, json={"product_id": beef["id"], "qty": 10, "cost_price": 150000, "price": 210000}); ok(r)
        assert r.json()["price"] == 210000 and r.json()["stock"] == b0["stock"] + 10, r.json()
        ok(c.put(f"/api/products/{beef['id']}", headers=H, json={**{k: r.json()[k] for k in ("name", "unit", "price", "cost_price", "plu")}, "category_id": cat["id"]}))
        # Tayyorlash: 2 kg mol go'shti -> 30 dona katlet (yarim tayyor — faqat dona)
        assert c.post("/api/products", headers=H, json={"name": "Katlet kg", "unit": "kg", "price": 1, "semi": True}).status_code == 400
        kat = c.post("/api/products", headers=H, json={"name": "Katlet", "unit": "dona", "price": 12000, "semi": True}).json()
        before = r.json()["stock"]
        bp = c.get("/api/products", headers=H).json()
        r = c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 30, "inputs": [{"product_id": beef["id"], "qty": 2}]}); ok(r)
        bc = next(x for x in bp if x["id"] == beef["id"])["cost_price"]
        assert abs(r.json()["unit_cost"] - 2 * bc / 30) <= 1 and r.json()["product"]["stock"] == 30, (bc, r.json())
        assert r.json()["product"]["price"] == 12000   # sotuv narxi tayyorlashda o'zgarmaydi
        bp = c.get("/api/products", headers=H).json()
        assert next(x for x in bp if x["id"] == beef["id"])["stock"] == before - 2
        mv = c.get(f"/api/stock/moves?kind=produce", headers=H).json()
        assert sorted(m["note"].split(" (")[0] for m in mv) == ["Katlet uchun olindi", "Tayyorlandi"], mv
        assert c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 1, "inputs": [{"product_id": beef["id"], "qty": 9999}]}).status_code == 400
        assert c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 1, "inputs": [{"product_id": kat["id"], "qty": 1}]}).status_code == 400
        assert c.post("/api/stock/produce", headers=H, json={"output_id": beef["id"], "output_qty": 1, "inputs": [{"product_id": kat["id"], "qty": 1}]}).status_code == 400
        assert c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 1.5, "inputs": [{"product_id": beef["id"], "qty": 1}]}).status_code == 400
        assert c.post("/api/stock/produce", headers=H2, json={"output_id": kat["id"], "output_qty": 1, "inputs": [{"product_id": beef["id"], "qty": 1}]}).status_code == 403
        assert c.post("/api/sales", headers=H, json={"items": [{"product_id": kat["id"], "qty": 1.5}], "paid_cash": 18000}).status_code == 400
        r = c.post("/api/sales", headers=H, json={"items": [{"product_id": kat["id"], "qty": 2}], "paid_cash": 24000}); ok(r)
        assert r.json()["total"] == 24000
        # Telegram tokensiz WebApp kirishi 503
        assert c.post("/api/auth/telegram", json={"init_data": "x"}).status_code == 503
    print("OK: barcha tekshiruvlar o'tdi")


if __name__ == "__main__":
    run()
