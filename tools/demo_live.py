"""Mac/Linux'da exe'ni o'rnatmasdan sinash: «do'kon kompyuteri» (exe), «server» (CEO WebApp) va
«CEO Telegrami» (xabarlar shu sahifada ko'rinadi) — hammasi shu kompyuterda, haqiqiy serverga TEGMAYDI.

    python tools/demo_live.py              # ma'lumotlar .demo/ papkada saqlanadi (qayta ishga tushirsa — davom etadi)
    python tools/demo_live.py --yangi      # .demo/ ni tozalab, boshidan

Ochiladi:
    http://127.0.0.1:8800  — do'kon kompyuteri (exe bilan bir xil dastur)     parollar: egasi123 / kirim123 / sotuvchi123
    http://127.0.0.1:8900  — server, CEO WebApp                                parol: ceo12345
    http://127.0.0.1:8950  — CEO Telegrami (bot yuboradigan xabarlar)
To'xtatish: Ctrl+C
"""
import html
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / ".demo"
PC_PORT, SRV_PORT, TG_PORT = 8800, 8900, 8950
CEO_CHAT = 1000001
msgs: list[dict] = []


# ---------------- «Telegram» ----------------
def _fmt(text: str) -> str:
    t = html.escape(text)
    for tag in ("b", "i"):
        t = t.replace(f"&lt;{tag}&gt;", f"<{tag}>").replace(f"&lt;/{tag}&gt;", f"</{tag}>")
    return t.replace("\n", "<br>")


class TG(BaseHTTPRequestHandler):
    def do_POST(self):   # https://api.telegram.org/bot<token>/sendMessage o'rnida
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if body.get("text"):
            msgs.append({"at": datetime.now().strftime("%H:%M:%S"), "chat": body.get("chat_id"), "text": body["text"]})
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(b'{"ok":true,"result":{}}')

    def do_GET(self):
        items = "".join(f'<div class="m"><div class="t">{_fmt(m["text"])}</div><div class="at">{m["at"]}</div></div>'
                        for m in reversed(msgs)) or '<div class="e">Hali xabar yo\'q. Do\'kon dasturida biror amal qiling.</div>'
        page = f"""<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="2"><title>CEO Telegrami ({len(msgs)})</title>
<style>body{{font:15px/1.45 -apple-system,system-ui,sans-serif;background:#8fb3cf;margin:0}}
h1{{font-size:16px;margin:0;padding:12px 16px;background:#517da2;color:#fff;position:sticky;top:0}}
.w{{max-width:560px;margin:0 auto;padding:12px}}.m{{background:#fff;border-radius:12px;padding:8px 12px;margin:8px 0;box-shadow:0 1px 1px #0002}}
.at{{text-align:right;color:#8a9;font-size:12px}}.e{{color:#fff;text-align:center;margin-top:40px}}</style>
<h1>🤖 Bot → CEO &nbsp;·&nbsp; {len(msgs)} ta xabar (yangisi tepada, sahifa o'zi yangilanadi)</h1><div class="w">{items}</div>"""
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write(page.encode())

    def log_message(self, *a):
        pass


# ---------------- yordamchilar ----------------
def call(base, path, body=None, tok=None, method=None):
    r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                               method=method or ("POST" if body is not None else "GET"), headers={"Content-Type": "application/json"})
    if tok:
        r.add_header("Authorization", "Bearer " + tok)
    with urllib.request.urlopen(r, timeout=30) as x:
        return json.loads(x.read() or b"null")


def run(mode, port, data, extra):
    data.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "APP_MODE": mode, "DATA_DIR": str(data), "DATABASE_URL": f"sqlite:///{data}/meat.db", **extra}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port),
                          "--log-level", "warning"], cwd=ROOT / "backend", env=env)
    for _ in range(150):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1)
            return p
        except Exception:
            time.sleep(0.2)
    p.terminate()
    raise SystemExit(f"{mode} ishga tushmadi (port {port} band emasmi?)")


def main():
    if "--yangi" in sys.argv and DEMO.exists():
        shutil.rmtree(DEMO)
    DEMO.mkdir(exist_ok=True)
    cfg_p = DEMO / "demo.json"
    cfg = json.loads(cfg_p.read_text()) if cfg_p.exists() else {"key": secrets.token_urlsafe(24), "secret": secrets.token_hex(24)}
    cfg_p.write_text(json.dumps(cfg))

    tg = ThreadingHTTPServer(("127.0.0.1", TG_PORT), TG)
    threading.Thread(target=tg.serve_forever, daemon=True).start()
    common = {"TELEGRAM_API": f"http://127.0.0.1:{TG_PORT}", "SECRET_KEY": cfg["secret"]}
    srv = run("server", SRV_PORT, DEMO / "server", {**common, "SYNC_KEY": cfg["key"], "TELEGRAM_BOT_TOKEN": "demo:token",
                                                    "WEBAPP_URL": f"http://127.0.0.1:{SRV_PORT}"})
    pc = run("local", PC_PORT, DEMO / "dokon", {**common, "SYNC_KEY": ""})
    # server botining yuboruvchi qismi (WebApp'da qilingan ishlar haqida) — haqiqiy Telegram o'rniga shu sahifaga
    bot_env = {**os.environ, **common, "APP_MODE": "server", "DATA_DIR": str(DEMO / "server"),
               "DATABASE_URL": f"sqlite:///{DEMO / 'server'}/meat.db", "TELEGRAM_BOT_TOKEN": "demo:token"}
    feeder = subprocess.Popen([sys.executable, "-c", "import time, bot\nwhile True:\n    bot.feed_once(); time.sleep(5)"],
                              cwd=ROOT / "backend", env=bot_env, stdout=subprocess.DEVNULL)
    S, P = f"http://127.0.0.1:{SRV_PORT}", f"http://127.0.0.1:{PC_PORT}"
    try:
        try:   # birinchi marta: server egasi (CEO) va do'kon kompyuteri
            call(S, "/api/setup", {"username": "ceo", "full_name": "CEO", "password": "ceo12345", "setup_key": cfg["key"],
                                   "shop_name": "Test do'kon"})
            st = call(S, "/api/auth/login", {"username": "ceo", "password": "ceo12345"})["token"]
            me = next(u for u in call(S, "/api/users", tok=st) if u["username"] == "ceo")
            call(S, f"/api/users/{me['id']}", {**me, "telegram_id": CEO_CHAT, "password": ""}, st, "PUT")
            call(P, "/api/setup", {"username": "egasi", "password": "egasi123", "shop_name": "Test do'kon"})
            pt = call(P, "/api/auth/login", {"username": "egasi", "password": "egasi123"})["token"]
            call(P, "/api/users", {"username": "kirim", "full_name": "Omborchi", "password": "kirim123", "role": "keeper"}, pt)
            call(P, "/api/users", {"username": "sotuvchi", "full_name": "Sotuvchi", "password": "sotuvchi123", "role": "seller",
                                   "location": "shop"}, pt)
            call(P, "/api/sync/config", {"url": S, "key": cfg["key"], "interval_minutes": 20}, pt, "PUT")
            call(P, "/api/sync/now", {}, pt)
        except urllib.error.HTTPError as e:
            if e.code != 400:     # 400 — allaqachon sozlangan (qayta ishga tushirildi)
                raise
        print(__doc__.split("Ochiladi:")[1].split("To'xtatish")[0])
        print("Tayyor. To'xtatish: Ctrl+C")
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in (pc, srv, feeder):
            p.terminate()
        tg.shutdown()


if __name__ == "__main__":
    main()
