"""Bir martalik ulanish kodi: server bir marta kalit beradi, kompyuter fayl orqali ulanadi va faylni o'chiradi.
python tests/test_enroll.py"""
import json, os, socket, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def main():
    srv_dir, pc_dir = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
    port = free_port()
    env = {**os.environ, "APP_MODE": "server", "SYNC_KEY": "the-real-sync-key-123", "SECRET_KEY": "s" * 40,
           "DATA_DIR": str(srv_dir), "DATABASE_URL": f"sqlite:///{srv_dir}/t.db", "WEBAPP_URL": f"http://127.0.0.1:{port}"}
    proc = subprocess.Popen([PY, "-m", "uvicorn", "app.main:app", "--port", str(port)], cwd=ROOT / "backend", env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try: urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status"); break
            except Exception: time.sleep(0.2)
        code = subprocess.check_output([PY, "-m", "app.services.enroll", "30"], cwd=ROOT / "backend", env=env, text=True).strip()
        assert len(code) > 20
        # kompyuter tomoni: exe yonida sync_preset.json (faqat kod, kalit emas)
        exe_dir = pc_dir / "app"; exe_dir.mkdir()
        (exe_dir / "sync_preset.json").write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "code": code}))
        script = f"""
import sys; sys.frozen = True; sys.executable = {str(exe_dir / 'GoshtSklad.exe')!r}
from app.services import sync
assert sync.enroll_from_preset() is True
c = sync.load(); print(c['key'], c['url'])
"""
        penv = {**os.environ, "APP_MODE": "local", "DATA_DIR": str(pc_dir / "data"), "DATABASE_URL": f"sqlite:///{pc_dir}/p.db"}
        (pc_dir / "data").mkdir()
        out = subprocess.check_output([PY, "-c", script], cwd=ROOT / "backend", env=penv, text=True).split()
        assert out == ["the-real-sync-key-123", f"http://127.0.0.1:{port}"], out
        assert not (exe_dir / "sync_preset.json").exists(), "fayl o'chmadi"
        print("  OK  kompyuter kod bilan ulandi, preset fayli o'chdi")
        # kod ikkinchi marta ishlamaydi
        r = urllib.request.Request(f"http://127.0.0.1:{port}/api/sync/enroll", json.dumps({"code": code}).encode(),
                                   {"Content-Type": "application/json"})
        try:
            urllib.request.urlopen(r); sys.exit("FAIL: kod ikkinchi marta ishladi")
        except urllib.error.HTTPError as e:
            assert e.code == 410, e.code
        print("  OK  kod ikkinchi marta rad etildi")
        # o'lik kod bilan preset: fayl baribir o'chadi, kalit olinmaydi
        pc2 = Path(tempfile.mkdtemp()); (pc2 / "app").mkdir(); (pc2 / "data").mkdir()
        (pc2 / "app" / "sync_preset.json").write_text(json.dumps({"url": f"http://127.0.0.1:{port}", "code": code}))
        script2 = script.replace(str(exe_dir / 'GoshtSklad.exe'), str(pc2 / "app" / "GoshtSklad.exe")).replace(
            "assert sync.enroll_from_preset() is True", "assert sync.enroll_from_preset() is False")
        out = subprocess.check_output([PY, "-c", script2], cwd=ROOT / "backend",
                                      env={**penv, "DATA_DIR": str(pc2 / "data")}, text=True).split()
        assert "the-real-sync-key-123" not in out and not (pc2 / "app" / "sync_preset.json").exists(), out
        print("  OK  ishlatilgan kod nusxasi kalit bermaydi")
    finally:
        proc.terminate()
    print("OK: bir martalik ulanish kodi")


if __name__ == "__main__":
    main()
