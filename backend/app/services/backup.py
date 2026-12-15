"""Mahalliy baza (SQLite) zaxiralari: avtomatik kunlik, qo'lda, yangilanish oldidan; tiklash; tekshirish.

Hamma nusxalar sqlite backup API bilan olinadi: dastur ishlab turganda ham izchil (yarim yozilgan holat bo'lmaydi).
Tiklash ham backup API orqali — ishlayotgan baza faylini almashtirmasdan, uning ichiga yoziladi.
"""
import re
import shutil
import sqlite3
import threading
import time
from datetime import date, datetime
from pathlib import Path

from ..config import DATA_DIR, DATABASE_URL

BACKUP_DIR = DATA_DIR / "backups"
NEED_TABLES = {"users", "products", "sales", "customers"}
KEEP = {"meat": 30, "manual": 20, "before": 20}   # turi -> nechta saqlanadi
NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+\.db$")
_lock = threading.RLock()


def db_path() -> Path | None:
    if not DATABASE_URL.startswith("sqlite:///"):
        return None
    return Path(DATABASE_URL.replace("sqlite:///", "", 1))


def _stamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def _copy(src: Path, dst: Path):
    s, d = sqlite3.connect(src), sqlite3.connect(dst)
    try:
        s.backup(d)
        d.execute("PRAGMA journal_mode=DELETE")
    finally:
        d.close()
        s.close()


def _prune():
    for kind, keep in KEEP.items():
        files = sorted(BACKUP_DIR.glob(f"{kind}_*.db"), key=lambda p: p.stat().st_mtime)
        for old in files[:-keep]:
            old.unlink(missing_ok=True)


def make(kind: str = "manual", label: str = "") -> Path | None:
    """kind: meat (kunlik) | manual | before (yangilanish/tiklash oldidan)."""
    db = db_path()
    if not db or not db.exists():
        return None
    with _lock:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        if kind == "meat":
            target = BACKUP_DIR / f"meat_{date.today():%Y%m%d}.db"
            if target.exists():
                return target
        else:
            safe = re.sub(r"[^A-Za-z0-9.\-]", "", label)
            target = BACKUP_DIR / f"{kind}_{_stamp()}{'_' + safe if safe else ''}.db"
        tmp = target.with_suffix(".tmp")
        _copy(db, tmp)
        tmp.replace(target)
        _prune()
        return target


def listing() -> list[dict]:
    if not BACKUP_DIR.exists():
        return []
    kinds = {"meat": "Kunlik", "manual": "Qo'lda", "before": "Yangilanish/tiklash oldidan"}
    out = []
    for p in sorted(BACKUP_DIR.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "kind": kinds.get(p.name.split("_")[0], "Boshqa"),
                    "created": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds")})
    return out


def path_of(name: str) -> Path:
    if not NAME_RE.match(name):
        raise ValueError("Noto'g'ri nom")
    p = BACKUP_DIR / name
    if not p.exists():
        raise FileNotFoundError(name)
    return p


def validate(path: Path) -> dict:
    """Fayl bizning bazamiz va butunmi — tekshiradi."""
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Zaxira fayli buzilgan")
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not NEED_TABLES <= tables:
                raise ValueError("Bu Go'sht Sklad bazasi emas")
            if "app_meta" in tables:
                from ..version import SCHEMA_VERSION
                v = con.execute("SELECT value FROM app_meta WHERE key='schema_version'").fetchone()
                if v and int(v[0] or 0) > SCHEMA_VERSION:
                    raise ValueError("Bu zaxira dasturning yangiroq versiyasida olingan — avval dasturni yangilang")
            sales = con.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
            last = con.execute("SELECT MAX(created_at) FROM sales").fetchone()[0]
        finally:
            con.close()
    except sqlite3.DatabaseError:
        raise ValueError("Bu SQLite baza fayli emas")
    return {"sales": sales, "last_sale": last}


def restore_from(src: Path):
    """Zaxirani joriy bazaga yozadi. Oldin joriy holatning zaxirasi olinadi."""
    from ..db import engine
    validate(src)
    db = db_path()
    with _lock:
        make("before", "restore")
        engine.dispose()
        s, d = sqlite3.connect(src), sqlite3.connect(db, timeout=30)
        try:
            s.backup(d)
        finally:
            d.close()
            s.close()
        engine.dispose()
    from .migrate import upgrade
    upgrade(engine)   # eski versiyadagi zaxira bo'lsa — yetishmagan ustunlar qo'shiladi


def check_and_repair() -> str | None:
    """Dastur ochilishida: baza butunligini tekshiradi; buzilgan bo'lsa oxirgi butun zaxiradan tiklaydi.
    Xabar matnini qaytaradi (foydalanuvchiga ko'rsatish uchun) yoki None."""
    db = db_path()
    if not db or not db.exists():
        return None
    try:
        con = sqlite3.connect(db, timeout=30)
        try:
            ok = con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        finally:
            con.close()
    except sqlite3.DatabaseError:
        ok = False
    if ok:
        return None
    bad = db.with_name(f"buzilgan_{_stamp()}.db")
    for suf in ("", "-wal", "-shm"):
        f = Path(str(db) + suf)
        if f.exists():
            shutil.move(str(f), str(bad) + suf)
    for b in listing():
        p = BACKUP_DIR / b["name"]
        try:
            validate(p)
        except ValueError:
            continue
        _copy(p, db)
        return (f"Baza fayli buzilgan edi (chiroq o'chishi yoki disk xatosi).\n"
                f"Oxirgi butun zaxiradan tiklandi: {b['name']} ({b['created'].replace('T', ' ')}).\n"
                f"Buzilgan fayl saqlab qo'yildi: {bad.name}")
    return f"Baza fayli buzilgan va butun zaxira topilmadi. Buzilgan fayl: {bad.name}. Yangi baza ochiladi."


def start_daily():
    """Dastur kunlar davomida yopilmasa ham har kuni zaxira olinadi."""
    def loop():
        while True:
            try:
                make("meat")
            except Exception:
                pass
            time.sleep(1800)
    threading.Thread(target=loop, name="backup", daemon=True).start()
