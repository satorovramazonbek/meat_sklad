"""Zaxira nusxalar (faqat kompyuterdagi dasturda, admin)."""
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from ..config import APP_MODE
from ..security import admin_only
from ..services import backup
from ..version import VERSION

router = APIRouter(prefix="/api/backup", tags=["backup"])
MAX_UPLOAD = 2 * 1024 * 1024 * 1024


def _local():
    if APP_MODE != "local" or not backup.db_path():
        raise HTTPException(404, "Zaxira faqat kompyuterdagi dasturda")


@router.get("")
def list_backups(_=Depends(admin_only)):
    _local()
    db = backup.db_path()
    return {"items": backup.listing(), "folder": str(backup.BACKUP_DIR), "db": str(db),
            "db_size": db.stat().st_size if db.exists() else 0, "version": VERSION}


@router.post("")
def create_backup(_=Depends(admin_only)):
    _local()
    p = backup.make("manual")
    return {"name": p.name}


@router.get("/{name}/download")
def download(name: str, _=Depends(admin_only)):
    _local()
    try:
        p = backup.path_of(name)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Zaxira topilmadi")
    return FileResponse(p, filename=f"GoshtSklad_{name}", media_type="application/octet-stream")


@router.post("/{name}/restore")
def restore(name: str, _=Depends(admin_only)):
    _local()
    try:
        p = backup.path_of(name)
        info = backup.validate(p)
        backup.restore_from(p)
    except FileNotFoundError:
        raise HTTPException(404, "Zaxira topilmadi")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, **info}


@router.post("/upload")
async def upload_restore(request: Request, _=Depends(admin_only)):
    """Fayldan tiklash (fleshka / boshqa kompyuterdan ko'chirish)."""
    _local()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False, dir=backup.DATA_DIR) as f:
        tmp = Path(f.name)
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if size > MAX_UPLOAD:
                tmp.unlink(missing_ok=True)
                raise HTTPException(413, "Fayl juda katta")
            f.write(chunk)
    try:
        info = backup.validate(tmp)
        backup.restore_from(tmp)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return {"ok": True, **info}
