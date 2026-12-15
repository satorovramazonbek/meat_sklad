"""EAN-13 tarozi shtrix-kodi: PP LLLLL WWWWW C

PP    — prefiks (20..29, sozlamalarda; standart 22)
LLLLL — tovar PLU kodi
WWWWW — kg tovarda gramm, dona tovarda dona soni
C     — nazorat raqami
"""
from decimal import Decimal


def ean13_check(digits12: str) -> str:
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(digits12))
    return str((10 - s % 10) % 10)


def make_weight_code(prefix: str, plu: int, unit: str, qty: Decimal) -> str:
    value = int((Decimal(qty) * 1000).quantize(Decimal(1))) if unit == "kg" else int(qty)
    if not 0 < value <= 99999:
        raise ValueError("Miqdor yorliq uchun juda katta (kg: 99.999 gacha, dona: 99999 gacha)")
    body = f"{prefix[:2]:0>2}{plu:05d}{value:05d}"
    return body + ean13_check(body)


def parse_weight_code(code: str, prefix: str) -> tuple[int, int] | None:
    """Kod tarozi yorlig'i bo'lsa (plu, qiymat) qaytaradi."""
    code = code.strip()
    if len(code) != 13 or not code.isdigit() or not code.startswith(prefix[:2]):
        return None
    if ean13_check(code[:12]) != code[12]:
        return None
    return int(code[2:7]), int(code[7:12])
