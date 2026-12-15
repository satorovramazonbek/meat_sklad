"""Go'sht do'koni — sklad server (FastAPI).

Bitta veb-interfeys ( / ) desktop ilovada ham, Telegram WebApp'da ham ochiladi.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import APP_MODE, FRONTEND_DIR
from .db import Base, engine
from .routers import auth, backup, catalog, customers, reports, sales, stock, sync, system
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
    yield


app = FastAPI(title="Go'sht Sklad", version=VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

for r in (auth, catalog, stock, sales, customers, reports, system, sync, backup):
    app.include_router(r.router)

@app.get("/api/health")
def health():
    return {"ok": True}


@app.exception_handler(ValueError)
async def _value_error(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    # /, /tg va boshqa sahifalar — bitta SPA
    if path.startswith("api/"):
        return JSONResponse({"detail": "Topilmadi"}, status_code=404)
    return FileResponse(FRONTEND_DIR / "index.html", headers={"Cache-Control": "no-cache"})
