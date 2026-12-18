"""Omborchi roli, xarajatlar, sof foyda, sinxron va botga har bir sotuv/xarajat xabari.

    python tests/test_expenses.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_sync import KEY, C, start  # noqa: E402


def check(msg, cond):
    print(("  OK  " if cond else "  XATO ") + msg)
    if not cond:
        raise SystemExit(1)


def err(c, path, body=None, method=None) -> str:
    try:
        c(path, body, method)
    except AssertionError as e:
        return str(e)
    return ""


def main():
    srv_dir = Path(tempfile.mkdtemp(prefix="gosht_exp_srv_"))
    pc_dir = Path(tempfile.mkdtemp(prefix="gosht_exp_pc_"))
    sp, SRV = start("server", srv_dir)
    pp, PC = start("local", pc_dir)
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY})
        pc("/api/setup", {"username": "dokon", "password": "dokon-1"})
        srv.login(); pc.login("dokon", "dokon-1")

        # --- omborchi (kompyuterda yaratiladi) ---
        pc("/api/users", {"username": "ombor", "full_name": "Omborchi Ali", "password": "ombor-9", "role": "keeper", "location": ""})
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 140000, "cost_price": 120000})
        k = C(PC); k.login("ombor", "ombor-9")
        r = k("/api/stock/in", {"product_id": beef["id"], "qty": 50, "cost_price": 120000, "price": 999, "location": "sklad"})
        check("omborchi skladga kirim qiladi", r["wh_stock"] == 50)
        check("omborchi sotish narxini o'zgartira olmaydi", r["price"] == 140000)
        r = k("/api/stock/in", {"product_id": beef["id"], "qty": 30, "location": "shop"})
        check("omborchi do'konga kirim qiladi", r["stock"] == 30)
        check("omborchi sota olmaydi", "403" in err(k, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 140000}))
        check("omborchi hisobdan chiqara olmaydi", "403" in err(k, "/api/stock/writeoff", {"product_id": beef["id"], "qty": 1}))
        r = k("/api/products", {"name": "Qo'y jigari", "unit": "kg", "price": 90000, "cost_price": 70000, "initial_stock": 12, "location": "sklad"})
        check("omborchi yangi tovar yaratadi, qoldig'i skladga", (r["wh_stock"], r["stock"]) == (12, 0))
        liver = r
        check("omborchi tovarni tahrirlay olmaydi", "403" in err(k, f"/api/products/{liver['id']}", {"name": "x", "price": 1}, "PUT"))
        check("omborchi tovarni o'chira olmaydi", "403" in err(k, f"/api/products/{liver['id']}", method="DELETE"))
        check("bir xil nomli tovar qayta yaratilmaydi", "409" in err(k, "/api/products", {"name": "qo'y jigari ", "unit": "kg"}))
        check("omborchi ko'chira olmaydi", "403" in err(k, "/api/stock/transfer", {"product_id": beef["id"], "qty": 1}))

        # --- xarajatlar ---
        k("/api/expenses", {"kind": "advance", "worker": "Sardor", "amount": 500000, "location": "shop", "note": "dekabr"})
        k("/api/expenses", {"kind": "deduct", "worker": "Sardor", "amount": 50000, "location": "shop", "note": "kamomad"})
        k("/api/expenses", {"kind": "other", "category": "Svet", "amount": 300000, "location": "sklad"})
        check("xodim ismisiz avans rad etiladi", "400" in err(k, "/api/expenses", {"kind": "advance", "amount": 1000}))
        check("0 summa rad etiladi", "400" in err(k, "/api/expenses", {"kind": "other", "category": "x", "amount": 0}))
        sel = C(PC); pc("/api/users", {"username": "sotuvchi1", "password": "sot-12345", "role": "seller", "location": "shop"})
        sel.login("sotuvchi1", "sot-12345")
        check("sotuvchi xarajat kirita olmaydi", "403" in err(sel, "/api/expenses", {"kind": "other", "category": "x", "amount": 5}))
        check("sotuvchi xarajatlarni ko'rmaydi", "403" in err(sel, "/api/expenses"))
        check("sotuvchi tovar yarata olmaydi", "403" in err(sel, "/api/products", {"name": "Yangi", "unit": "kg"}))
        r = k("/api/expenses")
        check("kassadan chiqqan = avans + boshqa (ushlab qolish kirmaydi)", r["cash_out"] == 800000)
        w = r["workers"][0]
        check("xodim bo'yicha jamlanma", (w["worker"], w["advance"], w["deduct"]) == ("Sardor", 500000, 50000))
        r = k("/api/expenses?location=shop")
        check("joy bo'yicha filtr", r["cash_out"] == 500000 and len(r["items"]) == 2)
        # sotuv: 2 kg × 140000, foyda 2×20000 = 40000
        pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 2}], "paid_cash": 280000, "location": "shop"})
        st = pc("/api/reports/stats?location=shop")
        check("Statistika: sof foyda = foyda − xarajat", st["summary"]["profit"] == 40000 and st["net"] == 40000 - 500000)
        ov = pc("/api/reports/overview?location=shop")
        check("Bosh sahifa: oylik xarajat", ov["periods"]["month"]["expenses"] == 500000)
        # omborchi o'zinikini o'chira oladi, boshqanikini — yo'q
        mine = k("/api/expenses?kind=other")["items"][0]
        pc("/api/expenses", {"kind": "other", "category": "Ijara", "amount": 1000000, "location": "shop"})
        other = next(x for x in k("/api/expenses?kind=other")["items"] if x["category"] == "Ijara")
        check("omborchi boshqaning yozuvini o'chira olmaydi", "403" in err(k, f"/api/expenses/{other['id']}", method="DELETE"))
        k(f"/api/expenses/{mine['id']}", method="DELETE")
        pc(f"/api/expenses/{other['id']}", method="DELETE")

        # --- sinxron: xarajat, omborchi va sotuv serverga boradi ---
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        r = pc("/api/sync/now", {})
        check("sinxron xatosiz", not r["last_error"])
        e = srv("/api/expenses?date_from=2000-01-01")
        check("xarajatlar serverda (o'chirilganlari yo'q)", sorted(x["kind"] for x in e["items"]) == ["advance", "deduct"])
        check("kiritgan odam ham ko'chdi", e["items"][0]["user"] == "Omborchi Ali")
        check("omborchi serverda ham bor", any(u["username"] == "ombor" and u["role"] == "keeper" for u in srv("/api/users")))
        srv("/api/expenses", {"kind": "salary", "worker": "Sardor", "amount": 2000000, "location": "sklad"})
        pc("/api/sync/now", {})
        check("serverdagi xarajat kompyuterga keldi", any(x["kind"] == "salary" for x in pc("/api/expenses?date_from=2000-01-01")["items"]))

        # --- bot: har bir sotuv / xarajat egasiga ---
        os.environ.update({"APP_MODE": "server", "DATA_DIR": str(srv_dir), "DATABASE_URL": f"sqlite:///{srv_dir}/meat.db",
                           "SECRET_KEY": "x", "TELEGRAM_BOT_TOKEN": "test"})
        sys.path.insert(0, str(ROOT / "backend"))
        import bot
        sent = []
        bot.send = lambda chat, text, kb=None, inline=None: sent.append((chat, text))
        admin = next(u for u in srv("/api/users") if u["username"] == "admin")
        srv(f"/api/users/{admin['id']}", {**admin, "telegram_id": 777001, "password": ""}, "PUT")
        bot.feed_once()
        check("serverda kiritilgan oylik (Sardor) haqida server boti yozdi", any("Sardor" in t for _, t in sent))
        sent.clear()
        check("qayta yuborilmaydi", bot.feed_once() == 0 and not sent)
        # kompyuterda bo'lgan sotuv haqida kompyuterning o'zi yozadi — server boti takrorlamaydi
        pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 0.5}], "paid_cash": 70000, "location": "shop"})
        pc("/api/sync/now", {})
        check("kompyuterdan kelgan sotuv haqida server boti yozmaydi (exe o'zi yozadi)", bot.feed_once() == 0 and not sent)
        # serverda (WebApp/Telegram) bo'lganlar haqida — server boti
        ks = C(SRV); ks.login("ombor", "ombor-9")
        sbeef = next(p for p in srv("/api/products") if p["name"] == "Mol go'shti")
        srv("/api/sales", {"items": [{"product_id": sbeef["id"], "qty": 1.5}], "paid_cash": 100000, "paid_card": 110000, "location": "shop"})
        ks("/api/expenses", {"kind": "advance", "worker": "Jasur", "amount": 300000, "location": "shop"})
        ks("/api/products", {"name": "Bedana", "unit": "dona", "price": 8000, "cost_price": 6000, "initial_stock": 40, "location": "shop"})
        kat = ks("/api/products", {"name": "Katlet", "unit": "dona", "price": 15000, "semi": True})
        check("yarim tayyor mahsulot oldindan yaratiladi (qoldiq 0)", kat["semi"] and kat["stock"] == 0 and kat["wh_stock"] == 0)
        r = ks("/api/stock/produce", {"output_id": kat["id"], "output_qty": 20, "location": "shop",
                                      "inputs": [{"product_id": sbeef["id"], "qty": 1}]})
        check("omborchi do'kon go'shtidan katlet tayyorlaydi", r["product"]["stock"] == 20 and r["unit_cost"] == 6000)
        bot.feed_once()
        txt = "\n".join(t for _, t in sent)
        check("sotuv xabari egasiga ketdi", sent and all(c == 777001 for c, _ in sent))
        check("xabarda tovar, miqdor, narx, jami, to'lov, sotuvchi", all(s in txt for s in
              ("Mol go'shti", "1,5 kg", "140 000", "Jami: 210 000", "naqd 100 000", "karta 110 000", "Sotuvchi:")))
        check("xabarda qolgan qoldiq", "qoldi 25 kg" in txt)
        check("xarajat xabari", "Avans" in txt and "Jasur" in txt and "300 000" in txt and "Omborchi Ali" in txt)
        check("yangi tovar xabari", "Yangi tovar qo'shildi: Bedana" in txt and "8 000" in txt and "Do'konga keldi: 40 dona" in txt
              and "Qo'shdi: Omborchi Ali" in txt)
        check("tayyorlash xabari", "Tayyorlandi № " in txt and "Katlet +20 dona" in txt and "Mol go'shti — 1 kg olindi" in txt)
        n = len(sent)
        bot.feed_once()
        check("qayta yuborilmaydi", len(sent) == n)
        # bekor qilish xabari
        sale = srv("/api/sales?date_from=2000-01-01&location=shop")["items"][0]
        srv(f"/api/sales/{sale['id']}/void", {"reason": "xato"})
        bot.feed_once()
        check("bekor qilingan chek xabari", "bekor qilindi" in sent[-1][1])
        # o'chirib qo'yilsa — yubormaydi
        srv("/api/settings", {"bot_notify_sales": False}, "PUT")
        srv("/api/sales", {"items": [{"product_id": sbeef["id"], "qty": 1}], "paid_cash": 140000, "location": "shop"})
        n = len(sent); bot.feed_once()
        check("sozlamada o'chirilsa yuborilmaydi", len(sent) == n)
    finally:
        sp.terminate(); pp.terminate()
    print("OK: omborchi, xarajatlar, sof foyda, sinxron, bot xabarlari")


if __name__ == "__main__":
    main()
