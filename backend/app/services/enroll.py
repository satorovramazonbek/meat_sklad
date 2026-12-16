"""Bir martalik ulanish kodlari: o'rnatuvchiga server kaliti emas, shu kod joylanadi.
Kompyuter birinchi ochilishda kodni serverga beradi, server bir marta kalitni qaytaradi va kod o'ladi.

  Serverda yangi kod:  python -m app.services.enroll [kun]   (standart 30 kun amal qiladi)
"""
import hashlib
import hmac
import json
import secrets
import sys
import threading
from datetime import datetime, timedelta

from ..config import DATA_DIR

FILE = DATA_DIR / "enroll.json"
_lock = threading.Lock()


def _h(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def _read() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _write(items: list):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, indent=1), encoding="utf-8")
    tmp.replace(FILE)


def new_code(days: int = 30) -> str:
    code = secrets.token_urlsafe(24)
    with _lock:
        now = datetime.now()
        items = [x for x in _read() if not x.get("used") and x["expires"] > now.isoformat()]   # eskilarini tozalash
        items.append({"hash": _h(code), "expires": (now + timedelta(days=days)).isoformat(timespec="seconds"), "used": None})
        _write(items)
    return code


def redeem(code: str) -> bool:
    """Kod to'g'ri, muddati o'tmagan va ishlatilmagan bo'lsa — True va kod endi o'ladi."""
    if not code:
        return False
    h = _h(code)
    with _lock:
        items, now = _read(), datetime.now().isoformat(timespec="seconds")
        for x in items:
            if hmac.compare_digest(x["hash"], h) and not x.get("used") and x["expires"] > now:
                x["used"] = now
                _write(items)
                return True
    return False


if __name__ == "__main__":
    print(new_code(int(sys.argv[1]) if len(sys.argv) > 1 else 30))
