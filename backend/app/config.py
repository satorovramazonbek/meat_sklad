"""Server sozlamalari — muhit o'zgaruvchilaridan (.env) o'qiladi."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BASE_DIR.parent

# Ish rejimi:
#   local  — Windows exe: baza shu kompyuterda, server bilan har N daqiqada ikki tomonlama sinxron
#   server — VPS / hosting: Telegram WebApp + bot shu yerda ishlaydi; kompyuterlar shu bilan sinxronlanadi
#   online — sinxronsiz oddiy server (sinov uchun)
APP_MODE = os.getenv("APP_MODE", "online").strip().lower()
if APP_MODE == "mirror":      # eski nom (v1.0.x) — endi to'liq server
    APP_MODE = "server"
DATA_DIR = Path(os.getenv("DATA_DIR", str(ROOT_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)
MIRROR_DB = DATA_DIR / "meat.db"

DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{MIRROR_DB}")

# server: kompyuter sinxronlashda shu kalitni ko'rsatadi
SYNC_KEY = os.getenv("SYNC_KEY", "").strip()

_key_file = DATA_DIR / ".secret_key"


def _secret() -> str:
    env = os.getenv("SECRET_KEY")
    if env:
        return env
    _key_file.parent.mkdir(parents=True, exist_ok=True)
    if not _key_file.exists():
        _key_file.write_text(secrets.token_urlsafe(48))
    return _key_file.read_text().strip()


SECRET_KEY = _secret()
TOKEN_HOURS = int(os.getenv("TOKEN_HOURS", "72"))

# Telegram WebApp: bot tokeni keyinroq .env ga yoziladi (bot xabar yubormaydi,
# faqat WebApp kirishini tekshirish va /start tugmasi uchun).
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()
# Faqat bitta joy bilan ishlaydigan server: ONLY_LOC=sklad — sklad o'z bazasi bilan, do'kon (exe) unga ulanmaydi.
# Skladdan do'konga mol "berilganda" faqat sklad qoldig'idan ayiriladi va tarixda "Do'konga berildi" deb yoziladi.
ONLY_LOC = os.getenv("ONLY_LOC", "").strip().lower() if os.getenv("ONLY_LOC", "").strip().lower() in ("shop", "sklad") else ""

FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR", str(ROOT_DIR / "frontend")))
