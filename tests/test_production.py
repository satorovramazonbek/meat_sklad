"""Ishlab chiqarish (yarim tayyor mahsulotlar) — to'liq ssenariy, bekor qilish, bir nechta xom ashyo,
xom ashyo yetishmasligi, parallel operatsiyalar, sinxron.

    python tests/test_production.py
"""
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_sync import KEY, C, start  # noqa: E402


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def err(c, path, body=None, method=None) -> str:
    try:
        c(path, body, method)
    except AssertionError as e:
        return str(e)
    return ""


def prod(c, pid):
    return next(p for p in c("/api/products?all=true") if p["id"] == pid)


def main():
    srv_dir, pc_dir = Path(tempfile.mkdtemp(prefix="gs_prod_srv_")), Path(tempfile.mkdtemp(prefix="gs_prod_pc_"))
    sp, SRV = start("server", srv_dir)
    pp, PC = start("local", pc_dir)
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        pc("/api/setup", {"username": "egasi", "password": "egasi-1"}); pc.login("egasi", "egasi-1")
        pc("/api/users", {"username": "ombor", "full_name": "Omborchi", "password": "ombor-1", "role": "keeper"})
        pc("/api/users", {"username": "sot", "full_name": "Sotuvchi", "password": "sot-1234", "role": "seller", "location": "shop"})
        k, s = C(PC), C(PC)
        k.login("ombor", "ombor-1"); s.login("sot", "sot-1234")

        print("— Asosiy ssenariy")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 130000, "cost_price": 100000,
                                    "initial_stock": 50, "location": "shop"})
        check("magazinga 50 kg mol go'shti (tannarx 100 000)", beef["stock"] == 50 and beef["cost_price"] == 100000)
        check("yarim tayyor kg bo'lmaydi",
              "DONA" in err(pc, "/api/products", {"name": "Qiyma", "unit": "kg", "price": 1, "semi": True}))
        kat = pc("/api/products", {"name": "Kotlet", "unit": "dona", "price": 15000, "semi": True, "barcode": "4780001112223"})
        check("Kotlet yaratildi: dona, narx 15 000, qoldiq 0", kat["semi"] and kat["unit"] == "dona" and kat["price"] == 15000 and kat["stock"] == 0)
        check("yarim tayyorlar ro'yxati", [p["name"] for p in pc("/api/products?semi=true")] == ["Kotlet"])
        check("oddiy tovar tayyor mahsulot bo'la olmaydi", "yarim tayyor mahsulot emas" in err(pc, "/api/productions",
              {"output_id": beef["id"], "output_qty": 1, "inputs": [{"product_id": kat["id"], "qty": 1}]}))
        r = k("/api/productions", {"output_id": kat["id"], "output_qty": 20, "location": "shop",
                                   "inputs": [{"product_id": beef["id"], "qty": 2}]})
        check("omborchi tasdiqladi: № va 1 dona tannarxi 10 000", r["unit_cost"] == 10000 and r["total_cost"] == 200000 and r["no"])
        check("sotuv narxi o'zgarmadi (15 000)", r["product"]["price"] == 15000 and r["price"] == 15000)
        check("mol go'shti 48 kg", prod(pc, beef["id"])["stock"] == 48)
        check("kotlet 20 dona", prod(pc, kat["id"])["stock"] == 20)
        check("kotlet tannarxi 10 000", prod(pc, kat["id"])["cost_price"] == 10000)
        p1 = r["id"]
        d = pc(f"/api/productions/{p1}")
        check("tafsilot: xom ashyo, miqdor, tannarx, kim", d["inputs"] == [{"product_id": beef["id"], "name": "Mol go'shti", "unit": "kg",
              "qty": 2.0, "cost_price": 100000, "sum": 200000}] and d["user"] == "Omborchi" and d["profit_per_unit"] == 5000, d)
        mv = pc(f"/api/stock/moves?product_id={kat['id']}&date_from=2000-01-01")
        check("ombor tarixida kirim", any(m["kind"] == "produce" and m["qty"] == 20 for m in mv))
        # kassa: shtrix-kod va nom bo'yicha topiladi, dona bilan sotiladi
        check("shtrix-kod bilan topiladi", s("/api/products/scan/4780001112223")["product"]["id"] == kat["id"])
        check("nom bilan topiladi", [p["id"] for p in s("/api/products?q=kotl")] == [kat["id"]])
        check("1,5 dona sotilmaydi", "400" in err(s, "/api/sales", {"items": [{"product_id": kat["id"], "qty": 1.5}], "paid_cash": 30000}))
        sale = s("/api/sales", {"items": [{"product_id": kat["id"], "qty": 5}], "paid_cash": 75000, "location": "shop"})
        check("kassada 5 dona: 75 000 so'm", sale["total"] == 75000)
        check("kotlet 15 dona", prod(pc, kat["id"])["stock"] == 15)
        check("sotuvda xom ashyo qayta ayrilmadi (48 kg)", prod(pc, beef["id"])["stock"] == 48)
        st = pc("/api/reports/stats?location=shop")
        check("foyda: 5 × (15 000 − 10 000) = 25 000", st["summary"]["profit"] == 25000 and st["summary"]["revenue"] == 75000, st["summary"])
        rep = pc("/api/productions/report?location=shop")["items"][0]
        check("hisobot: tayyorlandi 20, sotildi 5, tushum 75 000, foyda 25 000, qoldiq 15",
              (rep["made_qty"], rep["sold_qty"], rep["revenue"], rep["profit"], rep["stock"], rep["avg_unit_cost"]) == (20, 5, 75000, 25000, 15, 10000), rep)
        check("omborchi hisobotda foydani ko'rmaydi", "profit" not in k("/api/productions/report")["items"][0])

        print("— Xom ashyo yetishmasligi")
        e = err(pc, "/api/productions", {"output_id": kat["id"], "output_qty": 10, "inputs": [{"product_id": beef["id"], "qty": 60}]})
        check("yetmasa rad etiladi", "yetarli emas" in e and "60" in e, e)
        check("hech narsa o'zgarmadi", prod(pc, beef["id"])["stock"] == 48 and prod(pc, kat["id"])["stock"] == 15)

        print("— Bir nechta xom ashyo")
        lamb = pc("/api/products", {"name": "Qo'y go'shti", "unit": "kg", "price": 140000, "cost_price": 110000, "initial_stock": 10})
        e = err(pc, "/api/productions", {"output_id": kat["id"], "output_qty": 25,
                                         "inputs": [{"product_id": beef["id"], "qty": 2}, {"product_id": lamb["id"], "qty": 11}]})
        check("bittasi yetmasa — birortasi ham ayrilmaydi", "Qo'y go'shti" in e and prod(pc, beef["id"])["stock"] == 48)
        r = pc("/api/productions", {"output_id": kat["id"], "output_qty": 25,
                                    "inputs": [{"product_id": beef["id"], "qty": 2}, {"product_id": lamb["id"], "qty": 1}]})
        check("2 kg mol + 1 kg qo'y = 310 000 / 25 = 12 400", r["total_cost"] == 310000 and r["unit_cost"] == 12400)
        check("qoldiqlar: mol 46, qo'y 9, kotlet 40", (prod(pc, beef["id"])["stock"], prod(pc, lamb["id"])["stock"], prod(pc, kat["id"])["stock"]) == (46, 9, 40))
        check("kotlet o'rtacha tannarxi (15×10 000 + 25×12 400)/40 = 11 500", prod(pc, kat["id"])["cost_price"] == 11500)
        p2 = r["id"]
        check("bir xil xom ashyo ikki qatorda rad etiladi", "ikki marta" in err(pc, "/api/productions", {"output_id": kat["id"], "output_qty": 1,
              "inputs": [{"product_id": beef["id"], "qty": 1}, {"product_id": beef["id"], "qty": 1}]}))

        print("— Bekor qilish")
        check("omborchi bekor qila olmaydi", "403" in err(k, f"/api/productions/{p2}/void", {"reason": "xato"}))
        check("sababsiz bekor qilinmaydi", "sabab" in err(pc, f"/api/productions/{p2}/void", {"reason": ""}))
        v = pc(f"/api/productions/{p2}/void", {"reason": "miqdor xato yozildi"})
        check("bekor qilindi, kim va sabab saqlandi", v["status"] == "void" and v["void_user"] and v["void_reason"] == "miqdor xato yozildi")
        check("qoldiqlar qaytdi: mol 48, qo'y 10, kotlet 15",
              (prod(pc, beef["id"])["stock"], prod(pc, lamb["id"])["stock"], prod(pc, kat["id"])["stock"]) == (48, 10, 15))
        check("kotlet tannarxi qaytdi (10 000)", prod(pc, kat["id"])["cost_price"] == 10000)
        check("tarix o'chmaydi: asl va teskari harakatlar", len(v["moves"]) == 6 and sum(m["kind"] == "produce_void" for m in v["moves"]) == 3)
        check("ikki marta bekor qilinmaydi", "allaqachon" in err(pc, f"/api/productions/{p2}/void", {"reason": "x"}))
        s("/api/sales", {"items": [{"product_id": kat["id"], "qty": 10}], "paid_cash": 150000})
        e = err(pc, f"/api/productions/{p1}/void", {"reason": "x"})
        check("tayyor mahsulot sotilgan bo'lsa bekor qilinmaydi (manfiy qoldiq bo'lmaydi)", "sotilgan" in e and prod(pc, kat["id"])["stock"] == 5, e)
        lst = pc("/api/productions?date_from=2000-01-01")
        check("tarix ro'yxati: 2 ta (1 bekor), jami 20 dona", len(lst["items"]) == 2 and lst["totals"]["count"] == 1 and lst["totals"]["qty"] == 20)
        check("sotuvchi tarixni ko'rmaydi", "403" in err(s, "/api/productions"))

        print("— Parallel operatsiyalar")
        pc("/api/stock/in", {"product_id": beef["id"], "qty": 2, "location": "shop"})   # 50 kg
        base = prod(pc, beef["id"])["stock"]
        results = []

        def worker(i):
            cl = C(PC); cl.login("egasi", "egasi-1")
            try:
                if i % 2:
                    cl("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000})
                else:
                    cl("/api/productions", {"output_id": kat["id"], "output_qty": 10, "inputs": [{"product_id": beef["id"], "qty": 1}]})
                results.append(True)
            except AssertionError as e:
                results.append(str(e))
        ths = [threading.Thread(target=worker, args=(i,)) for i in range(40)]
        [t.start() for t in ths]; [t.join() for t in ths]
        okn = sum(r is True for r in results)
        after = prod(pc, beef["id"])["stock"]
        check(f"40 ta parallel so'rov: {okn} bajarildi, qoldiq {base} − {okn} = {after}", after == base - okn and okn == 40, results[:3])
        mv = pc(f"/api/stock/moves?product_id={beef['id']}&date_from=2000-01-01&limit=5000")
        check("qoldiq harakatlar yig'indisiga teng", abs(sum(m["qty"] for m in mv) - after) < 1e-6)
        # qoldiqdan ko'p parallel so'rov — manfiyga tushmaydi
        rest = after
        results.clear()

        def grab():
            cl = C(PC); cl.login("egasi", "egasi-1")
            try:
                cl("/api/productions", {"output_id": kat["id"], "output_qty": 1, "inputs": [{"product_id": beef["id"], "qty": 4}]})
                results.append(True)
            except AssertionError as e:
                results.append(str(e))
        ths = [threading.Thread(target=grab) for _ in range(int(rest // 4) + 6)]
        [t.start() for t in ths]; [t.join() for t in ths]
        check(f"qoldiq ({rest:g} kg) dan ko'p so'rov: {sum(r is True for r in results)} ta bajarildi, qoldiq manfiy emas",
              prod(pc, beef["id"])["stock"] >= 0 and sum(r is True for r in results) == int(rest // 4))

        print("— Sinxron")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        r = pc("/api/sync/now", {})
        check("sinxron xatosiz", not r["last_error"], r["last_error"])
        sl = srv("/api/productions?date_from=2000-01-01&limit=2000")
        check("operatsiyalar serverda (bekor qilingani bilan)", len(sl["items"]) == len(pc("/api/productions?date_from=2000-01-01&limit=2000")["items"])
              and any(x["status"] == "void" for x in sl["items"]))
        sk = next(p for p in srv("/api/products?all=true") if p["name"] == "Kotlet")
        check("serverda kotlet: yarim tayyor, qoldiq bir xil", sk["semi"] and sk["stock"] == prod(pc, kat["id"])["stock"])
        d = srv(f"/api/productions/{sl['items'][-1]['id']}")
        check("serverda tafsilot (xom ashyo) bor", d["inputs"] and d["inputs"][0]["name"] == "Mol go'shti")
    finally:
        sp.terminate(); pp.terminate()
    print("OK: ishlab chiqarish moduli")


if __name__ == "__main__":
    main()
