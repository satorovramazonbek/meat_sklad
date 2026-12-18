"""EXE + WebApp + Telegram integratsiyasi: operatsiyalar jurnali (event, UUID), qisman qaytarish, qarz to'lovi,
bekor qilish, internet uzilishi va qayta ulanish, takroriy yuborish, solishtirish (reconciliation), qurilma ID,
Telegram xatosi va qayta urinish.

    python tests/test_integration.py
"""
import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

TOKEN = "777:int-token"
got, fake = [], {"down": False}


class TG(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if fake["down"]:
            self.send_response(502); self.end_headers(); return
        got.append(body)
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *a):
        pass


tg = ThreadingHTTPServer(("127.0.0.1", 0), TG)
threading.Thread(target=tg.serve_forever, daemon=True).start()
os.environ["TELEGRAM_API"] = f"http://127.0.0.1:{tg.server_port}"
os.environ["TELEGRAM_BOT_TOKEN"] = TOKEN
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


def wait(cond, sec=30):
    t = time.time()
    while time.time() - t < sec:
        if cond():
            return True
        time.sleep(0.3)
    return False


def texts():
    return [b["text"] for b in got]


def main():
    srv_dir, pc_dir = Path(tempfile.mkdtemp(prefix="gs_int_srv_")), Path(tempfile.mkdtemp(prefix="gs_int_pc_"))
    sp, SRV = start("server", srv_dir)
    pp, PC = start("local", pc_dir)
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        admin = next(u for u in srv("/api/users") if u["username"] == "admin")
        srv(f"/api/users/{admin['id']}", {**admin, "telegram_id": 555001, "password": ""}, "PUT")
        pc("/api/setup", {"username": "egasi", "password": "egasi-1", "shop_name": "Markaz do'koni"}); pc.login("egasi", "egasi-1")
        pc("/api/users", {"username": "kassa", "full_name": "Kassir Ali", "password": "kassa-12", "role": "seller", "location": "shop"})
        sel = C(PC); sel.login("kassa", "kassa-12")

        print("— Internet yo'q: hamma operatsiya lokal bazada, jurnalda «navbatda»")
        pc("/api/sync/config", {"url": "http://127.0.0.1:9", "key": KEY, "interval_minutes": 20}, "PUT")   # server yo'q
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 130000, "cost_price": 100000,
                                    "initial_stock": 50, "location": "shop"})
        firm = pc("/api/customers", {"name": "Restoran Bahor", "kind": "firm", "phone": "+998901234567"})
        s1 = sel("/api/sales", {"items": [{"product_id": beef["id"], "qty": 2}], "paid_cash": 100000, "paid_card": 100000,
                                "customer_id": firm["id"]})     # 260 000: naqd 100 000 + karta 100 000 + qarz 60 000
        r = pc("/api/sync/now", {})
        check("sinxron xatosi yozildi (server yo'q)", bool(r["last_error"]))
        ev = pc("/api/events")
        kinds = [e["kind"] for e in ev["items"]]
        check("jurnalda: yangi tovar va sotuv", "product.created" in kinds and "sale.created" in kinds, kinds)
        check("hammasi serverga yuborilmagan (navbatda)", all(e["sync"] == "queued" for e in ev["items"]) and ev["queue"]["sync_pending"] >= 2)
        se = next(e for e in ev["items"] if e["kind"] == "sale.created")
        d = pc(f"/api/events/{se['id']}")["data"]
        check("sotuv eventi: UUID, magazin, chek, mahsulotlar, to'lov, jami", len(se["uid"]) == 32 and d["store"]["name"] == "Markaz do'koni"
              and d["receipt_no"] == s1["no"] and d["products"][0] == {"product_id": beef["id"], "name": "Mol go'shti", "quantity": 2.0,
                                                                       "unit": "kg", "unit_price": 130000, "total": 260000}
              and d["payment"] == {"cash": 100000, "card": 100000, "transfer": 0, "other": 0, "debt": 60000, "total_paid": 200000,
                                   "total_debt": 60000, "status": "partial"} and d["total_amount"] == 260000, d)
        check("eventda kassir va qurilma ID", d["user"]["name"] == "Kassir Ali" and se["device"].startswith("pc-"))

        print("— Qayta ulanish: navbatdagilar avtomatik yuboriladi")
        pc("/api/sync/config/unlock", {"current_key": KEY})
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20, "current_key": KEY}, "PUT")
        r = pc("/api/sync/now", {})
        check("sinxron xatosiz", not r["last_error"], r["last_error"])
        ev = pc("/api/events")
        check("hamma event serverga yetdi", all(e["sync"] == "sent" for e in ev["items"] if e["src"] == "pc") and ev["queue"]["sync_pending"] == 0)
        sev = srv("/api/events")
        check("serverda eventlar (o'sha UUID bilan)", {e["uid"] for e in ev["items"]} <= {e["uid"] for e in sev["items"]})
        check("serverda: «kompyuterdan keldi»", all(e["sync"] == "received" for e in sev["items"] if e["src"] == "pc"))
        dv = srv("/api/sync/devices")["items"]
        check("serverda qurilma ID va versiya ko'rinadi", any(x["device_id"] == se["device"] and x["version"] for x in dv), dv)
        check("Telegram: sotuv xabari kompyuterdan keldi (magazin nomi, to'lov holati)",
              wait(lambda: any("Sotuv №" in t and "Markaz do'koni" in t and "qisman qarzga" in t for t in texts()), 25), texts())
        check("sotuv xabari egasiga (555001)", all(b["chat_id"] == 555001 for b in got))

        print("— Takroriy yuborish: statistikaga ikki marta qo'shilmaydi")
        con = sqlite3.connect(pc_dir / "meat.db")
        con.execute("UPDATE sales SET rev = rev + 100000"); con.execute("UPDATE events SET rev = rev + 100000")
        con.execute("UPDATE app_meta SET value = CAST(value AS INTEGER) + 200000 WHERE key = 'rev'"); con.commit(); con.close()
        pc("/api/sync/now", {})
        t = srv("/api/sales")["totals"]
        check("serverda 1 ta sotuv, 260 000 (qayta yuborilsa ham)", t["count"] == 1 and t["total"] == 260000, t)
        check("eventlar ham takrorlanmadi", len(srv("/api/events?kind=sale.created")["items"]) == 1)

        print("— Qarz to'lovi (alohida operatsiya)")
        p1 = sel(f"/api/customers/{firm['id']}/payments", {"cash": 20000, "card": 10000})
        check("qarz 60 000 → 30 000", p1["balance"] == 30000)
        check("Telegram: qarz to'landi xabari", wait(lambda: any("Qarz to'landi: 30 000" in t and "60 000 → <b>30 000" in t for t in texts()), 25),
              texts()[-2:])

        print("— Mahsulot qaytarish (qisman)")
        it = pc(f"/api/sales/{s1['id']}")["items"][0]
        check("sotuvchi qaytara olmaydi", "403" in err(sel, f"/api/sales/{s1['id']}/return", {"items": [{"sale_item_id": it["id"], "qty": 1}], "reason": "x"}))
        check("sababsiz qaytarilmaydi", "sabab" in err(pc, f"/api/sales/{s1['id']}/return", {"items": [{"sale_item_id": it["id"], "qty": 1}]}))
        check("sotilgandan ko'p qaytarilmaydi", "qaytarish mumkin" in err(pc, f"/api/sales/{s1['id']}/return",
                                                                           {"items": [{"sale_item_id": it["id"], "qty": 3}], "reason": "x"}))
        r = pc(f"/api/sales/{s1['id']}/return", {"items": [{"sale_item_id": it["id"], "qty": 0.5}], "refund": "cash", "reason": "sifatsiz"})
        x = r["return"]
        check("0,5 kg = 65 000: avval qolgan qarz (30 000) yopiladi, 35 000 naqd qaytariladi",
              (x["total"], x["debt_reduce"], x["refund_cash"]) == (65000, 30000, 35000), x)
        check("mijoz qarzi 0", r["customer_debt"] == 0)
        check("tovar omborga qaytdi: 48 → 48,5", next(p for p in pc("/api/products") if p["id"] == beef["id"])["stock"] == 48.5)
        check("dastlabki sotuv o'zgarmagan", pc(f"/api/sales/{s1['id']}")["total"] == 260000 and pc(f"/api/sales/{s1['id']}")["debt"] == 60000)
        check("ikkinchi qaytarish: qolgani 1,5 kg dan oshmaydi", "1.5" in err(pc, f"/api/sales/{s1['id']}/return",
                                                                              {"items": [{"sale_item_id": it["id"], "qty": 2}], "reason": "x"}))
        check("qaytarish bo'lgan chekni butunlay bekor qilib bo'lmaydi", "qaytarilgan" in err(pc, f"/api/sales/{s1['id']}/void", {"reason": "x"}))
        dsh = pc("/api/reports/dashboard")["today"]
        check("hisobot: sotuv 260 000, qaytdi 65 000, sof tushum 195 000", (dsh["gross"], dsh["returns"], dsh["revenue"]) == (260000, 65000, 195000), dsh)
        check("foyda: (260−200) − (65−50) = 45 000", dsh["profit"] == 45000, dsh["profit"])
        check("naqd tushum: 100 000 + 20 000 qarzdan − 35 000 qaytarildi = 85 000", dsh["cash_in"] == 85000, dsh["cash_in"])
        top = pc("/api/reports/dashboard")["top"][0]
        check("mahsulot bo'yicha: 1,5 kg, 195 000", (top["qty"], top["total"], top["returned_qty"]) == (1.5, 195000, 0.5), top)
        check("Telegram: qaytarish xabari", wait(lambda: any("Mahsulot qaytarildi" in t and "qarzdan ayirildi 30 000" in t
                                                            and "naqd qaytarildi 35 000" in t for t in texts()), 25))
        cd = pc(f"/api/customers/{firm['id']}")
        check("mijoz tarixida qaytarish va qarz 0", any(e["type"] == "return" for e in cd["events"]) and cd["customer"]["balance"] == 0)

        print("— Bekor qilish")
        s2 = sel("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000})
        pc(f"/api/sales/{s2['id']}/void", {"reason": "xato urildi"})
        check("Telegram: bekor qilish xabari", wait(lambda: any(f"Chek № {s2['no']} bekor qilindi" in t and "xato urildi" in t for t in texts()), 25))

        print("— Kirim, chiqim, ko'chirish, narx, xarajat — jurnalda")
        pc("/api/stock/in", {"product_id": beef["id"], "qty": 10, "cost_price": 98000, "location": "sklad", "supplier": "Fermer"})
        pc("/api/stock/writeoff", {"product_id": beef["id"], "qty": 0.5, "location": "shop", "note": "buzildi"})
        pc("/api/stock/transfer", {"product_id": beef["id"], "qty": 4, "from_loc": "sklad", "to_loc": "shop"})
        pc(f"/api/products/{beef['id']}/price", {"price": 135000}, "PUT")
        pc("/api/expenses", {"kind": "advance", "worker": "Jasur", "amount": 200000})
        kinds = {e["kind"] for e in pc("/api/events")["items"]}
        check("hamma turdagi operatsiya jurnalda", {"stock.in", "stock.out", "stock.transfer", "product.price_changed", "expense.created",
                                                    "sale.returned", "debt.paid", "sale.voided"} <= kinds, kinds)
        check("Telegram: kirim va narx xabarlari", wait(lambda: any("Kirim: Mol go'shti +10 kg" in t for t in texts())
                                                       and any("130 000 → <b>135 000" in t for t in texts()), 25))

        print("— Telegram ishlamasa: event navbatda, xato yoziladi, keyin qayta yuboriladi")
        fake["down"] = True
        n = len(got)
        sel("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_card": 135000})
        check("xato eventda yozildi", wait(lambda: any(e["tg"] == "error" for e in pc("/api/events?status=tg_error")["items"]), 20))
        check("Telegram'ga hech narsa ketmadi", len(got) == n)
        fake["down"] = False
        pc("/api/expenses", {"kind": "other", "category": "Svet", "amount": 50000})   # yangi amal — darhol urinish
        check("Telegram tiklandi — navbatdagilar ketdi", wait(lambda: any("Jami: 135 000" in t for t in texts()) and any("Svet" in t for t in texts()), 30))
        check("navbat bo'sh", wait(lambda: pc("/api/events")["queue"]["tg_pending"] == 0, 10))

        print("— Solishtirish (reconciliation): serverda yo'qolgan yozuv qayta yuboriladi")
        pc("/api/sync/now", {})
        sc = sqlite3.connect(srv_dir / "meat.db")
        lost_uid = sc.execute("SELECT uid FROM sales ORDER BY id LIMIT 1").fetchone()[0]
        sc.execute("DELETE FROM return_items WHERE return_id IN (SELECT r.id FROM sale_returns r JOIN sales s ON s.id = r.sale_id WHERE s.uid = ?)", (lost_uid,))
        sc.execute("DELETE FROM sale_returns WHERE sale_id = (SELECT id FROM sales WHERE uid = ?)", (lost_uid,))
        sc.execute("DELETE FROM sale_items WHERE sale_id = (SELECT id FROM sales WHERE uid = ?)", (lost_uid,))
        sc.execute("DELETE FROM sales WHERE uid = ?", (lost_uid,)); sc.commit(); sc.close()
        check("serverda sotuv yo'qoldi (sinov)", all(x["uid"] != lost_uid for x in srv("/api/sales")["items"]))
        conf = json.loads((pc_dir / "sync.json").read_text())
        conf.pop("reconciled_at", None)
        (pc_dir / "sync.json").write_text(json.dumps(conf))
        pc("/api/sync/now", {})          # solishtiradi va qayta yuborishga qo'yadi
        pc("/api/sync/now", {})          # qayta yuboradi
        conf = json.loads((pc_dir / "sync.json").read_text())
        check("solishtirish yo'qolganini topdi (sotuv + qaytarish)", conf.get("reconcile", {}).get("resent", 0) >= 4, conf.get("reconcile"))
        check("yo'qolgan sotuv serverga qaytdi", any(x["uid"] == lost_uid for x in srv("/api/sales")["items"]))

        print("— Server statistikasi kompyuter bilan bir xil")
        a, b = pc("/api/reports/dashboard")["today"], srv("/api/reports/dashboard")["today"]
        keys = ("count", "gross", "returns", "revenue", "cash", "card", "debt", "debt_paid", "cash_in", "profit")
        check("bugungi ko'rsatkichlar mos", {k: a[k] for k in keys} == {k: b[k] for k in keys}, ({k: a[k] for k in keys}, {k: b[k] for k in keys}))
        check("umumiy qarzdorlik mos", pc("/api/reports/dashboard")["total_debt"] == srv("/api/reports/dashboard")["total_debt"] == 0)
        print("OK: integratsiya — jurnal, qaytarish, qarz, offline, takror, solishtirish, Telegram")
    finally:
        sp.terminate(); pp.terminate(); tg.shutdown()


if __name__ == "__main__":
    main()
