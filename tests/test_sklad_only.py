"""Sklad serveri (ONLY_LOC=sklad): do'kon bazasi alohida.  python tests/test_sklad_only.py"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
os.environ.setdefault("SECRET_KEY", "test-secret")
os.environ["ONLY_LOC"] = "sklad"
os.environ["APP_MODE"] = "server"
os.environ["SYNC_KEY"] = "test-sync-key"

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def run():
    with TestClient(app) as c:
        st = c.get("/api/status").json()
        assert st["only_loc"] == "sklad" and "synced_at" not in st, st
        tok = c.post("/api/setup", json={"username": "admin", "password": "admin", "shop_name": "Sklad", "setup_key": "test-sync-key"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}
        ok = lambda r: (r.status_code == 200) or sys.exit(f"FAIL {r.request.url}: {r.status_code} {r.text}")

        # Boshlang'ich qoldiq skladga yoziladi
        r = c.post("/api/products", headers=H, json={"name": "Mol go'shti", "unit": "kg", "price": 120000,
                                                     "cost_price": 100000, "initial_stock": 100}); ok(r)
        beef = r.json()
        assert (beef["wh_stock"], beef["stock"]) == (100, 0), beef

        # Kirim skladga
        r = c.post("/api/stock/in", headers=H, json={"product_id": beef["id"], "qty": 50, "location": "sklad"}); ok(r)
        assert r.json()["wh_stock"] == 150
        # Do'kon bilan ishlash rad etiladi
        assert c.post("/api/stock/in", headers=H, json={"product_id": beef["id"], "qty": 5, "location": "shop"}).status_code == 400
        assert c.post("/api/sales", headers=H, json={"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 10**6,
                                                    "location": "shop"}).status_code == 400

        # Sklad sotuvi
        r = c.post("/api/sales", headers=H, json={"items": [{"product_id": beef["id"], "qty": 10}], "paid_cash": 1_200_000,
                                                 "location": "sklad"}); ok(r)

        # Do'konga berish: faqat skladdan ayiriladi, do'kon qoldig'i o'zgarmaydi
        r = c.post("/api/stock/transfer", headers=H, json={"product_id": beef["id"], "qty": 25.5, "from_loc": "sklad",
                                                          "to_loc": "shop", "receiver": "Ali, 01A123", "note": "5 karobka"}); ok(r)
        assert (r.json()["wh_stock"], r.json()["stock"]) == (114.5, 0), r.json()
        # Skladda yo'q miqdor rad etiladi
        assert c.post("/api/stock/transfer", headers=H, json={"product_id": beef["id"], "qty": 1000, "from_loc": "sklad",
                                                             "to_loc": "shop"}).status_code == 400
        # Do'kondan berish rad etiladi
        assert c.post("/api/stock/transfer", headers=H, json={"product_id": beef["id"], "qty": 1, "from_loc": "shop",
                                                             "to_loc": "sklad"}).status_code == 400

        # Tarixda: bitta yozuv, "Do'konga berildi", qancha kg, kim olib ketdi
        mv = [m for m in c.get(f"/api/stock/moves?product_id={beef['id']}&date_from=2000-01-01", headers=H).json()
              if m["kind"] == "transfer"]
        assert len(mv) == 1, mv
        m = mv[0]
        assert m["kind_text"] == "Do'konga berildi" and m["qty"] == -25.5 and m["location"] == "sklad", m
        assert "Do'konga 25.5 kg berildi" in m["note"] and "5 karobka" in m["note"] and m["receiver"] == "Ali, 01A123", m

        # Qoldiq harakatlardan qayta hisoblansa ham to'g'ri chiqadi
        p = next(x for x in c.get("/api/products", headers=H).json() if x["id"] == beef["id"])
        assert (p["wh_stock"], p["stock"]) == (114.5, 0), p
    print("OK: sklad serveri — do'kon alohida, 'Do'konga berildi' tarixda")


if __name__ == "__main__":
    run()
