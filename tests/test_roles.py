"""Yangi rollar: sotuvchi (do'konda sotadi + «Sklad»: do'konga berish, yarim tayyor uchun berish), administrator
(kirim, xarajat), «kirim» (omborchi) roli yo'q; CEO — egasi botda Telegram ID bilan ulaydi: xabarlar + statistika.

    python tests/test_roles.py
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
os.environ["TELEGRAM_BOT_TOKEN"] = "777:roles"
import test_license as TL  # noqa: E402
from test_sync import KEY, C  # noqa: E402

OWNER, CEO = 6394467123, 5000001


def check(msg, cond, extra=""):
    print(("  OK  " if cond else "  XATO ") + msg + (f"  [{extra}]" if not cond and extra else ""))
    if not cond:
        raise SystemExit(1)


def until(f, sec=40):
    t = time.time()
    while time.time() - t < sec:
        try:
            if f(): return round(time.time() - t, 1)
        except Exception:
            pass
        time.sleep(0.3)


def main():
    sd, pd = Path(tempfile.mkdtemp(prefix="ro_srv_")), Path(tempfile.mkdtemp(prefix="ro_pc_"))
    sport, pport = TL.free_port(), TL.free_port()
    sp, SRV = TL.run("server", sd, sport)
    pp, PC = TL.run("local", pd, pport)
    procs = [sp, pp]
    try:
        srv = C(SRV); srv("/api/setup", {"username": "admin", "password": "admin", "setup_key": KEY}); srv.login()
        srv("/api/users", {"username": "tg6394467123", "password": "x-dev-1", "role": "admin", "telegram_id": OWNER})
        pc = C(PC); pc("/api/setup", {"username": "boshliq", "password": "boshliq-1"}); pc.login("boshliq", "boshliq-1")
        pc("/api/sync/config", {"url": SRV, "key": KEY, "interval_minutes": 20}, "PUT")
        pc("/api/sync/now", {})
        pc("/api/users", {"username": "sotuvchi1", "full_name": "Ali", "password": "sotuv-1", "role": "seller", "location": "shop"})
        sel = C(PC); sel.login("sotuvchi1", "sotuv-1")
        pc("/api/users", {"username": "sotuvchi2", "password": "sotuv-2", "role": "seller", "location": ""})
        sel2 = C(PC); sel2.login("sotuvchi2", "sotuv-2")

        print("— «Kirim» (omborchi) roli yo'q")
        check("omborchi yaratib bo'lmaydi", TL.code(pc, "/api/users", {"username": "kirim2", "password": "kirim-22", "role": "keeper"}) == 400)

        print("— Administrator: skladga va do'konga kirim, yangi tovar, xarajat")
        beef = pc("/api/products", {"name": "Mol go'shti", "unit": "kg", "price": 130000, "cost_price": 100000, "initial_stock": 100, "location": "sklad"})
        pc("/api/stock/in", {"product_id": beef["id"], "qty": 10, "cost_price": 100000, "location": "shop"})
        kat = pc("/api/products", {"name": "Kotlet", "unit": "dona", "price": 15000, "semi": True})
        pc("/api/expenses", {"kind": "other", "category": "Svet", "amount": 100000})
        p = next(x for x in pc("/api/products") if x["id"] == beef["id"])
        check("skladda 100, do'konda 10", (p["wh_stock"], p["stock"]) == (100, 10), p)

        print("— Sotuvchi: kirim, yangi tovar, xarajat — YO'Q")
        check("kirim (403)", TL.code(sel, "/api/stock/in", {"product_id": beef["id"], "qty": 1, "location": "shop"}) == 403)
        check("yangi tovar (403)", TL.code(sel, "/api/products", {"name": "X", "unit": "kg", "price": 1}) == 403)
        check("xarajat (403)", TL.code(sel, "/api/expenses", {"kind": "other", "category": "a", "amount": 1}) == 403)
        check("hisobdan chiqarish (403)", TL.code(sel, "/api/stock/writeoff", {"product_id": beef["id"], "qty": 1, "location": "sklad"}) == 403)

        print("— Sotuvchi: do'konda sotadi")
        s = sel("/api/sales", {"items": [{"product_id": beef["id"], "qty": 2}], "paid_cash": 260000})
        check("sotuv bo'ldi (do'kon)", s["location"] == "shop" and s["total"] == 260000)
        check("joy biriktirilmagan sotuvchi ham skladda sota olmaydi", TL.code(sel2, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000, "location": "sklad"}) == 403)
        check("skladda sota olmaydi", TL.code(sel, "/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_cash": 130000, "location": "sklad"}) == 403)

        print("— Sotuvchi «Sklad»: skladdan do'konga beradi")
        sel("/api/stock/transfer", {"product_id": beef["id"], "qty": 20, "from_loc": "sklad", "to_loc": "shop", "receiver": "Ali"})
        p = next(x for x in pc("/api/products") if x["id"] == beef["id"])
        check("sklad 100→80, do'kon 8→28", (p["wh_stock"], p["stock"]) == (80, 28), p)
        check("teskari (do'kon→sklad) yo'q (403)", TL.code(sel, "/api/stock/transfer", {"product_id": beef["id"], "qty": 1, "from_loc": "shop", "to_loc": "sklad"}) == 403)
        mv = sel("/api/stock/moves?location=sklad&kind=transfer")
        check("sklad tarixini ko'radi, tannarxsiz", mv and mv[0]["location"] == "sklad" and "cost_price" not in mv[0] and "sum" not in mv[0])
        check("tovarlarda tannarx yo'q", all("cost_price" not in x for x in sel("/api/products?location=sklad")))

        print("— Sotuvchi «Sklad»: yarim tayyor mahsulot uchun beradi (skladdan → kotlet do'konga)")
        r = sel("/api/productions", {"output_id": kat["id"], "output_qty": 20, "location": "sklad", "out_location": "shop",
                                     "inputs": [{"product_id": beef["id"], "qty": 2}], "unit_cost": None})
        check("javobda tannarx yo'q", not any(k in r for k in ("unit_cost", "total_cost")), list(r))
        p = next(x for x in pc("/api/products") if x["id"] == beef["id"])
        k = next(x for x in pc("/api/products") if x["id"] == kat["id"])
        check("go'sht skladdan 80→78, kotlet do'konda 20, skladda 0", (p["wh_stock"], k["stock"], k["wh_stock"]) == (78, 20, 0), (p, k))
        check("tannarx xom ashyodan hisoblandi (2×100 000 / 20 = 10 000)", k["cost_price"] == 10000, k["cost_price"])
        pr = pc(f"/api/productions/{r['id']}")
        check("admin ko'radi: tannarx 10 000", pr["unit_cost"] == 10000)
        pc(f"/api/productions/{r['id']}/void", {"reason": "sinov"})
        p = next(x for x in pc("/api/products") if x["id"] == beef["id"])
        k = next(x for x in pc("/api/products") if x["id"] == kat["id"])
        check("bekor qilinganda: kotlet do'kondan ayirildi, go'sht skladga qaytdi", (p["wh_stock"], k["stock"]) == (80, 0), (p, k))

        print("— CEO: egasi botda Telegram ID bilan ulaydi")
        os.environ.update({"APP_MODE": "server", "DATA_DIR": str(sd), "DATABASE_URL": f"sqlite:///{sd}/meat.db", "API_URL": SRV,
                           "SECRET_KEY": "k" * 48})
        sys.path.insert(0, str(ROOT / "backend"))
        import bot
        sent = []
        bot.tg = lambda method, **pp_: sent.append((method, pp_)) or {"ok": True}

        def say(uid, text):
            sent.clear()
            bot.handle({"message": {"chat": {"id": uid}, "from": {"id": uid, "first_name": "X"}, "text": text, "message_id": 5}})
            return " ".join(x.get("text", "") for _, x in sent)

        def tap(uid, data):
            sent.clear()
            bot.handle({"callback_query": {"id": "1", "data": data, "from": {"id": uid, "first_name": "X"},
                                           "message": {"chat": {"id": uid}, "message_id": 9}}})
            return " ".join(x.get("text", "") for _, x in sent)

        check("begona odam CEO qo'sha olmaydi", "CEO'ning Telegram ID" not in tap(CEO, "lic:ceo"))
        check("egasi: «👔 CEO» tugmasi", "CEO'ning Telegram ID" in tap(OWNER, "lic:ceo"))
        t = say(OWNER, str(CEO))
        check("CEO ulandi va unga xush kelibsiz xabari ketdi", f"✅ {CEO}" in t and any(x.get("chat_id") == CEO for _, x in sent), t)
        check("serverda CEO — administrator, Telegram ID bilan", any(u["telegram_id"] == CEO and u["role"] == "admin" and u["is_active"] for u in srv("/api/users")))
        srv("/api/settings", {"ceo_tg": "999"}, "PUT")
        check("WebApp orqali CEO'ni o'zgartirib bo'lmaydi", bot.ceo_ids() == [CEO])

        print("— CEO'ga exe'dagi har bir amal xabari boradi")
        check("exe yangi CEO'ni serverdan oldi", until(lambda: CEO in json.loads((pd / "sync.json").read_text()).get("tg_chats", [])) is not None)
        s = sel("/api/sales", {"items": [{"product_id": beef["id"], "qty": 1}], "paid_card": 130000})
        check("sotuv xabari CEO'ga", until(lambda: any(b["chat_id"] == CEO and f"Sotuv № {s['no']}" in b["text"] for b in got)) is not None)
        pc("/api/stock/in", {"product_id": beef["id"], "qty": 5, "cost_price": 99000, "location": "sklad"})
        check("kirim xabari CEO'ga", until(lambda: any(b["chat_id"] == CEO and "Kirim: Mol go'shti +5 kg" in b["text"] for b in got)) is not None)
        sel("/api/stock/transfer", {"product_id": beef["id"], "qty": 3, "from_loc": "sklad", "to_loc": "shop"})
        check("do'konga berish xabari CEO'ga", until(lambda: any(b["chat_id"] == CEO and "Sklad → Do'kon 3 kg" in b["text"] for b in got)) is not None)

        print("— CEO botda: statistika (parolsiz)")
        t = say(CEO, "/start")
        check("CEO menyusida «📈 Statistika»", "📈 Statistika" in json.dumps([x.get("reply_markup") for _, x in sent], ensure_ascii=False), t)
        check("sinxron: exe sotuvlari serverda", until(lambda: srv("/api/sales")["totals"]["count"] == 2) is not None)
        t = say(CEO, "📈 Statistika")
        check("statistika: tushum, foyda, top, qarz", all(w in t for w in ("Statistika — Bugun", "Sof tushum: <b>390 000", "Yalpi foyda", "Top tovarlar", "Do'kon", "Sklad", "umumiy qarzi")), t)
        check("davr tugmalari va batafsil panel", '"st:week"' in json.dumps([x.get("reply_markup") for _, x in sent]))
        check("«Oy» tugmasi ishlaydi", "Shu oy" in tap(CEO, "st:month"))
        t = say(CEO, "📦 Qoldiq")
        check("qoldiq: avval «sklad yoki do'kon?» so'raladi", "Qaysi qoldiqni" in t and '"stk:sklad"' in json.dumps([x.get("reply_markup") for _, x in sent]), t)
        srv_beef = next(x for x in srv("/api/products") if x["name"] == "Mol go'shti")
        t = tap(CEO, "stk:sklad")
        check("sklad qoldig'i (faqat sklad) + jami qiymat", "Sklad qoldig'i" in t and f"<b>{srv_beef['wh_stock']:g} kg</b>" in t and "qiymati" in t, t)
        t = tap(CEO, "stk:shop")
        check("do'kon qoldig'i (faqat do'kon)", "Do'kon qoldig'i" in t and f"<b>{srv_beef['stock']:g} kg</b>" in t, t)
        check("ikkalasi", "sklad / do'kon" in tap(CEO, "stk:both"))
        check("sotuvchi botda statistikani ochib bo'lmaydi (bot paroli yo'q — begona)", "Statistika —" not in say(7777, "📈 Statistika"))

        print("— Eski «kirim» xodimlari dastur yangilanganda o'chiriladi")
        pp.terminate(); pp.wait()
        con = sqlite3.connect(pd / "meat.db")
        con.execute("INSERT INTO users(uid, rev, username, full_name, password_hash, role, location, is_active, created_at, updated_at, theme) "
                    "VALUES ('kpr1', 0, 'kirim', 'Omborchi', 'x', 'keeper', '', 1, '2026-12-01', '2026-12-01', '')")
        con.execute("UPDATE app_meta SET value = '2' WHERE key = 'schema_version'"); con.commit(); con.close()
        pp, _ = TL.run("local", pd, pport); procs.append(pp)
        con = sqlite3.connect(pd / "meat.db")
        check("omborchi o'chirildi (yozuvlari qoladi)", con.execute("SELECT is_active FROM users WHERE username='kirim'").fetchone()[0] == 0)
        con.close()
        print("OK: yangi rollar, sotuvchining «Sklad» bo'limi, CEO botda (xabarlar + statistika)")
    finally:
        for p_ in procs:
            p_.terminate()
        tg.shutdown()


if __name__ == "__main__":
    main()
