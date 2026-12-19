import json

from sqlalchemy.orm import Session

from ..models import Setting

DEFAULTS: dict = {
    "ceo_tg": "",          # CEO Telegram ID(lar)i — faqat botda egasi (6394467123) o'rnatadi
    "shop_name": "GO'SHT DO'KONI",
    "shop_address": "",
    "shop_phone": "",
    "receipt_footer": "Xaridingiz uchun rahmat!",
    "receipt_paper_mm": 80,      # 58 yoki 80
    "label_width_mm": 58,
    "label_height_mm": 40,
    "label_gap_mm": 2,
    "label_density": 8,          # TSPL quyuqlik 0..15
    "weight_prefix": "22",       # tarozi shtrix-kodi prefiksi (20..29)
    "scale_auto_product": False, # tarozi yorlig'idagi PLU bo'yicha mahsulotni avtomatik topish (o'chiq: faqat kilo olinadi)
    "allow_negative_stock": False,
    "person_debt": False,        # oddiy xaridorga qarzga berish mumkinmi (firmaga — har doim)
    "bot_pw_admin": "",          # bot parollari (xesh): egasi / sklad / do'kon
    "bot_pw_sklad": "",
    "bot_pw_shop": "",
    "currency": "so'm",
    "bot_notify_sales": True,    # har bir sotuv va xarajatni egasining Telegramiga yuborish
    "bot_notify_extra": "",      # qo'shimcha qabul qiluvchilar: Telegram ID'lar (vergul bilan), masalan sherik
}


def get_all(db: Session) -> dict:
    data = dict(DEFAULTS)
    for row in db.query(Setting).all():
        try:
            data[row.key] = json.loads(row.value)
        except ValueError:
            data[row.key] = row.value
    return data


BOT_PW = ("bot_pw_admin", "bot_pw_sklad", "bot_pw_shop")


def public(data: dict) -> dict:
    """Parol xeshlari tashqariga chiqmaydi — faqat o'rnatilganmi yoki yo'q."""
    out = {k: v for k, v in data.items() if k not in BOT_PW}
    for k in BOT_PW:
        out[k + "_set"] = bool(data.get(k))
    return out


def save(db: Session, values: dict) -> dict:
    for key, val in values.items():
        if key not in DEFAULTS:
            continue
        row = db.get(Setting, key)
        if row is None:
            row = Setting(key=key)
            db.add(row)
        row.value = json.dumps(val, ensure_ascii=False)
    db.commit()
    return get_all(db)
