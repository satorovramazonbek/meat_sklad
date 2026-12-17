"""Printer buyruqlari: chek (ESC/POS) va yorliq (TSPL — XPrinter, Gprinter, TSC).

Server baytlarni tayyorlaydi; ularni printerga desktop ilova (exe) to'g'ridan-to'g'ri
(RAW rejimda) uzatadi. Ikkala printer bir vaqtda ishlashi mumkin.
"""
from datetime import datetime
from decimal import Decimal

from .barcode import make_weight_code
from .text import ascii_text, money, qty_text

ESC, GS = b"\x1b", b"\x1d"


class Receipt:
    def __init__(self, width_chars: int):
        self.w = width_chars
        self.buf = bytearray(ESC + b"@" + ESC + b"t\x00")

    def raw(self, b: bytes):
        self.buf += b

    def line(self, text: str = "", align: str = "left", bold=False, big=False):
        self.buf += ESC + b"a" + {"left": b"\x00", "center": b"\x01", "right": b"\x02"}[align]
        if bold:
            self.buf += ESC + b"E\x01"
        if big:
            self.buf += GS + b"!\x11"
        self.buf += ascii_text(text).encode("ascii", "replace") + b"\n"
        if big:
            self.buf += GS + b"!\x00"
        if bold:
            self.buf += ESC + b"E\x00"

    def pair(self, left: str, right: str, bold=False):
        left, right = ascii_text(left), ascii_text(right)
        space = self.w - len(right)
        if len(left) > space - 1:
            self.line(left, bold=bold)
            left = ""
        self.line(left + " " * (self.w - len(left) - len(right)) + right, bold=bold)

    def sep(self, ch="-"):
        self.line(ch * self.w)

    def finish(self) -> bytes:
        self.buf += b"\n\n\n" + GS + b"V\x42\x00"  # qisman kesish
        return bytes(self.buf)


def receipt_bytes(sale, settings: dict, customer_debt: int | None = None) -> bytes:
    width = 32 if int(settings.get("receipt_paper_mm", 80)) <= 58 else 48
    cur = settings.get("currency", "so'm")
    r = Receipt(width)
    r.line(settings.get("shop_name", ""), "center", bold=True, big=True)
    for key in ("shop_address", "shop_phone"):
        if settings.get(key):
            r.line(settings[key], "center")
    r.sep("=")
    r.pair(f"Chek N {sale.id}", sale.created_at.strftime("%d.%m.%Y %H:%M"))
    if sale.user:
        r.pair("Sotuvchi:", sale.user.full_name or sale.user.username)
    if sale.customer:
        r.pair("Xaridor:", sale.customer.name)
    if sale.status == "void":
        r.line("*** BEKOR QILINGAN ***", "center", bold=True)
    r.sep()
    for it in sale.items:
        r.line(it.name, bold=True)
        unit = "kg" if it.unit == "kg" else "dona"
        r.pair(f"  {qty_text(it.qty, it.unit)} x {money(it.price)}/{unit}", money(it.total))
    r.sep()
    if sale.discount:
        r.pair("Jami:", money(sale.subtotal))
        r.pair("Chegirma:", "-" + money(sale.discount))
    r.pair("TO'LOV:", f"{money(sale.total)} {cur}", bold=True)
    if sale.paid_cash:
        r.pair("  Naqd:", money(sale.paid_cash))
    if sale.paid_card:
        r.pair("  Karta:", money(sale.paid_card))
    if sale.paid_transfer:
        r.pair("  O'tkazma:", money(sale.paid_transfer))
    if sale.paid_other:
        r.pair("  Boshqa:", money(sale.paid_other))
    if sale.debt:
        r.pair("  Qarzga:", money(sale.debt), bold=True)
    if sale.customer and customer_debt is not None:
        r.sep()
        r.pair("Umumiy qarzingiz:", f"{money(customer_debt)} {cur}", bold=True)
    r.sep("=")
    if settings.get("receipt_footer"):
        r.line(settings["receipt_footer"], "center")
    return r.finish()


def _mm(v: float) -> int:  # 203 dpi: 8 nuqta = 1 mm
    return int(round(v * 8))


# TSPL ichki shriftlari: nom -> belgi kengligi (nuqta)
_FONT_W = {"1": 8, "2": 12, "3": 16, "4": 24, "5": 32}


def _text(x_center: int | None, x: int, y: int, font: str, text: str, width: int, right=False) -> str:
    text = ascii_text(text).replace('"', "'")
    tw = _FONT_W[font] * len(text)
    if x_center is not None:
        x = max(0, x_center - tw // 2)
    elif right:
        x = max(0, width - x - tw)
    return f'TEXT {x},{y},"{font}",0,1,1,"{text}"'


def _fit(text: str, font: str, width: int) -> str:
    return ascii_text(text)[: max(1, (width - 8) // _FONT_W[font])]


def label_bytes(product, qty: Decimal, settings: dict, copies: int = 1,
                packed_at: datetime | None = None) -> tuple[bytes, str]:
    """Yorliq: do'kon, tovar nomi, og'irlik, 1 kg narxi, summa, EAN-13 tarozi kodi, sana."""
    w = float(settings.get("label_width_mm", 58))
    h = float(settings.get("label_height_mm", 40))
    gap = float(settings.get("label_gap_mm", 2))
    density = int(settings.get("label_density", 8))
    code = make_weight_code(str(settings.get("weight_prefix", "22")), product.plu, product.unit, qty)
    total = int((Decimal(product.price) * Decimal(qty)).quantize(Decimal(1)))
    when = (packed_at or datetime.now()).strftime("%d.%m.%Y %H:%M")
    unit = "kg" if product.unit == "kg" else "dona"
    W, H = _mm(w), _mm(h)
    cx = W // 2
    small = w < 50
    f_name, f_sum = ("2", "3") if small else ("3", "4")
    cmds = [f"SIZE {w:g} mm,{h:g} mm", f"GAP {gap:g} mm,0 mm", "DIRECTION 1,0", "REFERENCE 0,0",
            "SPEED 3", f"DENSITY {density}", "SET TEAR ON", "CLS"]
    y = 6
    shop = settings.get("shop_name", "")
    if shop and not small:
        cmds.append(_text(cx, 0, y, "1", _fit(shop, "1", W), W))
        y += 18
    cmds.append(_text(cx, 0, y, f_name, _fit(product.name, f_name, W), W))
    y += 28 if not small else 24
    cmds.append(_text(None, 10, y, "2", qty_text(qty, product.unit), W))
    cmds.append(_text(None, 10, y, "2", f"{money(product.price)}/{unit}", W, right=True))
    y += 24
    cmds.append(_text(cx, 0, y, f_sum, f"{money(total)} so'm", W))
    y += 34 if not small else 28
    narrow = 2 if 113 * 2 <= W - 8 else 1
    bar_w = 113 * narrow  # EAN-13: 95 modul + chekka raqamlar
    bar_h = max(H - y - 52, 32)
    cmds.append(f'BARCODE {max((W - bar_w) // 2, 4)},{y},"EAN13",{bar_h},1,0,{narrow},{narrow * 2},"{code[:12]}"')
    cmds.append(_text(cx, 0, H - 16, "1", when, W))
    cmds.append(f"PRINT 1,{max(1, int(copies))}")
    return ("\r\n".join(cmds) + "\r\n").encode("ascii", "replace"), code
