"""Termo-printerlar uchun matnni ASCII'ga keltirish (o'zbek kirill → lotin)."""
from decimal import Decimal

_CYR = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "yo", "ж": "j", "з": "z",
    "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "'", "ы": "i", "ь": "", "э": "e", "ю": "yu", "я": "ya", "ў": "o'", "қ": "q", "ғ": "g'",
    "ҳ": "h",
}
_PUNCT = {"ʻ": "'", "ʼ": "'", "‘": "'", "’": "'", "`": "'", "«": '"', "»": '"', "“": '"',
          "”": '"', "—": "-", "–": "-", "№": "N", "×": "x"}


def ascii_text(s: str) -> str:
    out = []
    for ch in str(s or ""):
        low = ch.lower()
        if ch in _PUNCT:
            out.append(_PUNCT[ch])
        elif low in _CYR:
            t = _CYR[low]
            out.append(t.capitalize() if ch != low and t else t)
        elif ord(ch) < 128:
            out.append(ch)
        else:
            out.append("?")
    return "".join(out)


def money(v: int) -> str:
    return f"{int(v):,}".replace(",", " ")


def qty_text(q, unit: str) -> str:
    q = Decimal(q)
    if unit == "kg":
        if q < 1:
            return f"{int(q * 1000)} g"
        return f"{q.quantize(Decimal('0.001')).normalize():f} kg".replace(".", ",")
    return f"{int(q)} dona"
