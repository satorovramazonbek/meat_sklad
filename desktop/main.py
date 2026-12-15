r"""Go'sht Sklad — Windows desktop ilova (GoshtSklad.exe).

Serversiz ishlaydi: baza (SQLite) va server qismi exe ichida, shu kompyuterda.
Ma'lumotlar: %APPDATA%\GoshtSklad\data (har kuni zaxira nusxa: data\backups).
Ixtiyoriy: Sozlamalar → «Onlayn nusxa» orqali VPS'ga nusxa yuboriladi (Telegram WebApp uchun).
Ikkita printerga to'g'ridan-to'g'ri chop etadi:
  1) chek printeri  — ESC/POS (58/80 mm termo-printer)
  2) yorliq printeri — TSPL (shtrix-kodli og'irlik yorlig'i)
Har bir printer o'z oqimida ishlaydi, shuning uchun chek va yorliq BIR VAQTDA chiqadi.
"""
import base64
import json
import os
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path

import webview

APP = "GoshtSklad"
UA_MARK = "GoshtSkladDesktop/1.0"


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / APP
    d.mkdir(parents=True, exist_ok=True)
    return d


CONF_FILE = data_dir() / "config.json"
LOG_FILE = data_dir() / "print.log"
APP_LOG = data_dir() / "app.log"
DB_DIR = data_dir() / "data"
PORT = 17861  # doimiy port: brauzer xotirasi (kirish, mavzu) saqlanib qolishi uchun


def load_conf() -> dict:
    try:
        return json.loads(CONF_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_conf(conf: dict) -> None:
    CONF_FILE.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding="utf-8")


def log(msg: str) -> None:
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            from datetime import datetime
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}\n")
    except Exception:
        pass


# ---------------- printerlar ----------------
def list_printers() -> list[str]:
    if sys.platform == "win32":
        return _win_printers()
    try:
        out = subprocess.run(["lpstat", "-a"], capture_output=True, text=True, timeout=5).stdout
        return [ln.split()[0] for ln in out.splitlines() if ln.strip()]
    except Exception:
        return []


def _win_printers() -> list[str]:
    import ctypes
    from ctypes import wintypes

    class PRINTER_INFO_4(ctypes.Structure):
        _fields_ = [("pPrinterName", wintypes.LPWSTR), ("pServerName", wintypes.LPWSTR),
                    ("Attributes", wintypes.DWORD)]

    ws = ctypes.WinDLL("winspool.drv", use_last_error=True)
    flags = 0x2 | 0x4  # PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS
    needed, count = wintypes.DWORD(0), wintypes.DWORD(0)
    ws.EnumPrintersW(flags, None, 4, None, 0, ctypes.byref(needed), ctypes.byref(count))
    if not needed.value:
        return []
    buf = (ctypes.c_byte * needed.value)()
    if not ws.EnumPrintersW(flags, None, 4, buf, needed, ctypes.byref(needed), ctypes.byref(count)):
        return []
    arr = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_4))
    return [arr[i].pPrinterName for i in range(count.value)]


def _win_send_raw(printer: str, data: bytes, title: str) -> None:
    """Windows chop etish navbatiga RAW ma'lumot (drayver o'zgartirmaydi)."""
    import ctypes
    from ctypes import wintypes

    class DOC_INFO_1(ctypes.Structure):
        _fields_ = [("pDocName", wintypes.LPWSTR), ("pOutputFile", wintypes.LPWSTR),
                    ("pDatatype", wintypes.LPWSTR)]

    ws = ctypes.WinDLL("winspool.drv", use_last_error=True)
    ws.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p]
    ws.StartDocPrinterW.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(DOC_INFO_1)]
    ws.StartDocPrinterW.restype = wintypes.DWORD
    ws.WritePrinter.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    for fn in ("StartPagePrinter", "EndPagePrinter", "EndDocPrinter", "ClosePrinter"):
        getattr(ws, fn).argtypes = [wintypes.HANDLE]
    handle = wintypes.HANDLE()
    if not ws.OpenPrinterW(printer, ctypes.byref(handle), None):
        raise RuntimeError(f"«{printer}» printerini ochib bo'lmadi (xato {ctypes.get_last_error()})")
    try:
        info = DOC_INFO_1(title, None, "RAW")
        if not ws.StartDocPrinterW(handle, 1, ctypes.byref(info)):
            raise RuntimeError(f"Printer RAW rejimni qabul qilmadi (xato {ctypes.get_last_error()})")
        try:
            ws.StartPagePrinter(handle)
            buf = ctypes.create_string_buffer(data, len(data))
            written = wintypes.DWORD(0)
            ok = ws.WritePrinter(handle, buf, len(data), ctypes.byref(written))
            ws.EndPagePrinter(handle)
        finally:
            ws.EndDocPrinter(handle)
        if not ok or written.value != len(data):
            raise RuntimeError(f"Printerga to'liq yuborilmadi ({written.value}/{len(data)} bayt)")
    finally:
        ws.ClosePrinter(handle)


_locks: dict[str, threading.Lock] = {}


def send_raw(printer: str, data: bytes, title: str) -> None:
    # Bir printerga navbat bilan, turli printerlarga parallel.
    lock = _locks.setdefault(printer, threading.Lock())
    with lock:
        if sys.platform == "win32":
            _win_send_raw(printer, data, title)
        else:
            r = subprocess.run(["lp", "-d", printer, "-o", "raw", "-t", title], input=data, capture_output=True, timeout=30)
            if r.returncode:
                raise RuntimeError(r.stderr.decode(errors="replace") or "lp xatosi")
    log(f"OK printer={printer!r} bytes={len(data)} {title}")


# ---------------- jurnal (oyna rejimida konsol yo'q) ----------------
def setup_logging():
    """--windowed exe'da sys.stdout/stderr = None: har qanday print yoki xato dasturni yiqitmasin."""
    import faulthandler
    import logging
    try:
        if APP_LOG.exists() and APP_LOG.stat().st_size > 2_000_000:
            APP_LOG.replace(APP_LOG.with_suffix(".old.log"))
    except Exception:
        pass
    f = open(APP_LOG, "a", encoding="utf-8", buffering=1)
    if sys.stdout is None or getattr(sys, "frozen", False):
        sys.stdout = f
    if sys.stderr is None or getattr(sys, "frozen", False):
        sys.stderr = f
    faulthandler.enable(f)
    logging.basicConfig(stream=f, level=logging.WARNING, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    sys.excepthook = lambda t, v, tb: logging.getLogger("app").error("Xato", exc_info=(t, v, tb))
    threading.excepthook = lambda a: logging.getLogger("thread").error("Oqim xatosi", exc_info=(a.exc_type, a.exc_value, a.exc_traceback))


def alog(msg: str):
    try:
        from datetime import datetime
        print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", file=sys.stdout, flush=True)
    except Exception:
        pass


# ---------------- Windows: bitta nusxa, o'rnatish, yorliq ----------------
INSTALL_DIR = Path(os.environ.get("LOCALAPPDATA") or data_dir()) / "Programs" / APP


def msgbox(text: str, title: str = "Go'sht Sklad", flags: int = 0x40):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)
    else:
        alog(f"MSG {title}: {text}")


def single_instance() -> bool:
    if sys.platform != "win32":
        return True
    import ctypes
    k32 = ctypes.windll.kernel32
    globals()["_mutex"] = k32.CreateMutexW(None, False, "Local\\GoshtSkladSingleInstance")
    if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        # ochiq oynani oldinga chiqarish
        u = ctypes.windll.user32
        hwnd = u.FindWindowW(None, "Go'sht Sklad")
        if hwnd:
            u.ShowWindow(hwnd, 9)
            u.SetForegroundWindow(hwnd)
        else:
            msgbox("Dastur allaqachon ochiq.")
        return False
    return True


def _ps(script: str):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, timeout=30, creationflags=0x08000000)  # CREATE_NO_WINDOW
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors="replace")[:500] or f"powershell {r.returncode}")


def make_shortcuts(target: Path):
    """Rabochiy stol va Pusk menyusida «Go'sht Sklad» belgisi."""
    t = str(target).replace("'", "''")
    wd = str(target.parent).replace("'", "''")
    script = (
        "$s=New-Object -ComObject WScript.Shell;"
        "foreach($d in @([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'))){"
        "$l=$s.CreateShortcut((Join-Path $d 'Go''sht Sklad.lnk'));"
        f"$l.TargetPath='{t}';$l.WorkingDirectory='{wd}';$l.IconLocation='{t},0';"
        "$l.Description='Go''sht Sklad - ombor va kassa';$l.Save()}"
    )
    _ps(script)
    alog(f"Yorliqlar yaratildi -> {target}")


def self_install() -> bool:
    """Birinchi ochilishda: dastur papkasini %LOCALAPPDATA%\\Programs\\GoshtSklad ga ko'chiradi,
    yorliq yaratadi va o'rnatilgan nusxani ishga tushiradi. True = shu jarayon yopilsin."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    import shutil
    exe = Path(sys.executable).resolve()
    src_dir = exe.parent
    if (src_dir / "uninstall.exe").exists():
        return False  # GoshtSklad_Setup.exe o'rnatgan: yorliqlarni o'rnatuvchi yaratgan
    dst_exe = INSTALL_DIR / exe.name
    conf = load_conf()
    try:
        installed_here = INSTALL_DIR.exists() and src_dir == INSTALL_DIR.resolve()
        if not installed_here:
            alog(f"O'rnatish: {src_dir} -> {INSTALL_DIR}")
            onedir = (src_dir / "_internal").exists()
            INSTALL_DIR.mkdir(parents=True, exist_ok=True)
            if onedir:
                shutil.copytree(src_dir / "_internal", INSTALL_DIR / "_internal", dirs_exist_ok=True)
            shutil.copy2(exe, dst_exe)
            try:
                make_shortcuts(dst_exe)
                conf["shortcut"] = True
            except Exception as e:
                alog(f"Yorliq xatosi: {e}")
            save_conf(conf)
            if globals().get("_mutex"):
                import ctypes
                ctypes.windll.kernel32.CloseHandle(globals()["_mutex"])
            subprocess.Popen([str(dst_exe)], cwd=str(INSTALL_DIR), close_fds=True)
            return True
    except Exception as e:
        # masalan, o'rnatilgan nusxa ochiq — shu yerdan ishlayveramiz
        alog(f"O'rnatib bo'lmadi: {e}")
    if not conf.get("shortcut"):
        try:
            make_shortcuts(exe)
            conf["shortcut"] = True
            save_conf(conf)
        except Exception as e:
            alog(f"Yorliq xatosi: {e}")
    return False


def webview2_ok() -> bool:
    if sys.platform != "win32":
        return True
    import winreg
    guid = r"{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}"),
                       (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}"),
                       (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}")):
        try:
            with winreg.OpenKey(root, path) as k:
                v, _ = winreg.QueryValueEx(k, "pv")
                if v and v != "0.0.0.0":
                    return True
        except OSError:
            pass
    return False


# ---------------- ichki server ----------------
def resource(rel: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / rel


def start_server() -> int:
    import socket
    import time
    t0 = time.time()
    DB_DIR.mkdir(parents=True, exist_ok=True)
    os.environ["APP_MODE"] = "local"
    os.environ["DATA_DIR"] = str(DB_DIR)
    os.environ["DATABASE_URL"] = f"sqlite:///{DB_DIR / 'meat.db'}"
    fe = resource("frontend")
    if fe.exists():
        os.environ["FRONTEND_DIR"] = str(fe)
    if not getattr(sys, "frozen", False):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))
    port = PORT
    for p in [PORT] + list(range(PORT + 1, PORT + 20)):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                port = p
                break
    # 1) baza butunmi (chiroq o'chgandan keyin) — buzilgan bo'lsa oxirgi zaxiradan tiklanadi
    from app.services import backup
    msg = backup.check_and_repair()
    if msg:
        alog("REPAIR " + msg)
        threading.Thread(target=msgbox, args=(msg, "Go'sht Sklad — baza tiklandi", 0x30), daemon=True).start()
    # 2) yangi versiya: oldin zaxira, keyin bazaga yetishmagan jadval/ustunlar qo'shiladi
    from app.db import engine
    from app.services.migrate import NewerDatabase, upgrade
    from app.version import VERSION
    try:
        done = upgrade(engine, backup=lambda: backup.make("before", f"v{VERSION}"))
        if done:
            alog("MIGRATE " + "; ".join(done))
    except NewerDatabase as e:
        raise RuntimeError(str(e))
    import uvicorn
    from app.main import app
    alog(f"server import v{VERSION} {time.time() - t0:.1f}s")
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning",
                                           access_log=False, log_config=None, loop="asyncio", http="h11",
                                           ws="none", lifespan="on"))
    threading.Thread(target=server.run, daemon=True, name="api").start()
    for _ in range(300):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1):
                break
        except Exception:
            time.sleep(0.1)
    else:
        raise RuntimeError("Ichki server 30 soniyada ishga tushmadi")
    alog(f"server tayyor :{port} {time.time() - t0:.1f}s")
    return port


# ---------------- JS ko'prigi ----------------
class Api:
    """Veb-panel window.pywebview.api orqali chaqiradi.
    MUHIM: oyna obyekti `_window` (pastki chiziq bilan) — aks holda pywebview uni JS'ga
    ochib bermoqchi bo'lib ichki .NET obyektlarini aylanib chiqadi va dastur qotadi."""

    def __init__(self):
        self._window = None

    def get_config(self):
        c = load_conf()
        return {k: c.get(k) for k in ("receipt_printer", "label_printer", "print_receipt", "print_labels") if k in c}

    def set_config(self, conf):
        c = load_conf()
        for k in ("receipt_printer", "label_printer", "print_receipt", "print_labels"):
            if k in conf:
                c[k] = conf[k]
        save_conf(c)
        return True

    def list_printers(self):
        return list_printers()

    def print_raw(self, printer, b64, title="GoshtSklad"):
        try:
            send_raw(printer, base64.b64decode(b64), title or "GoshtSklad")
            return {"ok": True}
        except Exception as e:  # xato panelda ko'rsatiladi
            log(f"FAIL printer={printer!r} {e}")
            return {"ok": False, "error": str(e)}

    def save_file(self, name, b64):
        res = self._window.create_file_dialog(webview.SAVE_DIALOG, save_filename=name)
        if not res:
            return {"path": None}
        path = res if isinstance(res, str) else res[0]
        Path(path).write_bytes(base64.b64decode(b64))
        return {"path": path}

    def data_folder(self):
        return str(DB_DIR)

    def open_folder(self):
        folder = DB_DIR / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(folder))
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(folder)])
        return True


SPLASH = """<!doctype html><html><head><meta charset="utf-8"><style>
html,body{height:100%;margin:0;font-family:Segoe UI,system-ui,sans-serif;background:#f6f4f0;color:#3a3330}
.c{height:100%;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px}
.l{width:64px;height:64px;border-radius:16px;background:#9b3f37;color:#fff;font:700 34px/64px Segoe UI;text-align:center}
.s{width:34px;height:34px;border:4px solid #e2dcd4;border-top-color:#9b3f37;border-radius:50%;animation:r .8s linear infinite}
@keyframes r{to{transform:rotate(360deg)}} pre{white-space:pre-wrap;max-width:720px;color:#b3261e}
</style></head><body><div class="c"><div class="l">G</div><b style="font-size:20px">Go'sht Sklad</b>
<div class="s"></div><div style="color:#8a817a">Yuklanmoqda…</div></div></body></html>"""


def boot(window):
    """Oyna ochilgandan keyin: server ishga tushadi va panel yuklanadi (oyna qotmaydi)."""
    try:
        port = start_server()
        window.load_url(f"http://127.0.0.1:{port}/")
    except Exception as e:
        import html
        import traceback
        alog("SERVER FAIL\n" + traceback.format_exc())
        window.load_html(f"<body style='font-family:Segoe UI;padding:40px'><h2>Dastur ishga tushmadi</h2>"
                         f"<pre style='white-space:pre-wrap;color:#b3261e'>{html.escape(str(e))}</pre>"
                         f"<p>Jurnal: {html.escape(str(APP_LOG))}</p></body>")


def main():
    setup_logging()
    alog(f"--- ishga tushdi {sys.executable}")
    if not single_instance():
        return
    if self_install():
        return
    if not webview2_ok():
        msgbox("Dastur uchun Microsoft Edge WebView2 kerak.\n\nHozir yuklab olish sahifasi ochiladi: "
               "«Evergreen Bootstrapper» ni o'rnating va dasturni qayta oching.", flags=0x30)
        import webbrowser
        webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/#download-section")
        return
    api = Api()
    window = webview.create_window("Go'sht Sklad", html=SPLASH, js_api=api, width=1400, height=860,
                                   min_size=(1024, 680), text_select=True, background_color="#f6f4f0")
    api._window = window
    storage = data_dir() / "webview"
    storage.mkdir(exist_ok=True)
    import platform
    if sys.platform == "win32":
        ua = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              f"Chrome/124.0 Safari/537.36 Edg/124.0 {UA_MARK}")
    else:
        ua = f"Mozilla/5.0 ({platform.system()}) AppleWebKit/605.1.15 (KHTML, like Gecko) {UA_MARK}"
    kw = {"gui": "edgechromium"} if sys.platform == "win32" else {}
    webview.start(boot, window, user_agent=ua, private_mode=False, storage_path=str(storage), **kw)


if __name__ == "__main__":
    main()
