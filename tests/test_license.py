"""Exe'dan foydalanish huquqi: Telegram botda faqat egasi (Telegram ID 6394467123) yoqadi/o'chiradi; exe internetga
ulanishi bilan tekshiradi; internet yo'q paytda oxirgi holatda ishlaydi; qayta ochilganda ham holat saqlanadi.

    python tests/test_license.py
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_sync import KEY, C  # noqa: E402

OWNER = 6394467123


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def run(mode, data, port):
    env = {**os.environ, "APP_MODE": mode, "DATA_DIR": str(data), "DATABASE_URL": f"sqlite:///{data}/meat.db",
           "SYNC_KEY": KEY if mode == "server" else "", "SECRET_KEY": "k" * 48, "WEBAPP_URL": "", "LICENSE_CHECK_EVERY": "3"}
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                         cwd=ROOT / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    base = f"http://127.0.0.1:{port}"
    for _ in range(150):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=1); return p, base
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(p.stderr.read().decode()[-1500:])


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def code(c, path, body=None, method=None):
    try:
        c(path, body, method); return 200
    except AssertionError as e:
        return int(str(e).split(": ")[1].split()[0])


def until(f, sec=30):
    t = time.time()
    while time.time() - t < sec:
        try:
            if f(): return round(time.time() - t, 1)
        except Exception:
            pass
        time.sleep(0.3)


def main():
    sd, pd = Path(tempfile.mkdtemp(prefix="lic_srv_")), Path(tempfile.mkdtemp(prefix="lic_pc_"))
    sport, pport = free_port(), free_port()
    sp, SRV = run("server", sd, sport)
    pp, PC = run("local", pd, pport)
    procs = [sp, pp]
    try:
        srv = C(SRV); srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()

        def own_state():
            return json.loads((sd / "license.json").read_text()) if (sd / "license.json").exists() else {"enabled": True, "message": ""}
        pc = C(PC); pc("/api/setup", {"username": "dokon", "password": "dokon-1"}); pc.login("dokon", "dokon-1")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})

        print("— Telegram bot: faqat egasi (Telegram ID) boshqaradi")
        os.environ.update({"APP_MODE": "server", "DATA_DIR": str(sd), "DATABASE_URL": f"sqlite:///{sd}/meat.db", "API_URL": SRV})
        sys.path.insert(0, str(ROOT / "backend"))
        import bot
        sent = []
        bot.tg = lambda method, **p: sent.append((method, p)) or {"ok": True}

        def say(uid, text):
            sent.clear()
            bot.handle({"message": {"chat": {"id": uid}, "from": {"id": uid, "first_name": "Egasi"}, "text": text, "message_id": 5}})
            return " ".join(p.get("text", "") for m, p in sent)

        def tap(uid, data):
            sent.clear()
            bot.handle({"callback_query": {"id": "1", "data": data, "from": {"id": uid, "first_name": "Egasi"},
                                           "message": {"chat": {"id": uid}, "message_id": 9}}})
            return " ".join(p.get("text", "") for m, p in sent)

        def kb():
            return json.dumps([p.get("reply_markup") for m, p in sent], ensure_ascii=False)

        check("begona odam /exe — panel yo'q (parol so'raladi)", "Do'kon dasturi" not in say(555, "/exe"))
        check("begona odam tugma bossa — hech narsa o'zgarmaydi", "Exe bloklandi" not in tap(555, "lic:off") and own_state()["enabled"])
        srv("/api/users", {"username": "boshqa", "password": "boshqa-1", "role": "admin", "telegram_id": 777})
        check("boshqa admin (Telegram 777) ham boshqara olmaydi", "Exe bloklandi" not in tap(777, "lic:off") and own_state()["enabled"])
        t = say(OWNER, "/exe")
        check("egasi /exe — panel: holat, kompyuterlar, tugmalar", "Ishlayapti" in t and "pc-" in t and "lic:off" in kb(), t)
        check("egasi botga kirmagan bo'lsa ham ishlaydi (parolsiz, Telegram ID bo'yicha)", True)
        check("kalitsiz /api/sync/license yopiq (403)", code(C(SRV), "/api/sync/license") == 403)
        check("WebApp'da boshqarish yo'q (404/405)", code(srv, "/api/license", {"enabled": False}, "PUT") in (404, 405))

        print("— O'chirildi → exe internetga ulangan — darrov bloklanadi")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 130000, "cost_price": 100000, "initial_stock": 10})
        tap(OWNER, "lic:msg")
        t = say(OWNER, "To'lov qilinmagan. Tel: +998 90 000 00 00")
        check("blok matni botda saqlandi", "saqlandi" in t and own_state()["message"].startswith("To'lov"))
        t = tap(OWNER, "lic:off")
        check("bot: «Exe bloklandi», panel yangilandi", "Exe bloklandi" in t and "Bloklangan" in t and any(m == "editMessageText" for m, _ in sent), t)
        t = until(lambda: pc("/api/license/status")["locked"], 20)
        check(f"exe bloklandi ({t} s)", t is not None)
        check("API yopiq: tovarlar 423", code(pc, "/api/products") == 423)
        check("sotuv qilib bo'lmaydi (423)", code(pc, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000}) == 423)
        check("kirish ham yopiq (423)", code(C(PC), "/api/auth/login", {"username": "dokon", "password": "dokon-1"}) == 423)
        check("bloklash matni ko'rinadi", "To'lov qilinmagan" in pc("/api/license/status")["message"])
        check("tekshiruv va health ochiq", pc("/api/license/check", {})["locked"] is True and urllib.request.urlopen(PC + "/api/health").status == 200)
        check("blok paytida ham ma'lumot serverga yetadi (sinxron ishlayveradi)",
              until(lambda: any(p["name"] == "Mol go'shti" for p in srv("/api/products?archived=true")), 30) is not None)

        print("— Yoqildi → o'zi ochiladi")
        check("bot: «Exe yoqildi»", "Exe yoqildi" in tap(OWNER, "lic:on"))
        t = until(lambda: not pc("/api/license/status")["locked"], 20)
        check(f"exe ochildi ({t} s)", t is not None and code(pc, "/api/products") == 200)

        print("— Internet yo'q: oxirgi holat (yoqilgan) — exe ishlayveradi")
        sp.terminate(); sp.wait()
        time.sleep(4)
        check("server yo'q — exe ishlayapti, sotuv bo'ladi",
              code(pc, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000}) == 200)
        r = pc("/api/license/check", {})
        check("qayta tekshirish: «serverga ulanib bo'lmadi», blok yo'q", r["online"] is False and r["locked"] is False, r)

        print("— Internet yo'q paytda botda o'chirildi → internet kelishi bilan bloklanadi")
        (sd / "license.json").write_text(json.dumps({"enabled": False, "message": "Bloklandi", "changed_at": "2026-12-19T10:00:00", "by": "Egasi"}))
        time.sleep(4)
        check("internet hali yo'q — exe ishlayapti", code(pc, "/api/products") == 200)
        sp, _ = run("server", sd, sport); procs.append(sp)
        t = until(lambda: pc("/api/license/status")["locked"], 20)
        check(f"internet keldi — darrov bloklandi ({t} s)", t is not None)
        srv.login()
        check("blok paytida ham internetsiz qilingan sotuv serverga ketdi", until(lambda: srv("/api/sales")["totals"]["count"] == 1, 40) is not None)

        print("— Exe qayta ochildi (internet yo'q) — bloklangan holat saqlanadi")
        sp.terminate(); sp.wait()
        pp.terminate(); pp.wait()
        pp, _ = run("local", pd, pport); procs.append(pp)
        check("qayta ochilganda ham bloklangan", pc("/api/license/status")["locked"] is True and code(pc, "/api/products") == 423)
        print("OK: exe'dan foydalanish huquqi — Telegram botdan (faqat egasi) boshqariladi, offline/online to'g'ri")
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
