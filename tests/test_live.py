"""Jonli rejim: exe'da bo'lgan har bir amal «Hozir yuborish» bosilmasa ham bir necha soniyada serverga yetadi
(serverdagi qoldiq ham o'zgaradi) va CEO'ga Telegram xabari boradi.

    python tests/test_live.py          # -v — xabarlar matnini ham chiqaradi
"""
import json
import os
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
got = []


class TG(BaseHTTPRequestHandler):
    def do_POST(self):
        got.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *a):
        pass


tg = ThreadingHTTPServer(("127.0.0.1", 0), TG)
threading.Thread(target=tg.serve_forever, daemon=True).start()
os.environ["TELEGRAM_API"] = f"http://127.0.0.1:{tg.server_port}"
os.environ["TELEGRAM_BOT_TOKEN"] = "777:live"
from test_sync import KEY, C, start  # noqa: E402

VERBOSE = "-v" in sys.argv


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def until(cond, sec=60):
    t = time.time()
    while time.time() - t < sec:
        try:
            if cond():
                return round(time.time() - t, 1)
        except Exception:
            pass
        time.sleep(0.25)
    return None


def main():
    sp, SRV = start("server", Path(tempfile.mkdtemp(prefix="gs_live_srv_")))
    pp, PC = start("local", Path(tempfile.mkdtemp(prefix="gs_live_pc_")))
    try:
        srv, pc = C(SRV), C(PC)
        srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        admin = next(u for u in srv("/api/users") if u["username"] == "admin")
        srv(f"/api/users/{admin['id']}", {**admin, "telegram_id": 555001, "password": ""}, "PUT")
        pc("/api/setup", {"username": "egasi", "password": "egasi-1", "shop_name": "Markaz do'koni"}); pc.login("egasi", "egasi-1")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})                     # ulanish (bot tokeni va CEO chat ID keladi)

        def sprod(name):
            return next((p for p in srv("/api/products?archived=true") if p["name"] == name), None)

        def msg(pattern):
            return lambda: any(re.search(pattern, b["text"]) for b in got)

        def step(title, server_cond, tg_pattern):
            n = len(got)
            t_srv, t_tg = until(server_cond), until(msg(tg_pattern))
            check(f"{title}: serverda {t_srv} s, Telegram {t_tg} s", t_srv is not None and t_tg is not None)
            if VERBOSE:
                for b in got[n:]:
                    print("      ┌" + "\n      │".join(re.sub(r"</?[bi]>", "", b["text"]).split("\n")))

        print("— «Hozir yuborish» bosilmaydi; sinxron oralig'i 20 daqiqa — baribir soniyalarda yetishi kerak")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 130000, "cost_price": 100000,
                                    "initial_stock": 50, "location": "shop"})
        step("Yangi tovar (50 kg, 130 000)", lambda: sprod("Mol go'shti")["stock"] == 50,
             r"Yangi tovar qo'shildi: Mol go'shti.*\n.*130 000.*\n.*50 kg")
        pc("/api/stock/in", {"product_id": beef["id"], "qty": 20, "cost_price": 98000, "location": "shop", "supplier": "Fermer"})
        step("Kirim (+20 kg, 98 000)", lambda: sprod("Mol go'shti")["stock"] == 70, r"Kirim: Mol go'shti \+20 kg.*\n.*98 000.*1 960 000")
        s = pc("/api/sales", {"items": [{"product_id": beef["id"], "qty": 2.5}], "paid_cash": 325000})
        step("Sotuv (2,5 kg)", lambda: sprod("Mol go'shti")["stock"] == 67.5, rf"Sotuv № {s['no']}")
        kat = pc("/api/products", {"name": "Kotlet", "unit": "dona", "price": 15000, "semi": True})
        pc("/api/productions", {"output_id": kat["id"], "output_qty": 20, "location": "shop",
                                "inputs": [{"product_id": beef["id"], "qty": 2}]})
        step("Yarim tayyorga berildi (2 kg → 20 dona kotlet)",
             lambda: sprod("Mol go'shti")["stock"] == 65.5 and sprod("Kotlet")["stock"] == 20, r"Tayyorlandi № .*Kotlet \+20 dona")
        pc("/api/expenses", {"kind": "other", "category": "Svet", "amount": 150000})
        step("Xarajat (svet 150 000)", lambda: any(e["category"] == "Svet" for e in srv("/api/expenses")["items"]), r"Svet: (<b>)?150 000")
        pc("/api/stock/writeoff", {"product_id": beef["id"], "qty": 0.5, "location": "shop", "note": "buzildi"})
        step("Hisobdan chiqarish (0,5 kg)", lambda: sprod("Mol go'shti")["stock"] == 65, r"Hisobdan chiqarildi: Mol go'shti")
        check("server qoldig'i exe bilan bir xil", sprod("Mol go'shti")["stock"] == next(p for p in pc("/api/products") if p["id"] == beef["id"])["stock"] == 65)
        check("hamma xabar CEO'ga (555001)", got and all(b["chat_id"] == 555001 for b in got))
        print("OK: jonli rejim — har amal soniyalarda serverda va CEO Telegramida")
    finally:
        sp.terminate(); pp.terminate(); tg.shutdown()


if __name__ == "__main__":
    main()
