from contextlib import contextmanager

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import APP_MODE, DATABASE_URL

_is_sqlite = DATABASE_URL.startswith("sqlite")
if _is_sqlite:
    from pathlib import Path
    Path(DATABASE_URL.replace("sqlite:///", "")).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False} if _is_sqlite else {},
)

if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        # chiroq o'chsa ham tasdiqlangan sotuv yo'qolmasin: har tranzaksiya diskka to'liq yoziladi
        cur.execute("PRAGMA synchronous=FULL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.close()

# Qoldiqni o'zgartiradigan amallar (sotuv, kirim, tayyorlash, sinxron ...) navbat bilan bajariladi:
# qoldiq Python'da hisoblanib yoziladi — ikki so'rov bir vaqtda o'qisa, biri ikkinchisini bosib ketardi.
# Server ham, kompyuter ham bitta jarayon (workers=1), shuning uchun jarayon ichidagi qulf yetarli.
import threading as _threading
WRITE_LOCK = _threading.RLock()


def locked(fn):
    """Endpoint tanasi WRITE_LOCK ichida (FastAPI imzoni __wrapped__ orqali o'qiydi)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*a, **k):
        with WRITE_LOCK:
            return fn(*a, **k)
    return wrapper

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def session_scope():
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
