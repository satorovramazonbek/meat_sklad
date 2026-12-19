"""Go'sht do'koni — sklad server (FastAPI).

Bitta veb-interfeys ( / ) desktop ilovada ham, Telegram WebApp'da ham ochiladi.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import APP_MODE, FRONTEND_DIR
from .db import Base, engine
from .routers import auth, backup, catalog, customers, events, expenses, license, productions, reports, sales, stock, sync, system
from .version import VERSION
from .services import replica  # noqa: F401  — sinxron uchun rev belgilash (before_flush)

@asynccontextmanager
async def lifespan(_app):
    from .services import backup as bk
    from .services.migrate import upgrade
    upgrade(engine, backup=(lambda: bk.make("before", f"v{VERSION}")) if bk.db_path() else None)
    if APP_MODE in ("local", "server") and bk.db_path():
        bk.start_daily()
    if APP_MODE == "local":
        from .services import sync as sync_service
        sync_service.start_background()
        from .services import notify
        notify.start_background()
    yield


app = FastAPI(title="Go'sht Sklad", version=VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (auth, catalog, stock, productions, sales, customers, expenses, events, license, reports, system, sync, backup):
    app.include_router(r.router)

# Kompyuterda (exe): foydalanish huquqi o'chirilgan bo'lsa — API yopiq (ma'lumot o'chmaydi, sinxron ichkarida ishlayveradi)
_LIC_OPEN = ("/api/health", "/api/license/")


@app.middleware("http")
async def _license_gate(request: Request, call_next):
    if APP_MODE == "local" and request.url.path.startswith("/api/") and not request.url.path.startswith(_LIC_OPEN):
        from .services import license as lic
        if lic.locked():
            st = lic.status()
            return JSONResponse({"detail": st["message"], "locked": True}, status_code=423)
    return await call_next(request)

@app.get("/api/health")
def health():
    return {"ok": True}


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

# Versiyali manzil: /s/<versiya>/js/app.js. Har yangilanishda manzil o'zgaradi — telefon (Telegram) keshidagi
# eski fayllar yangilari bilan aralashib "oq ekran" bermaydi. Bir versiya ichida fayl o'zgarmaydi — uzoq keshlanadi.
_FRONT = FRONTEND_DIR.resolve()


@app.get("/s/{ver}/{path:path}", include_in_schema=False)
def versioned_static(ver: str, path: str):
    f = (_FRONT / path).resolve()
    if not f.is_file() or _FRONT not in f.parents:
        return JSONResponse({"detail": "Topilmadi"}, status_code=404)
    cache = "public, max-age=31536000, immutable" if ver == VERSION else "no-cache"
    return FileResponse(f, headers={"Cache-Control": cache})


_index_cache: dict = {}


def _index_html() -> str:
    src = FRONTEND_DIR / "index.html"
    m = src.stat().st_mtime
    if _index_cache.get("m") != m:
        _index_cache.update(m=m, html=src.read_text(encoding="utf-8").replace("/static/", f"/s/{VERSION}/"))
    return _index_cache["html"]


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    # /, /tg va boshqa sahifalar — bitta SPA
    if path.startswith("api/"):
        return JSONResponse({"detail": "Topilmadi"}, status_code=404)
    return HTMLResponse(_index_html(), headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
