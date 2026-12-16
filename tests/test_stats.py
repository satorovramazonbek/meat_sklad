"""CEO statistikasi: /api/reports/overview va /api/reports/stats raqamlari.  python tests/test_stats.py"""
import os, sys, tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
os.environ.setdefault("SECRET_KEY", "test-secret")
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import Sale  # noqa: E402


def run():
    with TestClient(app) as c:
        tok = c.post("/api/setup", json={"username": "admin", "password": "admin1", "shop_name": "T"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}
        P = lambda n, pr, cp, st, mn=0: c.post("/api/products", headers=H, json={"name": n, "unit": "kg", "price": pr, "cost_price": cp,
                                                                              "initial_stock": st, "min_stock": mn}).json()
        duck, beef, lamb = P("O'rdak", 30000, 20000, 100), P("Mol", 120000, 100000, 50, 5), P("Qo'y", 140000, 120000, 0)
        sale = lambda pid, q: c.post("/api/sales", headers=H, json={"items": [{"product_id": pid, "qty": q}], "paid_cash": 10**9, "location": "shop"}).json()["id"]
        s_today = sale(duck["id"], 20)                       # 600 000 bugun (misol)
        s_y = sale(beef["id"], 2)                             # 240 000 kecha
        s_old = sale(beef["id"], 40)                          # 4 800 000 — 10 kun oldin
        db = SessionLocal()
        for sid, dd in ((s_y, 1), (s_old, 10)):
            s = db.get(Sale, sid); s.created_at = s.created_at - timedelta(days=dd)
        db.commit(); db.close()

        o = c.get("/api/reports/overview?location=shop", headers=H).json()
        t, y = o["periods"]["today"], o["periods"]["yesterday"]
        assert (t["revenue"], t["count"], t["avg_check"], t["profit"]) == (600000, 1, 600000, 200000), t
        assert y["revenue"] == 240000 and t["prev"]["revenue"] == 240000 and t["change"]["revenue"] == 150.0, t
        today = date.today()
        wk = 600000 + (240000 if today.weekday() >= 1 else 0)
        assert o["periods"]["week"]["revenue"] == wk, o["periods"]["week"]
        mo = 600000 + (240000 if today.day >= 2 else 0) + (4800000 if today.day >= 11 else 0)
        assert o["periods"]["month"]["revenue"] == mo, o["periods"]["month"]
        assert [x["name"] for x in o["top"]] == ["Mol", "O'rdak"] and o["top"][0]["qty"] == 42 and o["top"][0]["rank"] == 1, o["top"]
        assert o["top"][1]["velocity"] == round(20 / 30, 3)
        st = o["stock"]
        assert st["products"] == 3 and st["out_count"] == 1 and st["out"][0]["name"] == "Qo'y", st
        # Mol: 8 kg qoldi (minimum 5 dan ko'p), lekin kuniga 3 kg sotilyapti -> 2.7 kunga yetadi: "tez tugayapti"
        assert st["low_count"] == 0 and st["fast_count"] == 1 and st["fast"][0]["name"] == "Mol" and st["fast"][0]["days_left"] == 2.7, st
        d = o["charts"]["day"]["rows"]
        assert len(d) == 30 and d[-1]["total"] == 600000 and d[-2]["total"] == 240000 and sum(r["total"] for r in d) == 5640000, d[-3:]
        assert len(o["charts"]["week"]["rows"]) == 12 and len(o["charts"]["month"]["rows"]) == 12
        assert sum(r["total"] for r in o["charts"]["month"]["rows"]) == 5640000
        # sklad bo'sh
        assert c.get("/api/reports/overview?location=sklad", headers=H).json()["periods"]["today"]["revenue"] == 0

        s = c.get(f"/api/reports/stats?date_from={(today - timedelta(days=6)).isoformat()}&date_to={today.isoformat()}&location=shop&product_id={beef['id']}", headers=H).json()
        assert s["days"] == 7 and s["group"] == "day" and s["summary"]["revenue"] == 840000 and s["prev"]["revenue"] == 4800000, s["summary"]
        assert s["change"]["revenue"] == round((840000 - 4800000) * 100 / 4800000, 1)
        assert [x["name"] for x in s["top"]] == ["O'rdak", "Mol"] and s["least"][0]["name"] == "Qo'y" and s["least"][0]["total"] == 0
        assert sum(r["qty"] for r in s["product"]["series"]) == 2 and len(s["series"]) == 7
        stock = {x["name"]: x for x in s["stock"]}
        assert stock["O'rdak"]["stock"] == 80 and stock["O'rdak"]["velocity"] == round(20 / 7, 3) and stock["O'rdak"]["days_left"] == 28.0
        g = c.get(f"/api/reports/stats?date_from={(today - timedelta(days=89)).isoformat()}&date_to={today.isoformat()}&location=shop", headers=H).json()
        assert g["group"] == "week" and sum(r["total"] for r in g["series"]) == 5640000
        assert c.get("/api/reports/stats?date_from=2026-02-01&date_to=2026-01-01", headers=H).status_code == 400
    print("OK: CEO statistikasi to'g'ri hisoblanadi")


if __name__ == "__main__":
    run()
