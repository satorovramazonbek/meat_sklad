"""Exe'dan foydalanish huquqi: WebApp'da faqat egasi (Telegram ID 6394467123) yoqadi/o'chiradi; exe internetga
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
        srv("/api/users", {"username": "egasi", "full_name": "Egasi", "password": "egasi-77", "role": "admin", "telegram_id": OWNER})
        own = C(SRV); own.login("egasi", "egasi-77")
        pc = C(PC); pc("/api/setup", {"username": "dokon", "password": "dokon-1"}); pc.login("dokon", "dokon-1")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})

        print("— WebApp: faqat egasi (Telegram ID) ko'radi va boshqaradi")
        check("oddiy admin ko'rmaydi (404)", code(srv, "/api/license") == 404 and code(srv, "/api/license", {"enabled": False}, "PUT") == 404)
        check("oddiy admin: license_owner = false", srv("/api/auth/me")["license_owner"] is False)
        check("egasi: license_owner = true", own("/api/auth/me")["license_owner"] is True)
        L = own("/api/license")
        check("boshlang'ich holat: yoqilgan, exe ro'yxatda", L["enabled"] and any(d["device_id"].startswith("pc-") for d in L["devices"]), L)
        check("exe'da: kirishsiz ham /api/sync/license yopiq (kalitsiz 403)", code(C(SRV), "/api/sync/license") == 403)

        print("— O'chirildi → exe internetga ulangan — darrov bloklanadi")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 130000, "cost_price": 100000, "initial_stock": 10})
        own("/api/license", {"enabled": False, "message": "To'lov qilinmagan. Tel: +998 90 000 00 00"}, "PUT")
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
        own("/api/license", {"enabled": True, "message": ""}, "PUT")
        t = until(lambda: not pc("/api/license/status")["locked"], 20)
        check(f"exe ochildi ({t} s)", t is not None and code(pc, "/api/products") == 200)

        print("— Internet yo'q: oxirgi holat (yoqilgan) — exe ishlayveradi")
        sp.terminate(); sp.wait()
        time.sleep(4)
        check("server yo'q — exe ishlayapti, sotuv bo'ladi",
              code(pc, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000}) == 200)
        r = pc("/api/license/check", {})
        check("qayta tekshirish: «serverga ulanib bo'lmadi», blok yo'q", r["online"] is False and r["locked"] is False, r)

        print("— Internet yo'q paytda WebApp'da o'chirildi → internet kelishi bilan bloklanadi")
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
        print("OK: exe'dan foydalanish huquqi — WebApp'dan boshqariladi, offline/online to'g'ri")
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
