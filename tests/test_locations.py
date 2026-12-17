"""Tovarlar ro'yxati joy bo'yicha: skladga qo'shilgan — faqat Skladda, do'konga qo'shilgan — faqat Do'konda;
skladdan do'konga berilgan — ikkalasida. Sinxrondan keyin ham shunday.

    python tests/test_locations.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_sync import KEY, C, start  # noqa: E402


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def names(c, loc):
    return sorted(p["name"] for p in c(f"/api/products?location={loc}"))


def main():
    srv_dir, pc_dir = Path(tempfile.mkdtemp(prefix="gs_loc_srv_")), Path(tempfile.mkdtemp(prefix="gs_loc_pc_"))
    sp, SRV = start("server", srv_dir)
    pp, PC = start("local", pc_dir)
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        pc("/api/setup", {"username": "egasi", "password": "egasi-1"}); pc.login("egasi", "egasi-1")
        a = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 1, "initial_stock": 10, "location": "sklad"})
        pc("/api/products", {"name": "Qo'y go'shti", "unit": "kg", "price": 1, "initial_stock": 5, "location": "shop"})
        pc("/api/products", {"name": "Tovuq", "unit": "kg", "price": 1, "location": "sklad"})          # qoldiqsiz
        pc("/api/products", {"name": "Kotlet", "unit": "dona", "price": 1, "semi": True, "location": "shop"})
        check("Skladda: faqat skladga qo'shilganlar", names(pc, "sklad") == ["Mol go'shti", "Tovuq"], names(pc, "sklad"))
        check("Do'konda: faqat do'konga qo'shilganlar", names(pc, "shop") == ["Kotlet", "Qo'y go'shti"], names(pc, "shop"))
        check("joy berilmasa — hammasi (kirim, yorliq uchun)", len(pc("/api/products")) == 4)
        pc("/api/stock/transfer", {"product_id": a["id"], "qty": 3, "from_loc": "sklad", "to_loc": "shop"})
        check("skladdan do'konga berilgan tovar do'konda ham", "Mol go'shti" in names(pc, "shop") and "Mol go'shti" in names(pc, "sklad"))
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})
        check("serverda (WebApp) ham shunday: sklad", names(srv, "sklad") == ["Mol go'shti", "Tovuq"], names(srv, "sklad"))
        check("serverda (WebApp) ham shunday: do'kon", names(srv, "shop") == ["Kotlet", "Mol go'shti", "Qo'y go'shti"], names(srv, "shop"))
        print("OK: tovarlar joy bo'yicha ajratilgan")
    finally:
        sp.terminate(); pp.terminate()


if __name__ == "__main__":
    main()
