"""Kompyuter <-> server ikki tomonlama sinxronlash yadrosi.

Har bir sinxron yozuvda: uid (umumiy noyob ID), rev (shu bazadagi o'zgarish raqami), updated_at.
  * Yangi yoki o'zgargan yozuv avtomatik yangi rev oladi (before_flush).
  * Eksport: rev > N bo'lgan yozuvlar; tashqi kalitlar uid orqali yuboriladi.
  * Import: uid bo'yicha topiladi; mavjud bo'lsa — updated_at yangiroq bo'lsa yangilanadi (oxirgi o'zgarish yutadi).
    Sotuv/harakat/to'lovlar faqat qo'shiladi -> hech biri yo'qolmaydi.
  * Qoldiq (stock, wh_stock) sinxron qilinmaydi — har ikki tomonda harakatlardan qayta hisoblanadi.
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.orm import Session

from ..models import (Category, Customer, DebtPayment, Event, Expense, Product, Production, ReturnItem, Sale,
                      SaleItem, SaleReturn, Setting, StockMove, Tombstone, User, new_uid)

ORDER = [User, Category, Customer, Product, Setting, Sale, SaleItem, SaleReturn, ReturnItem, StockMove, DebtPayment,
         Expense, Production, Event]
BY_TABLE = {m.__tablename__: m for m in ORDER}
SKIP_COLS = {"id", "rev"}
DERIVED = {Product: {"stock", "wh_stock"},
           Event: {"tg_at", "tg_tries", "tg_error"}}   # Telegram holati — har bazada o'ziniki          # sinxron qilinmaydi va "o'zgarish" hisoblanmaydi
NATURAL = {User: "username", Category: "name"}      # ikki tomonda alohida yaratilsa — bitta deb olinadi


# ---------------- rev hisoblagich ----------------
def next_rev(conn) -> int:
    r = conn.execute(text("UPDATE app_meta SET value = CAST(CAST(value AS INTEGER) + 1 AS VARCHAR(20)) "
                          "WHERE key = 'rev'"))
    if not r.rowcount:
        top = 0
        for m in ORDER:
            top = max(top, conn.execute(select(func.coalesce(func.max(m.rev), 0))).scalar() or 0)
        conn.execute(text("INSERT INTO app_meta(key, value) VALUES ('rev', :v)"), {"v": str(top + 1)})
        return top + 1
    return int(conn.execute(text("SELECT value FROM app_meta WHERE key = 'rev'")).scalar())


def current_rev(conn) -> int:
    v = conn.execute(text("SELECT value FROM app_meta WHERE key = 'rev'")).scalar()
    return int(v or 0)


def _real_change(obj) -> bool:
    ignore = DERIVED.get(type(obj), set())
    for a in inspect(obj).attrs:
        if a.key not in ignore and a.history.has_changes():
            return True
    return False


@event.listens_for(Session, "before_flush")
def _stamp(session: Session, _ctx, _inst):
    synced = tuple(ORDER)
    new = [o for o in session.new if isinstance(o, synced)]
    dirty = [o for o in session.dirty if isinstance(o, synced) and session.is_modified(o) and _real_change(o)]
    gone = [o for o in session.deleted if isinstance(o, synced) and getattr(o, "uid", None)]
    if not (new or dirty or gone):
        return
    info = session.info
    rev = None if info.get("no_rev") else next_rev(session.connection())
    now = datetime.now()
    for o in new + dirty:
        if rev is not None:
            o.rev = rev
        if not info.get("keep_ts") or getattr(o, "updated_at", None) is None:
            o.updated_at = now
    if rev is not None:
        for o in gone:
            session.add(Tombstone(uid=o.uid, tbl=o.__tablename__, rev=rev))


# ---------------- qoldiqni harakatlardan hisoblash ----------------
def recompute_stock(db: Session, product_ids=None):
    q = select(StockMove.product_id, StockMove.location, func.coalesce(func.sum(StockMove.qty), 0)) \
        .group_by(StockMove.product_id, StockMove.location)
    if product_ids is not None:
        product_ids = list(product_ids)
        if not product_ids:
            return
        q = q.where(StockMove.product_id.in_(product_ids))
    sums: dict[int, dict[str, Decimal]] = {}
    for pid, loc, s in db.execute(q):
        sums.setdefault(pid, {})[loc or "shop"] = Decimal(str(s)).quantize(Decimal("0.001"))
    prods = db.scalars(select(Product).where(Product.id.in_(product_ids))) if product_ids is not None \
        else db.scalars(select(Product))
    for p in prods:
        s = sums.get(p.id, {})
        p.stock = s.get("shop", Decimal(0))
        p.wh_stock = s.get("sklad", Decimal(0))


# ---------------- eksport ----------------
def _fk_targets(model):
    out = {}
    for c in model.__table__.columns:
        for fk in c.foreign_keys:
            out[c.name] = BY_TABLE.get(fk.column.table.name)
    return out


def _val(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def export(db: Session, since: int, upto: int | None = None) -> dict:
    conn = db.connection()
    upto = current_rev(conn) if upto is None else upto
    tables = {}
    for m in ORDER:
        rows = list(db.scalars(select(m).where(m.rev > since, m.rev <= upto).order_by(m.rev)))
        if not rows:
            continue
        fks = _fk_targets(m)
        uidmap = {}
        for col, target in fks.items():
            ids = {getattr(r, col) for r in rows if getattr(r, col) is not None}
            if ids and target is not None:
                uidmap[col] = dict(db.execute(select(target.id, target.uid).where(target.id.in_(ids))).all())
        skip = SKIP_COLS | DERIVED.get(m, set())
        out = []
        for r in rows:
            d = {}
            for c in m.__table__.columns:
                if c.name in skip and m is not Setting:
                    continue
                if c.name == "rev":
                    continue
                v = getattr(r, c.name)
                if c.name in fks:
                    d[c.name[:-3] + "__uid"] = uidmap.get(c.name, {}).get(v) if v is not None else None
                else:
                    d[c.name] = _val(v)
            out.append(d)
        tables[m.__tablename__] = out
    tombs = [{"uid": t.uid, "tbl": t.tbl} for t in
             db.scalars(select(Tombstone).where(Tombstone.rev > since, Tombstone.rev <= upto))]
    return {"tables": tables, "tombstones": tombs, "rev": upto}


# ---------------- import ----------------
def _parse(col, v):
    if v is None:
        return None
    t = col.type.python_type if hasattr(col.type, "python_type") else None
    try:
        if t is datetime:
            return datetime.fromisoformat(v)
        if t is Decimal:
            return Decimal(str(v))
        if t is bool:
            return bool(v)
        if t is int:
            return int(v)
    except (NotImplementedError, ValueError, TypeError):
        pass
    return v


def _free_plu(db: Session) -> int:
    return (db.scalar(select(func.max(Product.plu))) or 0) + 1


def apply(db: Session, payload: dict, *, local: bool) -> dict:
    from ..db import WRITE_LOCK
    with WRITE_LOCK:   # sinxron qoldiqni qayta hisoblaydi — shu paytda sotuv/kirim kutib turadi
        return _apply(db, payload, local=local)


def _apply(db: Session, payload: dict, *, local: bool) -> dict:
    """payload'ni bazaga yozadi. local=True — kompyuter serverdan olganini yozmoqda (qayta yubormaslik uchun rev o'zgarmaydi)."""
    db.info["keep_ts"] = True
    if local:
        db.info["no_rev"] = True
    stats = {"added": 0, "updated": 0, "skipped": 0, "deleted": 0, "merged": 0, "conflicts": []}
    alias: dict[tuple[str, str], int] = {}        # (jadval, kelgan uid) -> mahalliy id
    touched: set[int] = set()
    try:
        tables = payload.get("tables", {})
        for m in ORDER:
            rows = tables.get(m.__tablename__) or []
            fks = _fk_targets(m)
            cols = {c.name: c for c in m.__table__.columns}

            def resolve(col, uid):
                target = fks[col]
                if uid is None or target is None:
                    return None
                key = (target.__tablename__, uid)
                if key in alias:
                    return alias[key]
                rid = db.scalar(select(target.id).where(target.uid == uid))
                if rid is not None:
                    alias[key] = rid
                return rid

            for row in rows:
                if m is Setting:
                    obj = db.get(Setting, row["key"])
                    inc_ts = _parse(cols["updated_at"], row.get("updated_at"))
                    if obj and obj.updated_at and inc_ts and obj.updated_at >= inc_ts:
                        stats["skipped"] += 1
                        continue
                    if not obj:
                        obj = Setting(key=row["key"])
                        db.add(obj)
                    obj.value, obj.updated_at = row.get("value", ""), inc_ts or datetime.now()
                    stats["updated"] += 1
                    continue

                uid = row["uid"]
                obj = db.scalar(select(m).where(m.uid == uid))
                if obj is None and m in NATURAL:
                    nat = NATURAL[m]
                    obj = db.scalar(select(m).where(getattr(m, nat) == row.get(nat)))
                    if obj is not None:
                        if local:
                            obj.uid = uid          # kompyuter serverning uid'ini qabul qiladi
                        alias[(m.__tablename__, uid)] = obj.id
                        stats["merged"] += 1
                if obj is None and m is Product:
                    same = db.scalar(select(Product).where(Product.plu == row.get("plu"), Product.name == row.get("name")))
                    if same is not None:
                        if local:
                            same.uid = uid
                        alias[(m.__tablename__, uid)] = same.id
                        stats["merged"] += 1
                        obj = same

                inc_ts = _parse(cols["updated_at"], row.get("updated_at"))
                if obj is not None and obj.updated_at and inc_ts and obj.updated_at >= inc_ts:
                    stats["skipped"] += 1
                    continue

                values = {}
                missing_required = False
                for name, col in cols.items():
                    if name in ("id", "rev") or name in DERIVED.get(m, set()):
                        continue
                    if name in fks:
                        uid_v = row.get(name[:-3] + "__uid")
                        rid = resolve(name, uid_v)
                        if rid is None and uid_v is not None and not col.nullable:
                            missing_required = True
                        if rid is None and not col.nullable:
                            missing_required = True
                        values[name] = rid
                    elif name in row:
                        values[name] = _parse(col, row[name])
                if missing_required:
                    stats["skipped"] += 1
                    stats["conflicts"].append(f"{m.__tablename__} {uid}: bog'langan yozuv topilmadi")
                    continue
                if obj is not None and m in NATURAL and not local:
                    values.pop("uid", None)    # serverda mavjud uid saqlanadi (kompyuter keyin moslashadi)

                # --- noyob maydonlar to'qnashuvi ---
                self_id = obj.id if obj is not None else -1
                if m is Product:
                    other = db.scalar(select(Product).where(Product.plu == values.get("plu"), Product.id != self_id))
                    if other is not None:
                        if local:
                            # serverdagisi to'g'ri: mahalliy boshqa tovarga yangi PLU, u keyingi safar serverga boradi
                            other.plu = _free_plu(db)
                            other.rev = next_rev(db.connection())
                            other.updated_at = datetime.now()
                            db.flush()
                        else:
                            values["plu"] = _free_plu(db)
                        stats["conflicts"].append(f"PLU {row.get('plu')}: «{row.get('name')}» / «{other.name}»")
                    bc = values.get("barcode")
                    if bc and db.scalar(select(Product.id).where(Product.barcode == bc, Product.id != self_id)):
                        values["barcode"] = None
                        stats["merged"] += 1
                if m is User and values.get("telegram_id"):
                    for o in db.scalars(select(User).where(User.telegram_id == values["telegram_id"], User.id != self_id)):
                        o.telegram_id = None
                    db.flush()

                if obj is None:
                    obj = m(**{k: v for k, v in values.items()})
                    db.add(obj)
                    stats["added"] += 1
                else:
                    for k, v in values.items():
                        setattr(obj, k, v)
                    stats["updated"] += 1
                db.flush()
                alias[(m.__tablename__, uid)] = obj.id
                if m is StockMove:
                    touched.add(obj.product_id)
                elif m is Product:
                    touched.add(obj.id)

        for t in payload.get("tombstones") or []:
            m = BY_TABLE.get(t.get("tbl"))
            if m is None:
                continue
            obj = db.scalar(select(m).where(m.uid == t["uid"]))
            if obj is not None:
                if m is StockMove:
                    touched.add(obj.product_id)
                db.delete(obj)
                stats["deleted"] += 1
        db.flush()
        recompute_stock(db, touched)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.info.pop("keep_ts", None)
        db.info.pop("no_rev", None)
    return stats


# ---- server: kompyuter oxirgi marta qachon ulangan (Telegram'da ko'rsatish uchun) ----
def mark_seen(db):
    from datetime import datetime
    now = datetime.now().isoformat(timespec="seconds")
    conn = db.connection()
    if conn.execute(text("UPDATE app_meta SET value=:v WHERE key='pc_seen'"), {"v": now}).rowcount == 0:
        conn.execute(text("INSERT INTO app_meta(key, value) VALUES('pc_seen', :v)"), {"v": now})
    db.commit()


def last_seen(db):
    return db.execute(text("SELECT value FROM app_meta WHERE key='pc_seen'")).scalar()
