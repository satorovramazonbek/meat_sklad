"""Do'konga berish tarixi va tayyorlash tannarxi.  python tests/test_transfer_produce.py"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
os.environ.setdefault("SECRET_KEY", "test-secret")

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def run():
    with TestClient(app) as c:
        tok = c.post("/api/setup", json={"username": "admin", "password": "admin", "shop_name": "T"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}
        ok = lambda r: (r.status_code == 200) or sys.exit(f"FAIL {r.request.url}: {r.status_code} {r.text}")
        beef = c.post("/api/products", headers=H, json={"name": "Mol go'shti", "unit": "kg", "price": 140000, "cost_price": 125000}).json()
        ok(c.post("/api/stock/in", headers=H, json={"product_id": beef["id"], "qty": 100, "location": "sklad"}))
        # Skladdan do'konga 25 kg: sklad −25, do'kon +25
        r = c.post("/api/stock/transfer", headers=H, json={"product_id": beef["id"], "qty": 25, "from_loc": "sklad", "to_loc": "shop",
                                                          "receiver": "Ali"}); ok(r)
        assert (r.json()["wh_stock"], r.json()["stock"]) == (75, 25), r.json()
        mv = c.get(f"/api/stock/moves?product_id={beef['id']}&kind=transfer&date_from=2000-01-01", headers=H).json()
        sk = next(m for m in mv if m["location"] == "sklad"); sh = next(m for m in mv if m["location"] == "shop")
        assert sk["kind_text"] == "Do'konga berildi" and "Do'konga 25 kg berildi" in sk["note"] and sk["receiver"] == "Ali", sk
        assert sh["kind_text"] == "Skladdan keldi" and sh["qty"] == 25, sh
        # Tayyorlash: 1 kg go'sht -> 20 katlet; tannarx avtomatik 125000/20 = 6250
        kat = c.post("/api/products", headers=H, json={"name": "Katlet", "unit": "dona", "price": 15000, "semi": True}).json()
        r = c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 20, "location": "shop",
                                                         "inputs": [{"product_id": beef["id"], "qty": 1}]}); ok(r)
        assert r.json()["unit_cost"] == 6250 and r.json()["product"]["stock"] == 20, r.json()
        # Qo'lda tannarx: 7000
        r = c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 20, "location": "shop", "unit_cost": 7000,
                                                         "inputs": [{"product_id": beef["id"], "qty": 1}]}); ok(r)
        assert r.json()["unit_cost"] == 7000 and r.json()["product"]["cost_price"] == 6625, r.json()
        assert c.post("/api/stock/produce", headers=H, json={"output_id": kat["id"], "output_qty": 1, "location": "shop", "unit_cost": -1,
                                                            "inputs": [{"product_id": beef["id"], "qty": 0.1}]}).status_code == 400
        # 20 katlet × 15000 = 300000 sotuv, foyda tannarxdan
        r = c.post("/api/sales", headers=H, json={"items": [{"product_id": kat["id"], "qty": 20}], "paid_cash": 300000, "location": "shop"}); ok(r)
        assert r.json()["total"] == 300000
    print("OK: do'konga berish tarixi va tayyorlash tannarxi")


if __name__ == "__main__":
    run()
