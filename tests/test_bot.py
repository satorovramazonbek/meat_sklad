"""Telegram bot oqimlari (Telegram'ga ulanmasdan): sotish (sklad), kirim, ko'chirish, qarzga sotish, ruxsatlar.

    .venv/bin/python tests/test_bot.py
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
from test_sync import C, start  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="gosht_bot_"))
SECRET = os.urandom(24).hex()
os.environ.update({"APP_MODE": "server", "DATA_DIR": str(tmp), "DATABASE_URL": f"sqlite:///{tmp}/meat.db",
                   "SECRET_KEY": SECRET, "TELEGRAM_BOT_TOKEN": "test"})


def check(msg, cond):
    print(("  OK  " if cond else "  XATO ") + msg)
    if not cond:
        raise SystemExit(1)


def main():
    import test_sync
    orig = test_sync.os.urandom
    test_sync.os.urandom = lambda n: bytes.fromhex(SECRET)[:n] if n == 24 else orig(n)  # bir xil SECRET_KEY
    srv_p, base = start("server", tmp)
    test_sync.os.urandom = orig
    try:
        c = C(base)
        c("/api/setup", {"username": "admin", "password": "admin", "demo": True, "setup_key": test_sync.KEY})
        c.login()
        r = c("/api/settings", {"bot_pw_admin": "egasi-777", "bot_pw_sklad": "sklad-555", "bot_pw_shop": "dokon-333"}, "PUT")
        check("parol xeshlari tashqariga chiqmaydi", "bot_pw_admin" not in r and r["bot_pw_admin_set"])

        os.environ["API_URL"] = base
        sys.path.insert(0, str(ROOT / "backend"))
        import bot
        bot.API_URL = base
        sent = []
        bot.tg = lambda method, **p: sent.append((method, p)) or {"ok": True}

        def say(uid, text):
            sent.clear()
            bot.handle({"message": {"chat": {"id": uid}, "from": {"id": uid, "first_name": f"Xodim{uid}"}, "text": text, "message_id": 5}})
            return sent

        def tap(uid, data):
            sent.clear()
            bot.handle({"callback_query": {"id": "1", "data": data, "from": {"id": uid}, "message": {"chat": {"id": uid}}}})
            return sent

        def last():
            return [p for m, p in sent if m == "sendMessage"][-1]

        say(999, "/start")
        check("begona odamdan parol so'raladi", "Parol" in last()["text"])
        say(999, "noto'g'ri")
        check("noto'g'ri parol rad etildi", "noto'g'ri" in last()["text"] and any(m == "deleteMessage" for m, _ in sent))
        for _ in range(4):
            say(999, "yana-xato")
        say(999, "egasi-777")
        check("5 xatodan keyin bloklandi (to'g'ri parol ham)", "15 daqiqa" in last()["text"])
        say(111, "egasi-777")
        check("egasi parol bilan kirdi", "Egasi" in last()["text"] and "keyboard" in last()["reply_markup"])
        say(222, "dokon-333")
        check("do'kon sotuvchisi kirdi (faqat do'kon)", "Sotuvchi" in last()["text"] and "Do'kon" in last()["text"])
        kb = json.dumps(last()["reply_markup"], ensure_ascii=False)
        check("sotuvchida Kirim/Ko'chirish tugmasi yo'q", "Kirim" not in kb and "Joy:" not in kb)
        say(333, "sklad-555")
        check("sklad xodimi kirdi", "Mudir" in last()["text"] and "Sklad" in last()["text"])
        us = {u["username"]: u for u in c("/api/users")}
        check("botdagi xodimlar foydalanuvchilarda: tg111/tg222/tg333", {"tg111", "tg222", "tg333"} <= set(us))

        P = {p["name"]: p for p in c("/api/products")}
        mol = P["Mol go'shti (lahm)"]
        wh0 = mol["wh_stock"]
        # sotish: skladdan, gramm bilan va narx o'zgartirib
        say(111, bot.B_SELL)
        say(111, "lahm")
        btn = last()["reply_markup"]["inline_keyboard"][0][0]
        check("qidiruv tovarni topdi: " + btn["text"], btn["callback_data"] == f"p:{mol['id']}")
        tap(111, btn["callback_data"])
        say(111, "1500g 80000")
        check("savatda 1,5 kg × 80 000", "1,5 kg" in last()["text"] and "120 000" in last()["text"])
        tap(111, "pay:cash")
        check("chek saqlandi: " + last()["text"].split("\n")[0], "saqlandi" in last()["text"] and "T" in last()["text"])
        p2 = next(p for p in c("/api/products") if p["id"] == mol["id"])
        check(f"sklad qoldig'i kamaydi {wh0} → {p2['wh_stock']}", abs(wh0 - 1.5 - p2["wh_stock"]) < 1e-6)
        s = c("/api/sales?location=sklad")["items"][0]
        check("sotuv skladda, narx 80 000", s["location"] == "sklad" and s["total"] == 120000)

        # qoldiqdan ko'p sotib bo'lmaydi
        say(111, bot.B_SELL); say(111, "lahm"); tap(111, f"p:{mol['id']}"); say(111, "99999"); tap(111, "pay:card")
        check("yetarli bo'lmasa rad etildi", "yetarli emas" in last()["text"])
        tap(111, "c:clear")

        # ko'chirish sklad -> do'kon
        say(111, bot.B_MOVE); say(111, str(mol["plu"])); tap(111, f"p:{mol['id']}"); say(111, "10"); say(111, "-")
        check("ko'chirildi: " + last()["text"].replace("\n", " "), "Sklad → Do'kon" in last()["text"])
        p3 = next(p for p in c("/api/products") if p["id"] == mol["id"])
        check("do'kon +10, sklad −10", abs(p3["stock"] - p2["stock"] - 10) < 1e-6 and abs(p2["wh_stock"] - p3["wh_stock"] - 10) < 1e-6)

        # kirim skladga
        say(111, bot.B_IN); say(111, "qo'y"); btn = last()["reply_markup"]["inline_keyboard"][0][0]; tap(111, btn["callback_data"])
        say(111, "40 70000")
        say(111, "Fermer Ali")
        check("kirim: " + last()["text"].replace("\n", " "), "Kirim" in last()["text"])

        # ko'chirish: kim olib ketdi
        say(333, bot.B_MOVE); say(333, "lahm"); tap(333, f"p:{mol['id']}"); say(333, "5")
        check("kim olib ketishi so'raldi", "Kim olib" in last()["text"])
        say(333, "Karim, 01A123BC")
        check("sklad xodimi ko'chirdi, olib ketgan yozildi", "Karim" in last()["text"])
        say(333, bot.B_SELL); say(333, "lahm"); tap(333, f"p:{mol['id']}"); say(333, "1"); tap(333, "pay:cash")
        s3 = c("/api/sales?location=sklad")["items"][0]
        check("sklad xodimining sotuvi skladda", s3["location"] == "sklad" and "Sklad" in s3["user"] or s3["user"])

        # do'kon sotuvchisi: kirim API ham taqiqlangan, faqat do'konda sotadi
        bot.chats[222]["wait"] = {"step": "qty", "action": "in", "product": mol}
        say(222, "5"); say(222, "-")
        check("sotuvchiga kirim taqiqlangan: " + last()["text"], "❌" in last()["text"])
        cust = c("/api/customers")["items"]
        lav = next(x for x in cust if x["name"].startswith("Lavita"))
        person = c("/api/customers", {"name": "Aziz aka", "kind": "person", "phone": ""})
        say(222, bot.B_SELL); say(222, "lahm"); tap(222, f"p:{mol['id']}"); say(222, "2"); tap(222, "pay:debt")
        names = json.dumps(last()["reply_markup"], ensure_ascii=False)
        check("qarzga: faqat firmalar ro'yxatda (oddiy yo'q)", "Lavita" in names and "Aziz" not in names)
        tap(222, f"cu:{lav['id']}")
        check("firmaga qarzga sotuv: " + last()["text"].replace("\n", " "), "Qarz" in last()["text"] and "🏢" in last()["text"])
        say(222, bot.B_SELL); say(222, "lahm"); tap(222, f"p:{mol['id']}"); say(222, "1"); tap(222, "c:cust"); tap(222, f"cu:{person['id']}")
        tap(222, "pay:debt")
        check("oddiy xaridorga qarz so'ralmaydi — firma tanlash taklif qilindi", "faqat firmalar" in last()["text"])
        tap(222, "pay:cash")
        check("oddiy xaridorga naqd sotuv", "👤 Aziz" in last()["text"])
        try:
            c("/api/sales", {"items": [{"product_id": mol["id"], "qty": 1}], "customer_id": person["id"]})
            check("API ham oddiy xaridorga qarzni rad etadi", False)
        except AssertionError as e:
            check("API ham oddiy xaridorga qarzni rad etadi", "Oddiy xaridorga" in str(e))
        c("/api/settings", {"person_debt": True}, "PUT")
        c("/api/sales", {"items": [{"product_id": mol["id"], "qty": 1}], "customer_id": person["id"]})
        check("sozlamada ruxsat berilgach — oddiy xaridorga qarz mumkin", True)

        say(111, bot.B_SALES)
        txt = "\n".join(p["text"] for m, p in sent if m == "sendMessage")
        check("egasi sotuvlarni ko'radi (joy, kim sotdi, kimga)", "Sklad" in txt and "Do'kon" in txt and "🏢 Lavita" in txt and "sotdi:" in txt)
        say(111, bot.B_MOVES)
        txt = "\n".join(p["text"] for m, p in sent if m == "sendMessage")
        check("egasi harakatlarni ko'radi (olib ketdi: Karim)", "olib ketdi: <b>Karim" in txt)
        say(222, bot.B_SALES)
        txt = "\n".join(p["text"] for m, p in sent if m == "sendMessage")
        check("do'kon sotuvchisi sklad sotuvlarini ko'rmaydi", "Sklad" not in txt)
        say(222, bot.B_EXIT)
        say(222, "/start")
        check("chiqqandan keyin yana parol so'raladi", "Parol" in last()["text"])

        say(111, bot.B_TODAY)
        check("bugungi hisobot (sklad, do'kon, jami)", "Tushum" in last()["text"] and "Jami" in last()["text"])
        say(111, bot.B_LOC + "Sklad")
        check("joy almashdi: Do'kon", "Do'kon" in last()["text"])
        say(111, bot.B_STOCK)
        check("qoldiq: avval sklad yoki do'kon so'raladi", "Qaysi qoldiqni" in sent[0][1]["text"])
        tap(111, "stk:sklad")
        check("qoldiq ro'yxati (sklad)", "Sklad qoldig'i" in last()["text"])
        print("OK: bot to'g'ri ishlaydi")
    finally:
        srv_p.terminate(); srv_p.wait(10)
        err = srv_p.stderr.read().decode()
        if "Traceback" in err:
            print(err[-3000:])


if __name__ == "__main__":
    main()
