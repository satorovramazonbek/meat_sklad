"""Exe'dan foydalanish huquqi (yoqish/o'chirish) — WebApp'dan, faqat bitta Telegram foydalanuvchisi boshqaradi.

Server: holat DATA_DIR/license.json da (sinxron qilinmaydi — kompyuter uni o'zgartira olmaydi).
Kompyuter (exe): internet bo'lsa har daqiqada va har sinxronda serverdan so'raydi; oxirgi bilgan holatini
bazada (app_meta) saqlaydi. Internet yo'q paytda oxirgi holat amal qiladi: yoqilgan bo'lsa — ishlayveradi,
o'chirilgan bo'lsa — ishlamaydi. Internet kelishi bilan darrov tekshiriladi.
Bloklanganda ma'lumot o'chmaydi, sinxron (serverga yuborish) ishlayveradi — faqat dasturdan foydalanib bo'lmaydi.
"""
import json
import os
import threading
import time
from datetime import datetime

from ..config import APP_MODE, DATA_DIR

OWNER_TG = int(os.environ.get("LICENSE_OWNER_TG", "6394467123"))
DEFAULT_MSG = "Dasturdan foydalanish vaqtincha to'xtatilgan. Administrator bilan bog'laning."
CHECK_EVERY = int(os.environ.get("LICENSE_CHECK_EVERY", "30"))   # soniya: internet bo'lsa shuncha vaqtda bir serverdan so'raladi
_lock = threading.Lock()
_cache: dict | None = None
_last_check = {"at": 0.0}


# ---------------- server ----------------
def _path():
    return DATA_DIR / "license.json"


def server_state() -> dict:
    try:
        d = json.loads(_path().read_text(encoding="utf-8"))
    except Exception:
        d = {}
    return {"enabled": d.get("enabled", True) is not False, "message": d.get("message") or "",
            "changed_at": d.get("changed_at"), "by": d.get("by", "")}


def server_set(enabled: bool, message: str, by: str) -> dict:
    with _lock:
        d = {"enabled": bool(enabled), "message": (message or "").strip()[:300],
             "changed_at": datetime.now().isoformat(timespec="seconds"), "by": by}
        tmp = _path().with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_path())
    return server_state()


def devices() -> dict:
    try:
        return json.loads((DATA_DIR / "devices.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def public(st: dict) -> dict:
    """Kompyuterga beriladigani."""
    return {"enabled": st["enabled"], "message": st["message"] or (DEFAULT_MSG if not st["enabled"] else "")}


# ---------------- kompyuter ----------------
def _meta_get() -> dict:
    from sqlalchemy import text
    from ..db import engine
    try:
        with engine.connect() as c:
            v = c.execute(text("SELECT value FROM app_meta WHERE key = 'license'")).scalar()
        return json.loads(v) if v else {}
    except Exception:
        return {}


def _meta_set(d: dict):
    from sqlalchemy import text
    from ..db import engine
    v = json.dumps(d, ensure_ascii=False)
    with engine.begin() as c:
        if c.execute(text("UPDATE app_meta SET value = :v WHERE key = 'license'"), {"v": v}).rowcount == 0:
            c.execute(text("INSERT INTO app_meta(key, value) VALUES ('license', :v)"), {"v": v})


def local_state() -> dict:
    global _cache
    if _cache is None:
        d = _meta_get()
        _cache = {"enabled": d.get("enabled", True) is not False, "message": d.get("message") or "",
                  "checked_at": d.get("checked_at"), "changed_at": d.get("changed_at")}
    return dict(_cache)


def locked() -> bool:
    return APP_MODE == "local" and not local_state()["enabled"]


def apply_remote(remote: dict | None):
    """Serverdan kelgan holatni saqlaydi (sinxron javobi yoki alohida so'rov)."""
    global _cache
    if not isinstance(remote, dict) or "enabled" not in remote:
        return
    cur = local_state()
    now = datetime.now().isoformat(timespec="seconds")
    new = {"enabled": remote["enabled"] is not False, "message": remote.get("message") or "", "checked_at": now,
           "changed_at": cur.get("changed_at") if cur["enabled"] == (remote["enabled"] is not False) else now}
    with _lock:
        _meta_set(new)
        _cache = new


def check_now() -> dict:
    """Serverdan hozir so'raydi (ulangan bo'lsa). Internet yo'q bo'lsa — oxirgi holat qoladi."""
    _last_check["at"] = time.time()
    from . import sync
    c = sync.load()
    if not c.get("url") or not c.get("key"):
        return {**local_state(), "online": False, "error": "server bilan ulanmagan"}
    try:
        r = sync._request(c, "GET", "/api/sync/license")
        apply_remote(r)
        sync.set_chats(r.get("chats"))
        return {**local_state(), "online": True, "error": ""}
    except Exception as e:
        return {**local_state(), "online": False, "error": str(e)[:200]}


def maybe_check():
    if time.time() - _last_check["at"] >= CHECK_EVERY:
        check_now()


def status() -> dict:
    st = local_state()
    return {"locked": not st["enabled"], "message": (st["message"] or DEFAULT_MSG) if not st["enabled"] else "",
            "checked_at": st.get("checked_at")}
