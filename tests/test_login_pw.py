"""Faqat parol bilan kirish.  python tests/test_login_pw.py"""
import os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/t.db"
os.environ.setdefault("SECRET_KEY", "test-secret")
from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


def run():
    with TestClient(app) as c:
        tok = c.post("/api/setup", json={"username": "admin", "password": "ceo-pass1", "shop_name": "T"}).json()["token"]
        H = {"Authorization": "Bearer " + tok}
        assert c.post("/api/users", headers=H, json={"username": "sklad", "password": "sklad-pw2", "role": "manager", "location": "sklad"}).status_code == 200
        r = c.post("/api/auth/login", json={"password": "sklad-pw2"}); assert r.status_code == 200 and r.json()["user"]["username"] == "sklad", r.text
        r = c.post("/api/auth/login", json={"password": "ceo-pass1"}); assert r.json()["user"]["role"] == "admin", r.text
        # login bilan ham ishlaydi
        assert c.post("/api/auth/login", json={"username": "admin", "password": "ceo-pass1"}).status_code == 200
        # bir xil parol boshqa foydalanuvchiga berilmaydi
        r = c.post("/api/users", headers=H, json={"username": "kassir", "password": "ceo-pass1", "role": "seller", "location": "shop"})
        assert r.status_code == 400 and "boshqa foydalanuvchida" in r.json()["detail"], r.text
        assert c.put("/api/auth/password", headers=H, json={"old_password": "ceo-pass1", "new_password": "sklad-pw2"}).status_code == 400
        # noto'g'ri parol, keyin ko'p urinish bloklanadi
        assert c.post("/api/auth/login", json={"password": "xato"}).status_code == 401
        codes = [c.post("/api/auth/login", json={"password": f"xato{i}"}).status_code for i in range(9)]
        assert codes[-1] == 429, codes
        assert c.post("/api/auth/login", json={"password": "ceo-pass1"}).status_code == 429   # blok vaqtida to'g'risi ham kutadi
    print("OK: faqat parol bilan kirish")


if __name__ == "__main__":
    run()
