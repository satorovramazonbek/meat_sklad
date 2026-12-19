import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import hmac

from ..config import APP_MODE, ONLY_LOC, SYNC_KEY, TELEGRAM_BOT_TOKEN
from ..version import VERSION
from ..db import get_db
from ..models import User
from ..security import (admin_only, check_telegram_init_data, current_user, hash_password,
                        make_token, verify_password)
from .common import user_out

router = APIRouter(prefix="/api", tags=["auth"])

THEMES = {"light", "dark", "sepia", "night", "forest", "contrast"}


class LoginIn(BaseModel):
    username: str = ""     # bo'sh — faqat parol bilan kirish (parol egasini o'zi topadi)
    password: str


class SetupIn(BaseModel):
    username: str
    password: str
    full_name: str = ""
    shop_name: str = ""
    demo: bool = False
    setup_key: str = ""   # server rejimida: SYNC_KEY (begona odam admin bo'lib olmasin)


class TgIn(BaseModel):
    init_data: str


class UserIn(BaseModel):
    username: str
    full_name: str = ""
    password: str = ""
    role: str = "seller"
    location: str = ""
    telegram_id: int | None = None
    is_active: bool = True


@router.get("/status")
def status(db: Session = Depends(get_db)):
    out = {"needs_setup": db.scalar(select(func.count(User.id))) == 0,
           "telegram": bool(TELEGRAM_BOT_TOKEN), "mode": APP_MODE, "version": VERSION, "only_loc": ONLY_LOC}
    if APP_MODE == "server" and not ONLY_LOC:
        from ..services.replica import last_seen
        out["synced_at"] = last_seen(db)   # kompyuter oxirgi marta qachon sinxronlangan
    if APP_MODE == "local" and out["needs_setup"]:
        # Ulangan o'rnatuvchi: server foydalanuvchilarni olib kelguncha "Birinchi sozlash" ko'rsatilmaydi
        from ..services import sync as sync_service
        c, pp = sync_service.load(), sync_service._preset_path()
        out["connecting"] = bool((pp and pp.exists()) or (c["key"] and not c["last_ok"]))
        out["connect_error"] = c.get("last_error") or ""
    return out


@router.post("/setup")
def setup(data: SetupIn, db: Session = Depends(get_db)):
    if db.scalar(select(func.count(User.id))):
        raise HTTPException(400, "Administrator allaqachon yaratilgan")
    if APP_MODE == "server":
        # Server internetda ochiq: birinchi admin faqat server kaliti bilan yaratiladi
        if not SYNC_KEY or not hmac.compare_digest(data.setup_key.strip().encode(), SYNC_KEY.encode()):
            raise HTTPException(403, "Server kaliti (SYNC_KEY) noto'g'ri")
    if len(data.username.strip()) < 3 or len(data.password) < 4:
        raise HTTPException(400, "Login kamida 3, parol kamida 4 belgi bo'lsin")
    u = User(username=data.username.strip().lower(), full_name=data.full_name.strip(),
             password_hash=hash_password(data.password), role="admin")
    db.add(u)
    db.commit()
    from ..services import settings as st
    if data.shop_name.strip():
        st.save(db, {"shop_name": data.shop_name.strip()})
    if data.demo:
        from ..seed import seed_demo
        seed_demo(db, u)
    return {"token": make_token(u), "user": user_out(u)}


@router.post("/auth/login")
def login(data: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    _throttle(ip)
    name = data.username.strip().lower()
    if name:
        u = db.scalar(select(User).where(User.username == name))
        found = [u] if u and u.is_active and verify_password(data.password, u.password_hash) else []
    else:
        found = _by_password(db, data.password)
    if len(found) > 1:
        raise HTTPException(400, "Bu parol bir nechta foydalanuvchida bor — «Login bilan kirish» ni bosing")
    if not found:
        _fail(ip)
        time.sleep(0.5)
        raise HTTPException(401, "Parol noto'g'ri" if not name else "Login yoki parol noto'g'ri")
    _fails.pop(ip, None)
    return {"token": make_token(found[0]), "user": user_out(found[0])}


# Faqat parol bilan kirish: parol egasi qidiriladi (Telegram bot yaratgan tg… hisoblari bundan mustasno)
def _by_password(db: Session, pw: str, exclude_id: int = 0) -> list:
    if not pw:
        return []
    return [u for u in db.scalars(select(User).where(User.is_active.is_(True), User.id != exclude_id))
            if not (u.username.startswith("tg") and u.username[2:].isdigit()) and verify_password(pw, u.password_hash)]


def _unique_pw(db: Session, pw: str, uid: int = 0):
    if _by_password(db, pw, uid):
        raise HTTPException(400, "Bu parol boshqa foydalanuvchida bor — boshqa parol tanlang (parol bilan kirishda adashmasin)")


# Parol terib topishdan himoya: bir manzildan 10 daqiqada 8 ta xato — 10 daqiqa kutish
_fails: dict = {}


def _throttle(ip: str):
    n, t0 = _fails.get(ip, (0, 0.0))
    if time.time() - t0 > 600:
        _fails.pop(ip, None)
    elif n >= 8:
        raise HTTPException(429, "Ko'p marta noto'g'ri parol kiritildi. 10 daqiqadan keyin urinib ko'ring")


def _fail(ip: str):
    n, t0 = _fails.get(ip, (0, 0.0))
    _fails[ip] = (n + 1, t0 if n and time.time() - t0 <= 600 else time.time())


@router.post("/auth/telegram")
def telegram_login(data: TgIn, db: Session = Depends(get_db)):
    tg = check_telegram_init_data(data.init_data)
    u = db.scalar(select(User).where(User.telegram_id == int(tg.get("id", 0))))
    if not u or not u.is_active:
        raise HTTPException(403, f"Telegram ID {tg.get('id')} hech bir foydalanuvchiga ulanmagan. "
                                 "Administrator Sozlamalar → Foydalanuvchilar bo'limida shu ID ni kiritsin.")
    return {"token": make_token(u), "user": user_out(u)}


@router.get("/auth/me")
def me(user: User = Depends(current_user)):
    from ..services import license as lic
    return {**user_out(user), "license_owner": APP_MODE == "server" and lic.is_owner(user)}


class ThemeIn(BaseModel):
    theme: str


@router.put("/auth/theme")
def set_theme(data: ThemeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if data.theme not in THEMES:
        raise HTTPException(400, "Bunday mavzu yo'q")
    user.theme = data.theme
    db.merge(user)
    db.commit()
    return {"ok": True}


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


@router.put("/auth/password")
def change_password(data: PasswordIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not verify_password(data.old_password, user.password_hash):
        raise HTTPException(400, "Eski parol noto'g'ri")
    if len(data.new_password) < 4:
        raise HTTPException(400, "Yangi parol kamida 4 belgi bo'lsin")
    _unique_pw(db, data.new_password, user.id)
    user.password_hash = hash_password(data.new_password)
    db.merge(user)
    db.commit()
    return {"ok": True}


# ---------- foydalanuvchilar (admin) ----------
@router.get("/users")
def users(db: Session = Depends(get_db), _=Depends(admin_only)):
    return [user_out(u) for u in db.scalars(select(User).order_by(User.id))]


def _apply(u: User, data: UserIn, db: Session):
    if data.role not in ("admin", "manager", "keeper", "seller"):
        raise HTTPException(400, "Rol noto'g'ri")
    if data.location not in ("", "shop", "sklad"):
        raise HTTPException(400, "Joy noto'g'ri")
    name = data.username.strip().lower()
    if len(name) < 3:
        raise HTTPException(400, "Login kamida 3 belgi")
    other = db.scalar(select(User).where(User.username == name, User.id != (u.id or 0)))
    if other:
        raise HTTPException(400, "Bu login band")
    if data.telegram_id:
        other = db.scalar(select(User).where(User.telegram_id == data.telegram_id, User.id != (u.id or 0)))
        if other:
            raise HTTPException(400, f"Bu Telegram ID «{other.username}» ga ulangan")
    u.username, u.full_name, u.role = name, data.full_name.strip(), data.role
    u.location = "" if data.role == "admin" else data.location
    u.telegram_id, u.is_active = data.telegram_id or None, data.is_active
    if data.password:
        if len(data.password) < 4:
            raise HTTPException(400, "Parol kamida 4 belgi")
        _unique_pw(db, data.password, u.id or 0)
        u.password_hash = hash_password(data.password)


@router.post("/users")
def create_user(data: UserIn, db: Session = Depends(get_db), _=Depends(admin_only)):
    if not data.password:
        raise HTTPException(400, "Parol kiriting")
    u = User(password_hash="")
    _apply(u, data, db)
    db.add(u)
    db.commit()
    return user_out(u)


@router.put("/users/{uid}")
def update_user(uid: int, data: UserIn, db: Session = Depends(get_db), me: User = Depends(admin_only)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Topilmadi")
    if u.id == me.id and (data.role != "admin" or not data.is_active):
        raise HTTPException(400, "O'zingizni admin rolidan olib tashlay olmaysiz")
    _apply(u, data, db)
    db.commit()
    return user_out(u)
