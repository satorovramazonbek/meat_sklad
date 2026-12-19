"""Exe'dan foydalanish huquqi: WebApp'da boshqarish (faqat egasi-Telegram ID) va kompyuterda holat."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..config import APP_MODE
from ..models import User
from ..security import current_user
from ..services import license as lic

router = APIRouter(prefix="/api/license", tags=["license"])


class LicenseIn(BaseModel):
    enabled: bool
    message: str = ""


def _owner(user: User = Depends(current_user)) -> User:
    if APP_MODE != "server" or not lic.is_owner(user):
        raise HTTPException(404, "Topilmadi")
    return user


@router.get("")
def get_license(_=Depends(_owner)):
    from .sync import devices
    st = lic.server_state()
    devs = sorted(devices().items(), key=lambda x: x[1].get("last_seen", ""), reverse=True)
    return {**st, "default_message": lic.DEFAULT_MSG, "check_every": lic.CHECK_EVERY,
            "devices": [{"device_id": k, **v} for k, v in devs]}


@router.put("")
def set_license(data: LicenseIn, user: User = Depends(_owner)):
    return lic.server_set(data.enabled, data.message, user.full_name or user.username)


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
