import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import SECRET_KEY, TELEGRAM_BOT_TOKEN, TOKEN_HOURS
from .db import get_db
from .models import User

_ITER = 200_000


def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), _ITER).hex()
    return f"pbkdf2${_ITER}${salt}${dk}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, it, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), int(it)).hex()
        return hmac.compare_digest(calc, dk)
    except Exception:
        return False


def make_token(user: User) -> str:
    exp = datetime.now(timezone.utc) + timedelta(hours=TOKEN_HOURS)
    return jwt.encode({"sub": str(user.id), "exp": exp}, SECRET_KEY, algorithm="HS256")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Tizimga kiring")
    try:
        data = jwt.decode(auth[7:], SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Sessiya tugadi, qayta kiring")
    user = db.get(User, int(data["sub"]))
    if not user or not user.is_active:
        raise HTTPException(401, "Foydalanuvchi topilmadi")
    return user


def admin_only(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(403, "Faqat administrator uchun")
    return user


ROLES = {"admin": "Administrator (kirim, xarajat, hammasi)", "manager": "Mudir", "seller": "Sotuvchi (do'kon + sklad)"}


def staff_only(user: User = Depends(current_user)) -> User:
    """Kirim, chiqim, ko'chirish: administrator yoki mudir."""
    if user.role not in ("admin", "manager"):
        raise HTTPException(403, "Bu amal mudir yoki administrator uchun")
    return user


def intake_only(user: User = Depends(current_user)) -> User:
    """Tovar kirimi, yangi tovar va xarajat: administrator yoki mudir."""
    if user.role not in ("admin", "manager"):
        raise HTTPException(403, "Tovar kirimi va xarajat — administrator uchun")
    return user


def producer(user: User = Depends(current_user)) -> User:
    """Yarim tayyor mahsulot uchun tovar berish (ishlab chiqarish): administrator, mudir yoki sotuvchi."""
    if user.role not in ("admin", "manager", "seller"):
        raise HTTPException(403, "Bu amal uchun ruxsat yo'q")
    return user


def mover(user: User = Depends(current_user)) -> User:
    """Ko'chirish: administrator, mudir; sotuvchi — faqat skladdan do'konga (tekshiruv endpointda)."""
    if user.role not in ("admin", "manager", "seller"):
        raise HTTPException(403, "Bu amal uchun ruxsat yo'q")
    return user


def no_keeper(user: User = Depends(current_user)) -> User:
    """Omborchi sotuv qilmaydi."""
    if user.role == "keeper":
        raise HTTPException(403, "Omborchi sotuv va qarz to'lovini kirita olmaydi")
    return user


def loc_guard(user: User, loc: str):
    """Faqat o'z joyi (sklad yoki do'kon) bilan ishlaydigan xodim boshqa joyga tegolmaydi."""
    if user.location and loc != user.location:
        name = {"shop": "do'kon", "sklad": "sklad"}.get(user.location, user.location)
        raise HTTPException(403, f"Siz faqat {name} bilan ishlaysiz")


def user_loc(user: User, loc: str) -> str:
    """Ro'yxatlar uchun: joyga bog'langan xodim faqat o'z joyini ko'radi."""
    return user.location or loc


def check_telegram_init_data(init_data: str, max_age: int = 86400) -> dict:
    """Telegram WebApp initData imzosini tekshiradi va user ma'lumotini qaytaradi."""
    if not TELEGRAM_BOT_TOKEN:
        raise HTTPException(503, "Bot tokeni hali sozlanmagan")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", TELEGRAM_BOT_TOKEN.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(calc, received):
        raise HTTPException(401, "Telegram imzosi noto'g'ri")
    if time.time() - int(pairs.get("auth_date", "0")) > max_age:
        raise HTTPException(401, "Telegram sessiyasi eskirgan, botni qayta oching")
    return json.loads(pairs.get("user", "{}"))
