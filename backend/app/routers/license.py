"""Exe'dan foydalanish huquqi — kompyuterdagi holat. Boshqarish faqat Telegram botda (egasi, bot.py: on_owner)."""
from fastapi import APIRouter

from ..config import APP_MODE
from ..services import license as lic

router = APIRouter(prefix="/api/license", tags=["license"])


# ---- kompyuter (exe): kirishsiz ham ishlaydi — bloklangan oynada ko'rsatish uchun ----
@router.get("/status")
def status():
    if APP_MODE != "local":
        return {"locked": False}
    return lic.status()


@router.post("/check")
def check():
    """«Qayta tekshirish» tugmasi — serverdan hozir so'raydi."""
    if APP_MODE != "local":
        return {"locked": False}
    r = lic.check_now()
    return {**lic.status(), "online": r.get("online"), "error": r.get("error", "")}
