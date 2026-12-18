"""Do'kon kompyuteri (exe) Telegramga xabarni O'ZI yuboradi: tokenni serverdan sinxron bilan oladi,
internet yo'q bo'lsa navbatda saqlaydi va keyin yuboradi, takrorlamaydi; server boti esa exe ishlarini takrorlamaydi.

    python tests/test_notify.py
"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))

TOKEN = "123:test-token"
got, fake = [], {"down": False}


class TG(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if fake["down"]:
            self.send_response(502); self.end_headers(); return
        got.append((self.path, body))
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *a):
        pass


tg = ThreadingHTTPServer(("127.0.0.1", 0), TG)
threading.Thread(target=tg.serve_forever, daemon=True).start()
os.environ["TELEGRAM_API"] = f"http://127.0.0.1:{tg.server_port}"
os.environ["TELEGRAM_BOT_TOKEN"] = TOKEN    # faqat serverda ishlatiladi
from test_sync import KEY, C, start  # noqa: E402


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def wait(cond, sec=30):
    t = time.time()
    while time.time() - t < sec:
        if cond():
            return True
        time.sleep(0.3)
    return False


def texts():
    return [b["text"] for _, b in got]


def main():
    srv_dir, pc_dir = Path(tempfile.mkdtemp(prefix="gs_nt_srv_")), Path(tempfile.mkdtemp(prefix="gs_nt_pc_"))
    sp, SRV = start("server", srv_dir)
    pp, PC = start("local", pc_dir)
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        admin = next(u for u in srv("/api/users") if u["username"] == "admin")
        srv(f"/api/users/{admin['id']}", {**admin, "telegram_id": 777001, "password": ""}, "PUT")   # egasi botga kirgan
        pc("/api/setup", {"username": "egasi", "password": "egasi-1"}); pc.login("egasi", "egasi-1")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        r = pc("/api/sync/now", {})
        check("sinxron xatosiz", not r["last_error"], r["last_error"])
        check("kompyuter bot tokenini serverdan oldi", json.loads((pc_dir / "sync.json").read_text())["tg_token"] == TOKEN)
        check("token sahifaga/API'ga chiqmaydi", TOKEN not in json.dumps(pc("/api/sync/config")) and pc("/api/sync/config").get("locked"))
        time.sleep(6)
        check("serverdan kelgan yozuvlar haqida kompyuter yozmaydi", not got, texts())

        print("— Sotuv: kompyuter Telegramga o'zi yuboradi")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 140000, "cost_price": 120000,
                                    "initial_stock": 30, "location": "shop"})
        s1 = pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1.5}], "paid_cash": 100000, "paid_card": 110000})
        check("sotuv xabari keldi", wait(lambda: any("Sotuv №" in t for t in texts()), 25), texts())
        path, body = next((p, b) for p, b in got if "Sotuv №" in b["text"])
        check("to'g'ridan-to'g'ri Telegram API'ga, egasining chatiga", path == f"/bot{TOKEN}/sendMessage" and body["chat_id"] == 777001)
        t = body["text"]
        check("xabarda tovar, miqdor, jami, to'lov, qoldiq", all(x in t for x in ("Mol go'shti", "1,5 kg", "Jami: 210 000",
                                                                                 "naqd 100 000", "karta 110 000", "qoldi 28,5 kg")), t)
        check("yangi tovar xabari ham", any("Yangi tovar qo'shildi: Mol go'shti" in x for x in texts()))

        print("— Internet yo'q: xabar yo'qolmaydi, keyin yuboriladi")
        fake["down"] = True
        n = len(got)
        s2 = pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 2}], "paid_cash": 280000})
        pc("/api/expenses", {"kind": "advance", "worker": "Jasur", "amount": 300000})
        time.sleep(6)
        check("internet yo'q — hech narsa ketmadi", len(got) == n)
        ev = pc("/api/events?status=queued")
        check("navbatda kutmoqda (jurnalda: Telegram — navbatda, xato yozilgan)",
              ev["queue"]["tg_pending"] >= 2 and any(e["kind"] == "sale.created" and e["tg"] in ("queued", "error") for e in ev["items"]), ev["queue"])
        fake["down"] = False
        pc("/api/expenses", {"kind": "other", "category": "Svet", "amount": 50000})   # yangi amal — darhol urinadi
        check("internet qaytdi — navbatdagilar yuborildi", wait(lambda: sum("Jami: 280 000" in x for x in texts()) == 1
                                                                       and any("Jasur" in x for x in texts()) and any("Svet" in x for x in texts()), 30), texts()[n:])
        time.sleep(4)
        check("takrorlanmadi", sum("Jami: 210 000" in x for x in texts()) == 1 and sum("Jami: 280 000" in x for x in texts()) == 1)

        print("— Bekor qilish")
        pc(f"/api/sales/{s2['id']}/void", {"reason": "xato"})
        check("bekor qilish xabari", wait(lambda: any(f"Chek № {s2['no']} bekor qilindi" in x for x in texts()), 25))

        print("— Server boti kompyuter ishlarini takrorlamaydi")
        pc("/api/sync/now", {})
        os.environ.update({"APP_MODE": "server", "DATA_DIR": str(srv_dir), "DATABASE_URL": f"sqlite:///{srv_dir}/meat.db", "SECRET_KEY": "x"})
        sys.path.insert(0, str(ROOT / "backend"))
        import bot
        sent = []
        bot.send = lambda chat, text, kb=None, inline=None: sent.append(text)
        bot.feed_once()                    # birinchi ishga tushish
        check("serverga kompyuter sotuvlari keldi", len(srv("/api/sales?date_from=2000-01-01")["items"]) == 2)
        pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 140000})
        pc("/api/sync/now", {})
        check("kompyuter sotuvi haqida server boti yozmadi", bot.feed_once() == 0 and not sent)
        sbeef = next(p for p in srv("/api/products") if p["name"] == "Mol go'shti")
        srv("/api/sales", {"items": [{"product_id": sbeef["id"], "qty": 1}], "paid_card": 140000})
        bot.feed_once()
        check("serverdagi (WebApp) sotuv haqida server boti yozdi", len(sent) == 1 and "Sotuv № T" in sent[0], sent)
        pc("/api/sync/now", {})
        time.sleep(18)
        check("serverdagi sotuvni kompyuter takrorlamadi", not any("Sotuv № T" in x for x in texts()))
        print("OK: exe Telegramga o'zi yuboradi, internetsiz navbat, takror yo'q")
    finally:
        sp.terminate(); pp.terminate(); tg.shutdown()


if __name__ == "__main__":
    main()
