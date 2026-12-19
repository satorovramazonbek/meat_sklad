"""CEO'ni xabar oluvchiga qo'shishning ikki yo'li — do'kon exe'si yuboradigan xabarlar yangi odamga ham boradimi:
  1) CEO botga /start → egasi paroli;  2) WebApp: Sozlamalar → Telegram bot → qo'shimcha Telegram ID.

    python tests/test_recipients.py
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
os.environ["TELEGRAM_BOT_TOKEN"] = "777:rcpt"
from test_sync import KEY, C, start  # noqa: E402

DEV, CEO1, CEO2 = 6394467123, 5000001, 5000002


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def until(f, sec=60):
    t = time.time()
    while time.time() - t < sec:
        try:
            if f(): return round(time.time() - t, 1)
        except Exception:
            pass
        time.sleep(0.3)


def to(chat, needle):
    return lambda: any(b["chat_id"] == chat and needle in b["text"] for b in got)


def main():
    sd, pd = Path(tempfile.mkdtemp(prefix="rc_srv_")), Path(tempfile.mkdtemp(prefix="rc_pc_"))
    sp, SRV = start("server", sd)
    pp, PC = start("local", pd)
    try:
        srv = C(SRV); srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        srv("/api/users", {"username": "tg6394467123", "password": "x-dev-1", "role": "admin", "telegram_id": DEV})
        srv("/api/settings", {"bot_pw_admin": "egasi-pw-1"}, "PUT")
        pc = C(PC); pc("/api/setup", {"username": "dokon", "password": "dokon-1"}); pc.login("dokon", "dokon-1")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})

        print("— Hozirgi holat: xabar faqat 6394467123 ga")
        pc("/api/products", {"name": "Sinov-0", "unit": "kg", "price": 1000, "cost_price": 800, "initial_stock": 5, "location": "shop"})
        check("6394467123 ga keldi", until(to(DEV, "Sinov-0"), 30) is not None)

        print("— 1-yo'l: CEO botga /start → egasi paroli")
        os.environ.update({"APP_MODE": "server", "DATA_DIR": str(sd), "DATABASE_URL": f"sqlite:///{sd}/meat.db", "API_URL": SRV})
        sys.path.insert(0, str(ROOT / "backend"))
        import bot
        bot.tg = lambda method, **p: {"ok": True}
        for text in ("/start", "egasi-pw-1"):
            bot.handle({"message": {"chat": {"id": CEO1}, "from": {"id": CEO1, "first_name": "CEO"}, "text": text, "message_id": 3}})
        check("serverda CEO foydalanuvchisi (egasi, Telegram ID bilan)",
              any(u["telegram_id"] == CEO1 and u["role"] == "admin" for u in srv("/api/users")))
        t = until(lambda: CEO1 in json.loads((pd / "sync.json").read_text()).get("tg_chats", []), 40)
        check(f"exe yangi qabul qiluvchini serverdan oldi ({t} s, sinxronni kutmasdan)", t is not None)
        t0 = time.time()
        p1 = pc("/api/products", {"name": "Sinov-1", "unit": "kg", "price": 1000, "cost_price": 800, "initial_stock": 5, "location": "shop"})
        t = until(to(CEO1, "Sinov-1"), 90)
        check(f"exe'dan CEO'ga xabar keldi (~{round(time.time() - t0)} s)", t is not None,
              [(b['chat_id'], b['text'][:30]) for b in got[-4:]])
        s = pc("/api/sales", {"items": [{"product_id": p1["id"], "qty": 1}], "paid_cash": 1000})
        check("sotuv xabari CEO'ga ham, 6394467123 ga ham", until(to(CEO1, f"Sotuv № {s['no']}"), 30) is not None
              and until(to(DEV, f"Sotuv № {s['no']}"), 10) is not None)

        print("— 2-yo'l: WebApp → Sozlamalar → Telegram bot → qo'shimcha ID")
        srv("/api/settings", {"bot_notify_sales": True, "bot_notify_extra": str(CEO2)}, "PUT")
        t = until(lambda: CEO2 in json.loads((pd / "sync.json").read_text()).get("tg_chats", []), 40)
        check(f"exe qo'shimcha ID'ni serverdan oldi ({t} s)", t is not None)
        t0 = time.time()
        p2 = pc("/api/products", {"name": "Sinov-2", "unit": "kg", "price": 1000, "cost_price": 800, "initial_stock": 5, "location": "shop"})
        t = until(to(CEO2, "Sinov-2"), 90)
        check(f"exe'dan qo'shimcha ID'ga xabar keldi (~{round(time.time() - t0)} s)", t is not None,
              [(b['chat_id'], b['text'][:30]) for b in got[-4:]])
        s = pc("/api/sales", {"items": [{"product_id": p2["id"], "qty": 1}], "paid_cash": 1000})
        check("sotuv xabari uchala odamga", all(until(to(c, f"Sotuv № {s['no']}"), 30) is not None for c in (DEV, CEO1, CEO2)))
        print("— Xabarlar o'chirilsa (WebApp belgisi olib tashlansa) — exe ham yubormaydi")
        srv("/api/settings", {"bot_notify_sales": False}, "PUT")
        t = until(lambda: json.loads((pd / "sync.json").read_text()).get("tg_chats") == [], 40)
        check(f"exe ro'yxati bo'shadi ({t} s)", t is not None)
        n = len(got)
        pc("/api/products", {"name": "Sinov-3", "unit": "kg", "price": 1000, "cost_price": 800, "initial_stock": 1, "location": "shop"})
        time.sleep(8)
        check("hech kimga xabar ketmadi", len(got) == n)
        print("OK: ikkala yo'l ham ishlaydi — exe xabarlari yangi qabul qiluvchiga boradi")
    finally:
        sp.terminate(); pp.terminate(); tg.shutdown()


if __name__ == "__main__":
    main()
