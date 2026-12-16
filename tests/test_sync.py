"""Ikki tomonlama sinxron: kompyuter (local) <-> server (Telegram tomoni).

    .venv/bin/python tests/test_sync.py

Ikkita alohida server jarayoni ishga tushiriladi, ikkalasida bir vaqtda ish qilinadi,
sinxrondan keyin ma'lumotlar har ikki tomonda aynan bir xil bo'lishi tekshiriladi.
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
PY = sys.executable
KEY = "test-sync-key-" + os.urandom(6).hex()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start(mode, data_dir):
    port = free_port()
    env = {**os.environ, "APP_MODE": mode, "DATA_DIR": str(data_dir), "DATABASE_URL": f"sqlite:///{data_dir}/meat.db",
           "SYNC_KEY": KEY if mode == "server" else "", "SECRET_KEY": os.urandom(24).hex(),
           # server o'zini boshqa nom bilan tanitadi — kompyuter shu "yangi domen"ga o'zi o'tishi kerak
           "WEBAPP_URL": f"http://localhost:{port}" if mode == "server" else ""}
    p = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
                         cwd=ROOT / "backend", env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/health", timeout=1)
            return p, base
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(p.stderr.read().decode())


class C:
    def __init__(self, base):
        self.base, self.tok = base, None

    def __call__(self, path, body=None, method=None):
        h = {"Content-Type": "application/json"}
        if self.tok:
            h["Authorization"] = "Bearer " + self.tok
        r = urllib.request.Request(self.base + path, json.dumps(body).encode() if body is not None else None, h,
                                   method=method or ("POST" if body is not None else "GET"))
        try:
            return json.loads(urllib.request.urlopen(r).read() or b"null")
        except urllib.error.HTTPError as e:
            raise AssertionError(f"{path}: {e.code} {e.read().decode()}")

    def login(self, u="admin", p="admin"):
        self.tok = self("/api/auth/login", {"username": u, "password": p})["token"]


def state(c):
    prods = {(p["name"], p["plu"]): (p["price"], round(p["stock"], 3), round(p["wh_stock"], 3), p["category"])
             for p in c("/api/products?archived=true") or []}
    sales = c("/api/sales?date_from=2000-01-01&date_to=2100-01-01&limit=5000")
    custs = {x["name"]: x["balance"] for x in c("/api/customers")["items"]}
    users = sorted(u["username"] for u in c("/api/users"))
    cats = sorted(x["name"] for x in c("/api/categories"))
    return {"products": prods, "sales_totals": sales["totals"],
            "sales": sorted((s["no"], s["status"], s["total"], s["location"]) for s in sales["items"]),
            "customers": custs, "users": users, "cats": cats}


def check(msg, cond):
    print(("  OK  " if cond else "  XATO ") + msg)
    if not cond:
        raise SystemExit(1)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="gosht_sync_"))
    (tmp / "srv").mkdir(); (tmp / "pc").mkdir()
    srv_p, SRV = start("server", tmp / "srv")
    pc_p, PC = start("local", tmp / "pc")
    try:
        srv, pc = C(SRV), C(PC)
        # server: o'z admini bilan alohida ochilgan (demo yo'q); kompyuter: demo ma'lumot bilan
        try:
            srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": "xato"}); bad = False
        except Exception as e:
            bad = "403" in str(e) or "kalit" in str(e)
        check("serverda kalitsiz admin yaratib bo'lmaydi", bad)
        srv("/api/setup", {"username": "admin", "password": "admin", "shop_name": "Server", "setup_key": KEY})
        pc("/api/setup", {"username": "admin", "password": "admin", "demo": True})
        srv.login(); pc.login()
        pc("/api/sync/config", {"url": SRV, "key": "noto'g'ri", "interval_minutes": 20}, "PUT")
        check("noto'g'ri kalit rad etiladi", "403" in pc("/api/sync/now", {})["last_error"])
        try:
            pc("/api/sync/config", {"url": "https://boshqa.uz", "key": "x", "interval_minutes": 20}, "PUT"); changed = True
        except AssertionError as e:
            changed = "403" not in str(e)
        check("kalitni bilmasdan server manzilini o'zgartirib bo'lmaydi", not changed)
        try:
            pc("/api/sync/config/unlock", {"current_key": "xato"}); opened = True
        except AssertionError:
            opened = False
        check("noto'g'ri kalit bilan xizmat oynasi ochilmaydi", not opened)
        check("to'g'ri kalit bilan ochiladi", pc("/api/sync/config/unlock", {"current_key": "noto'g'ri"})["url"] == SRV)
        check("kalit saqlangach sozlama yashirin", pc("/api/sync/config").get("locked") is True)
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20, "current_key": "noto'g'ri"}, "PUT")

        r = pc("/api/sync/now", {})
        check(f"1-sinxron xatosiz (yuborildi {r['last_stats'].get('sent')})", not r["last_error"])
        new_url = SRV.replace("127.0.0.1", "localhost")
        check("server aytgan yangi manzilga o'zi o'tdi", pc("/api/sync/config/unlock", {"current_key": KEY})["url"] == new_url
              and "yangilandi" in r.get("url_note", ""))
        srv.login()  # parol kompyuterdagi bilan bir xil
        a, b = state(pc), state(srv)
        check("tovarlar, qoldiq (do'kon+sklad), narxlar bir xil", a["products"] == b["products"])
        check(f"sotuvlar bir xil ({a['sales_totals']['count']} ta)", a["sales"] == b["sales"])
        check("xaridorlar qarzi bir xil", a["customers"] == b["customers"])
        check("foydalanuvchilar birlashdi (admin ikki marta emas)", a["users"] == b["users"] == ["admin", "sotuvchi"])

        # ---- ikkala tomonda bir vaqtda ish ----
        P = {p["name"]: p for p in pc("/api/products")}
        S = {p["name"]: p for p in srv("/api/products")}
        lav_pc = next(c for c in pc("/api/customers")["items"] if c["name"].startswith("Lavita"))
        lav_srv = next(c for c in srv("/api/customers")["items"] if c["name"].startswith("Lavita"))
        mol_pc, mol_srv = P["Mol go'shti (lahm)"], S["Mol go'shti (lahm)"]
        # kompyuter: do'konda sotuv (qarz bilan)
        pc("/api/stock/in", {"product_id": mol_pc["id"], "qty": 60})
        s1 = pc("/api/sales", {"items": [{"product_id": mol_pc["id"], "qty": 50, "price": 200000}],
                               "paid_cash": 2000000, "paid_card": 1500000, "customer_id": lav_pc["id"]})
        # server (Telegram): skladdan sotuv, skladdan do'konga ko'chirish, kirim, qarz to'lovi, narx o'zgarishi
        srv("/api/sales", {"items": [{"product_id": mol_srv["id"], "qty": 20}], "paid_cash": 10**8, "location": "sklad"})
        srv("/api/stock/transfer", {"product_id": mol_srv["id"], "qty": 30, "from_loc": "sklad", "to_loc": "shop"})
        srv("/api/stock/in", {"product_id": S["Qo'y go'shti"]["id"], "qty": 25, "location": "sklad"})
        srv(f"/api/customers/{lav_srv['id']}/payments", {"cash": 500000, "card": 0, "note": "Telegram"})
        time.sleep(1.1)
        srv(f"/api/products/{S['Mol jigari']['id']}/price", {"price": 77000}, "PUT")
        # bir xil tovar narxi ikki tomonda: keyingisi (kompyuter) yutishi kerak
        srv(f"/api/products/{S['Mol tili']['id']}/price", {"price": 90000}, "PUT")
        time.sleep(1.1)
        pc(f"/api/products/{P['Mol tili']['id']}/price", {"price": 91000}, "PUT")
        # ikkala tomonda bir vaqtda yangi tovar (bir xil keyingi PLU oladi -> to'qnashuv)
        pc("/api/products", {"name": "Kompyuter tovari", "unit": "kg", "price": 1000})
        srv("/api/products", {"name": "Telegram tovari", "unit": "kg", "price": 2000})
        # serverda yangi xaridor, kompyuterda chek bekor qilish
        srv("/api/customers", {"name": "Yangi restoran (Telegram)", "phone": "+998"})
        old = pc("/api/sales?date_from=2000-01-01&date_to=2100-01-01")["items"][-1]
        pc(f"/api/sales/{old['id']}/void", {"reason": "test"})

        r = pc("/api/sync/now", {})
        check("2-sinxron xatosiz", not r["last_error"])
        r = pc("/api/sync/now", {})   # PLU to'qnashuvi tuzatilgani ham yetib borsin
        check("3-sinxron xatosiz", not r["last_error"])
        a, b = state(pc), state(srv)
        check("qoldiqlar (sotuv, ko'chirish, kirim) ikki tomonda bir xil", a["products"] == b["products"])
        check("sotuvlar (kompyuter + Telegram) bir xil, bekor qilingan ham", a["sales"] == b["sales"])
        check("qarzlar bir xil (Telegram'dagi to'lov hisobga olindi)", a["customers"] == b["customers"])
        mol = next(v for k, v in a["products"].items() if k[0] == "Mol go'shti (lahm)")
        check(f"Mol go'shti: do'kon/sklad = {mol[1]}/{mol[2]}", True)
        check("Telegram'dagi narx o'zgarishi kompyuterga keldi (77 000)",
              next(v for k, v in a["products"].items() if k[0] == "Mol jigari")[0] == 77000)
        check("bir xil tovarda keyingi o'zgarish yutdi (91 000)",
              next(v for k, v in b["products"].items() if k[0] == "Mol tili")[0] == 91000)
        plus = [k[1] for k in a["products"] if k[0] in ("Kompyuter tovari", "Telegram tovari")]
        check(f"PLU to'qnashuvi hal bo'ldi: {sorted(plus)}", len(set(plus)) == 2)
        check("Telegram'dagi yangi xaridor kompyuterda", "Yangi restoran (Telegram)" in a["customers"])
        check("Telegram cheki T raqami bilan", any(s[0].startswith("T") for s in a["sales"]))

        # o'chirish ham o'tadi
        cid = srv("/api/categories", {"name": "Vaqtinchalik"})["id"]
        pc("/api/sync/now", {})
        check("yangi kategoriya kompyuterda", "Vaqtinchalik" in state(pc)["cats"])
        srv(f"/api/categories/{cid}", method="DELETE")
        pc("/api/sync/now", {})
        check("o'chirilgan kategoriya kompyuterdan ham o'chdi", "Vaqtinchalik" not in state(pc)["cats"])

        r = pc("/api/sync/now", {})
        check(f"qayta sinxron — bo'sh (yuborildi {r['last_stats']['sent']}, olindi {r['last_stats']['received']})",
              r["last_stats"]["sent"] == 0)
        print("OK: ikki tomonlama sinxron to'g'ri ishlaydi")
    finally:
        for p in (srv_p, pc_p):
            p.terminate()
            p.wait(timeout=10)
            err = p.stderr.read().decode()
            if "Traceback" in err:
                print(err[-3000:])


if __name__ == "__main__":
    main()
