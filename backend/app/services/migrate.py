"""Bazani dasturning yangi versiyasiga moslash (ma'lumot yo'qotmasdan).

Qoidalar:
  * Hech narsa o'chirilmaydi va qayta yaratilmaydi: yangi jadval -> yaratiladi, yangi ustun -> qo'shiladi.
  * O'zgarish bo'lishidan oldin (SQLite'da) bazaning to'liq zaxirasi olinadi.
  * Ma'lumotni o'zgartirish kerak bo'lsa — MIGRATIONS ro'yxatiga raqamlangan qadam qo'shiladi
    va version.SCHEMA_VERSION oshiriladi. Har bir qadam bir marta bajariladi.
  * Baza yangiroq dasturda ochilgan bo'lsa (sxema raqami kattaroq) — eski dastur uni ochmaydi.
"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Integer, Numeric, inspect, text
from sqlalchemy.engine import Engine

from ..version import SCHEMA_VERSION, VERSION


class NewerDatabase(RuntimeError):
    pass


# (raqam, tavsif, funksiya(conn)) — kelajakdagi ma'lumot migratsiyalari shu yerga.
# Misol: (2, "Mijozlarga turkum", lambda c: c.execute(text("UPDATE customers SET kind='hamkor'"))),
def _m2_sync(conn):
    """Ikki tomonlama sinxron va sklad: uid, rev, chek raqami, qoldiqni harakatlar bilan tenglash."""
    from uuid import uuid4
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    for t in ("users", "categories", "products", "stock_moves", "customers", "sales", "sale_items", "debt_payments"):
        ids = [r[0] for r in conn.execute(text(f"SELECT id FROM {t} WHERE uid IS NULL OR uid = ''"))]
        for i in ids:
            conn.execute(text(f"UPDATE {t} SET uid = :u WHERE id = :i"), {"u": uuid4().hex, "i": i})
        conn.execute(text(f"UPDATE {t} SET rev = 1"))
        conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS ix_{t}_uid ON {t} (uid)"))
        conn.execute(text(f"CREATE INDEX IF NOT EXISTS ix_{t}_rev ON {t} (rev)"))
    conn.execute(text("UPDATE settings SET rev = 1"))
    conn.execute(text("CREATE INDEX IF NOT EXISTS ix_settings_rev ON settings (rev)"))
    conn.execute(text("UPDATE sales SET no = CAST(id AS VARCHAR(20)) WHERE no IS NULL OR no = ''"))
    conn.execute(text("UPDATE sales SET location = 'shop' WHERE location IS NULL OR location = ''"))
    conn.execute(text("UPDATE stock_moves SET location = 'shop' WHERE location IS NULL OR location = ''"))
    # qoldiq endi harakatlardan hisoblanadi: tarixdagi farq bitta tuzatish yozuvi bilan tenglanadi
    sums = {r[0]: float(r[1] or 0) for r in conn.execute(text(
        "SELECT product_id, SUM(qty) FROM stock_moves WHERE location = 'shop' GROUP BY product_id"))}
    for pid, stock, cost in conn.execute(text("SELECT id, stock, cost_price FROM products")).all():
        diff = round(float(stock or 0) - sums.get(pid, 0.0), 3)
        if abs(diff) >= 0.0005:
            conn.execute(text(
                "INSERT INTO stock_moves (uid, rev, updated_at, product_id, kind, location, ref, qty, cost_price,"
                " supplier, note, created_at) VALUES (:u, 1, :n, :p, 'adjust', 'shop', '', :q, :c, '',"
                " 'Yangi versiyaga o''tishda qoldiqni tenglash', :n)"),
                {"u": uuid4().hex, "n": now, "p": pid, "q": diff, "c": cost or 0})
    conn.execute(text("UPDATE products SET wh_stock = 0 WHERE wh_stock IS NULL"))
    _meta_set(conn, "rev", 1)


def _m3_no_keeper(conn):
    """Omborchi («kirim») roli olib tashlandi: kirimni administrator qiladi. Bunday xodimlar o'chiriladi (yozuvlari qoladi)."""
    conn.execute(text("UPDATE users SET is_active = 0 WHERE role = 'keeper'"))


MIGRATIONS: list[tuple[int, str, callable]] = [
    (2, "Sinxron (uid/rev), sklad qoldig'i, chek raqami", _m2_sync),
    (3, "Omborchi roli olib tashlandi", _m3_no_keeper),
]


def _meta_get(conn, key):
    return conn.execute(text("SELECT value FROM app_meta WHERE key=:k"), {"k": key}).scalar()


def _meta_set(conn, key, value):
    conn.execute(text("DELETE FROM app_meta WHERE key=:k"), {"k": key})
    conn.execute(text("INSERT INTO app_meta(key, value) VALUES (:k, :v)"), {"k": key, "v": str(value)})


def _default_sql(col, dialect) -> str:
    """Yangi ustun uchun DEFAULT qiymati (eski qatorlar shu bilan to'ldiriladi)."""
    d = col.default.arg if col.default is not None and not callable(col.default.arg) else None
    if col.server_default is not None:
        return f" DEFAULT {col.server_default.arg}"
    if d is None:
        if col.nullable:
            return ""
        t = col.type
        if isinstance(t, Boolean):
            d = False
        elif isinstance(t, (Integer, BigInteger, Numeric)):
            d = 0
        elif isinstance(t, DateTime):
            d = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        else:
            d = ""
    if isinstance(d, bool):
        return f" DEFAULT {'1' if d else '0'}" if dialect == "sqlite" else f" DEFAULT {'TRUE' if d else 'FALSE'}"
    if isinstance(d, (int, float)):
        return f" DEFAULT {d}"
    return " DEFAULT '" + str(d).replace("'", "''") + "'"


def pending(engine: Engine) -> bool:
    """Bazada yetishmagan jadval/ustun yoki bajarilmagan migratsiya bormi."""
    from ..db import Base
    insp = inspect(engine)
    tables = set(insp.get_table_names())
    if not tables:
        return False   # yangi bo'sh baza — oddiy yaratiladi
    for t in Base.metadata.sorted_tables:
        if t.name not in tables:
            return True
        have = {c["name"] for c in insp.get_columns(t.name)}
        if any(c.name not in have for c in t.columns):
            return True
    if "app_meta" in tables:
        with engine.connect() as c:
            v = _meta_get(c, "schema_version")
        return int(v or 0) < SCHEMA_VERSION
    return True


def stored_schema(engine: Engine) -> int:
    insp = inspect(engine)
    if "app_meta" not in insp.get_table_names():
        return 0
    with engine.connect() as c:
        return int(_meta_get(c, "schema_version") or 0)


def upgrade(engine: Engine, backup=None) -> list[str]:
    """Bazani joriy versiyaga moslaydi. Qilingan ishlar ro'yxatini qaytaradi."""
    from .. import models  # noqa: F401  — barcha jadvallar ro'yxatga olinsin
    from ..db import Base
    done = []
    if stored_schema(engine) > SCHEMA_VERSION:
        raise NewerDatabase("Bu baza dasturning yangiroq versiyasida ochilgan. "
                            "Eski dastur uni buzmasligi uchun ishga tushmadi — eng oxirgi versiyani o'rnating.")
    need_backup = pending(engine)
    if not need_backup and "app_meta" in inspect(engine).get_table_names():
        with engine.connect() as c:
            need_backup = (_meta_get(c, "app_version") or VERSION) != VERSION   # versiya almashdi
    if need_backup and backup:
        p = backup()
        if p:
            done.append(f"zaxira: {p.name}")
    Base.metadata.create_all(engine)   # yangi jadvallar (mavjudlariga tegmaydi)
    insp = inspect(engine)
    dialect = engine.dialect.name
    with engine.begin() as conn:
        for t in Base.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(t.name)}
            for col in t.columns:
                if col.name in have:
                    continue
                ddl = f'ALTER TABLE {t.name} ADD COLUMN {col.name} {col.type.compile(dialect=engine.dialect)}'
                ddl += _default_sql(col, dialect)
                conn.execute(text(ddl))
                done.append(f"ustun: {t.name}.{col.name}")
        cur = int(_meta_get(conn, "schema_version") or 0)
        for num, title, fn in sorted(MIGRATIONS, key=lambda m: m[0]):
            if num > cur:
                fn(conn)
                done.append(f"migratsiya {num}: {title}")
        _meta_set(conn, "schema_version", SCHEMA_VERSION)
        _meta_set(conn, "app_version", VERSION)
        if not _meta_get(conn, "created_version"):
            _meta_set(conn, "created_version", VERSION)
    return done
