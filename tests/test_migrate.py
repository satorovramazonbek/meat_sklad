"""Yangi versiya eski bazani ma'lumot yo'qotmasdan ochishini tekshiradi.

    .venv/bin/python tests/test_migrate.py

Har safar models.py o'zgartirilganda ishga tushiring.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

D = Path(tempfile.mkdtemp(prefix="gosht_mig_"))
os.environ.update(APP_MODE="local", DATA_DIR=str(D), DATABASE_URL=f"sqlite:///{D}/meat.db")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.services import backup  # noqa: E402
from app.services.migrate import NewerDatabase, upgrade  # noqa: E402

TABLES = ("users", "products", "sales", "sale_items", "customers", "debt_payments", "stock_moves", "settings")


def counts():
    c = sqlite3.connect(D / "meat.db")
    try:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}, \
            c.execute("SELECT SUM(total), SUM(debt), SUM(paid_cash) FROM sales").fetchone()
    finally:
        c.close()


with TestClient(app) as cl:
    assert cl.post("/api/setup", json={"username": "admin", "password": "admin", "demo": True}).status_code == 200
before = counts()
assert before[0]["sales"] > 0

# "eski versiya" holati: meta jadvali yo'q va har bir jadvaldan bittadan ustun yo'q
engine.dispose()
c = sqlite3.connect(D / "meat.db")
c.execute("DROP TABLE app_meta")
for t, col in (("customers", "note"), ("products", "min_stock"), ("users", "theme")):
    c.execute(f"ALTER TABLE {t} DROP COLUMN {col}")
c.commit()
c.close()

done = upgrade(engine, backup=lambda: backup.make("before", "test"))
assert any(x.startswith("zaxira:") for x in done), done
assert sum(x.startswith("ustun:") for x in done) == 3, done
assert counts() == before, "ma'lumot o'zgardi!"
assert upgrade(engine) == [], "ikkinchi marta hech narsa qilinmasligi kerak"

# yangi versiya bilan API to'liq ishlaydi
with TestClient(app) as cl:
    tok = cl.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["token"]
    h = {"Authorization": "Bearer " + tok}
    assert cl.get("/api/customers", headers=h).status_code == 200
    assert cl.get("/api/reports/dashboard", headers=h).status_code == 200
    assert cl.get("/api/backup", headers=h).json()["items"]

# yangiroq versiyadagi bazani eski dastur ochmaydi
c = sqlite3.connect(D / "meat.db")
c.execute("UPDATE app_meta SET value='999' WHERE key='schema_version'")
c.commit()
c.close()
try:
    upgrade(engine)
    raise AssertionError("yangiroq baza ochilmasligi kerak edi")
except NewerDatabase:
    pass

print(f"OK: migratsiya ma'lumot yo'qotmadi ({before[0]['sales']} sotuv, {before[0]['sale_items']} qator)")
