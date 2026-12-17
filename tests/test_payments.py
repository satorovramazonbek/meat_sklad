"""Sotuv to'lovlari (naqd, karta, o'tkazma, boshqa, qarz), qarz kuzatuvi (FIFO), qarz to'lovini bekor qilish,
CEO filtrlari va EXE → server sinxron (UUID bilan takrorsiz).

    python tests/test_payments.py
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


def err(c, path, body=None, method=None) -> str:
    try:
        c(path, body, method)
    except AssertionError as e:
        return str(e)
    return ""


def main():
    srv_dir, pc_dir = Path(tempfile.mkdtemp(prefix="gs_pay_srv_")), Path(tempfile.mkdtemp(prefix="gs_pay_pc_"))
    sp, SRV = start("server", srv_dir)
    pp, PC = start("local", pc_dir)
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        pc("/api/setup", {"username": "egasi", "password": "egasi-1"}); pc.login("egasi", "egasi-1")
        pc("/api/users", {"username": "kassir", "full_name": "Kassir Ali", "password": "kassir-1", "role": "seller", "location": "shop"})
        s = C(PC); s.login("kassir", "kassir-1")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 100000, "cost_price": 80000,
                                    "initial_stock": 100, "location": "shop"})
        lamb = pc("/api/products", {"name": "Qo'y go'shti", "unit": "kg", "price": 120000, "cost_price": 90000,
                                    "initial_stock": 100, "location": "shop"})
        firm = pc("/api/customers", {"name": "Restoran Bahor", "kind": "firm", "phone": "+998901112233"})

        print("— Aralash to'lov: 335 000 = naqd 100 000 + karta 150 000 + qarz 85 000")
        it = [{"product_id": beef["id"], "qty": 2.15}, {"product_id": lamb["id"], "qty": 1}]   # 215 000 + 120 000
        a = s("/api/sales", {"items": it, "paid_cash": 100000, "paid_card": 150000, "customer_id": firm["id"]})
        check("jami 335 000, qarz 85 000", a["total"] == 335000 and a["debt"] == 85000, a)
        check("to'langan + qarz = jami", a["paid_cash"] + a["paid_card"] + a["paid_transfer"] + a["paid_other"] + a["debt"] == a["total"])
        check("chekda UUID, kassir va mijoz", len(a["uid"]) == 32 and a["user"] == "Kassir Ali" and a["customer_phone"] == "+998901112233")
        check("sotuvchiga tannarx ko'rinmaydi", "cost_price" not in a["items"][0])

        print("— O'tkazma va boshqa to'lov turlari")
        b = s("/api/sales", {"items": [{"product_id": beef["id"], "qty": 3}], "paid_cash": 50000, "paid_transfer": 200000, "paid_other": 50000})
        check("300 000 = naqd 50 000 + o'tkazma 200 000 + Click 50 000", b["total"] == 300000 and b["paid_transfer"] == 200000
              and b["paid_other"] == 50000 and b["paid_cash"] == 50000 and b["debt"] == 0)
        c = s("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 150000})
        check("naqd ortig'i qaytim bo'ladi, faqat 100 000 yoziladi", c["paid_cash"] == 100000 and c["change"] == 50000)
        check("karta+o'tkazma jamidan oshmaydi", "oshmasin" in err(s, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}],
                                                                                    "paid_card": 60000, "paid_transfer": 50000}))
        check("manfiy summa yo'q", "manfiy" in err(s, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_other": -1}))
        check("xaridorsiz qarz yo'q", "xaridor" in err(s, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 10}))

        print("— Qarz: alohida to'lov operatsiyalari, sotuv o'zgarmaydi")
        d = pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 0.5}], "customer_id": firm["id"]})   # 50 000 qarz
        p1 = s(f"/api/customers/{firm['id']}/payments", {"cash": 30000, "transfer": 30000, "note": "1-to'lov"})
        check("qarz to'lovi 60 000 (naqd + o'tkazma): qoldi 75 000", p1["balance"] == 75000, p1)
        check("qarzdan ortiq to'lab bo'lmaydi", "oshmasin" in err(s, f"/api/customers/{firm['id']}/payments", {"cash": 80000}))
        sa = pc(f"/api/sales/{a['id']}")
        check("dastlabki chek o'zgarmagan (qarz 85 000)", sa["debt"] == 85000 and sa["total"] == 335000)
        check("eng eski qarz avval yopiladi: 85 000 dan 60 000 to'landi, 25 000 qoldi", sa["debt_paid"] == 60000 and sa["debt_left"] == 25000, sa)
        sd = pc(f"/api/sales/{d['id']}")
        check("keyingi qarzli chek hali to'lanmagan", sd["debt_paid"] == 0 and sd["debt_left"] == 50000)
        cd = pc(f"/api/customers/{firm['id']}")
        pays = [e for e in cd["events"] if e["type"] == "payment"]
        check("qarz tarixi: sana, tur, summa", len(pays) == 1 and pays[0]["transfer"] == 30000 and pays[0]["cash"] == 30000 and pays[0]["at"])
        check("mijoz kartasi: olgan 135 000, to'lagan 60 000, qoldi 75 000",
              cd["customer"]["debt_taken"] == 135000 and cd["customer"]["paid"] == 60000 and cd["customer"]["balance"] == 75000)

        print("— Xato to'lov o'chirilmaydi, bekor qilinadi")
        check("sotuvchi bekor qila olmaydi", "403" in err(s, f"/api/customers/{firm['id']}/payments/{p1['id']}/void", {"reason": "x"}))
        r = pc(f"/api/customers/{firm['id']}/payments/{p1['id']}/void", {"reason": "xato summa"})
        check("bekor qilindi: qarz 135 000 ga qaytdi", r["balance"] == 135000)
        cd = pc(f"/api/customers/{firm['id']}")
        pv = [e for e in cd["events"] if e["type"] == "payment"]
        check("yozuv tarixda qoldi (bekor, sababi bilan)", len(pv) == 1 and pv[0]["status"] == "void" and pv[0]["void_reason"] == "xato summa")
        check("ikki marta bekor qilinmaydi", "allaqachon" in err(pc, f"/api/customers/{firm['id']}/payments/{p1['id']}/void", {"reason": "x"}))
        p2 = s(f"/api/customers/{firm['id']}/payments", {"card": 100000})
        check("qayta to'lov 100 000 karta: qoldi 35 000", p2["balance"] == 35000)
        sa, sd = pc(f"/api/sales/{a['id']}"), pc(f"/api/sales/{d['id']}")
        check("FIFO: birinchi chek yopildi (85 000), ikkinchidan 15 000 to'landi",
              sa["debt_left"] == 0 and sd["debt_paid"] == 15000 and sd["debt_left"] == 35000)

        print("— CEO filtrlari va jami ko'rsatkichlar")
        L = pc("/api/sales")
        t = L["totals"]
        check("tushum 335+300+100+50 = 785 000", t["total"] == 785000 and t["count"] == 4, t)
        check("naqd 250 000, karta 150 000, o'tkazma 200 000, boshqa 50 000, qarz 135 000",
              (t["cash"], t["card"], t["transfer"], t["other"], t["debt"]) == (250000, 150000, 200000, 50000, 135000), t)
        check("to'lovlar + qarz = tushum", t["cash"] + t["card"] + t["transfer"] + t["other"] + t["debt"] == t["total"])
        check("qaytarilgan qarz 100 000 (bekor qilingan hisobga olinmaydi)", t["debt_paid"] == 100000 and t["debt_paid_by"]["card"] == 100000)
        check("jami qarzdorlik 35 000", t["total_debt"] == 35000)
        check("kassirlar ro'yxati", {x["name"] for x in L["cashiers"]} == {"Kassir Ali", "egasi"}, L["cashiers"])
        kid = next(x["id"] for x in L["cashiers"] if x["name"] == "Kassir Ali")
        check("kassir bo'yicha: 3 chek", pc(f"/api/sales?user_id={kid}")["totals"]["count"] == 3)
        check("mahsulot bo'yicha (qo'y go'shti): 1 chek", [x["id"] for x in pc(f"/api/sales?product_id={lamb['id']}")["items"]] == [a["id"]])
        check("to'lov turi: o'tkazma", [x["id"] for x in pc("/api/sales?pay=transfer")["items"]] == [b["id"]])
        check("to'lov turi: qarzga (qolgan qarz bilan)", {x["id"]: x["debt_left"] for x in pc("/api/sales?pay=debt")["items"]} == {a["id"]: 0, d["id"]: 35000})
        check("aralash to'lov", {x["id"] for x in pc("/api/sales?pay=mixed")["items"]} == {a["id"], b["id"]})
        pc(f"/api/sales/{c['id']}/void", {"reason": "qaytarildi"})
        t2 = pc("/api/sales")["totals"]
        check("bekor qilingan chek alohida: 1 ta, 100 000", t2["void_count"] == 1 and t2["void_total"] == 100000 and t2["total"] == 685000)
        check("bekor qilinganlar filtri", [x["id"] for x in pc("/api/sales?status=void")["items"]] == [c["id"]])
        st = pc("/api/reports/dashboard")["today"]
        check("hisobot: o'tkazma va boshqa, qarz to'lovi", st["transfer"] == 200000 and st["other"] == 50000 and st["debt_paid"] == 100000, st)

        print("— EXE → server sinxron (UUID, takrorsiz)")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})
        pc("/api/sync/now", {})   # ikkinchi marta — takrorlanmasin
        S = srv("/api/sales")
        check("serverda 4 chek (takrorsiz, ikki marta yuborilsa ham)", len(S["items"]) == 4, len(S["items"]))
        sa = next(x for x in S["items"] if x["uid"] == a["uid"])
        check("serverda to'lovlar bir xil: naqd/karta/qarz", (sa["paid_cash"], sa["paid_card"], sa["debt"]) == (100000, 150000, 85000))
        sb = next(x for x in S["items"] if x["uid"] == b["uid"])
        check("serverda o'tkazma va boshqa", sb["paid_transfer"] == 200000 and sb["paid_other"] == 50000)
        check("serverda kassir va mijoz", sa["user"] == "Kassir Ali" and sa["customer"] == "Restoran Bahor")
        check("serverda jami qarzdorlik 35 000", S["totals"]["total_debt"] == 35000, S["totals"])
        scid = sa["customer_id"]
        scd = srv(f"/api/customers/{scid}")
        sp_ = [e for e in scd["events"] if e["type"] == "payment"]
        check("serverda qarz tarixi: bekor qilingan + amaldagi to'lov", sorted(e["status"] for e in sp_) == ["done", "void"])
        check("serverda chek tafsiloti: qarzdan qolgani", srv(f"/api/sales/{sa['id']}")["debt_left"] == 0)
        check("bekor qilingan chek serverda ham bekor", next(x for x in S["items"] if x["uid"] == c["uid"])["status"] == "void")
        r = srv("/api/sales?pay=transfer")
        check("serverda filtr ishlaydi", [x["uid"] for x in r["items"]] == [b["uid"]])
        print("OK: to'lov turlari, qarz kuzatuvi, CEO filtrlari, sinxron")
    finally:
        sp.terminate(); pp.terminate()


if __name__ == "__main__":
    main()
