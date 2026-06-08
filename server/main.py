from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path
import shutil
import os
import hashlib

APP_TOKEN = os.getenv("PIBOX_TOKEN", "change-this-token")
STORAGE_ROOT = Path(os.getenv("PIBOX_STORAGE", "storage")).resolve()

app = FastAPI(title="PiBox")


def check_auth(authorization: str | None):
    if authorization != f"Bearer {APP_TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized")


def safe_path(relative_path: str) -> Path:
    target = (STORAGE_ROOT / relative_path).resolve()

    if STORAGE_ROOT not in target.parents and target != STORAGE_ROOT:
        raise HTTPException(status_code=400, detail="Invalid path")

    return target


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()

    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)

    return h.hexdigest()


@app.get("/health")
def health():
    return {"ok": True, "app": "pibox"}


@app.get("/files")
def list_files(authorization: str | None = Header(default=None)):
    check_auth(authorization)

    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)
    files = []

    for path in STORAGE_ROOT.rglob("*"):
        if path.is_file():
            rel = path.relative_to(STORAGE_ROOT).as_posix()
            stat = path.stat()

            files.append({
                "path": rel,
                "size": stat.st_size,
                "mtime": stat.st_mtime,
                "sha256": file_sha256(path),
            })

    return {"files": files}


@app.post("/upload/{file_path:path}")
def upload_file(
    file_path: str,
    upload: UploadFile = File(...),
    authorization: str | None = Header(default=None),
):
    check_auth(authorization)

    target = safe_path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    temp_path = target.with_suffix(target.suffix + ".tmp")

    with temp_path.open("wb") as buffer:
        shutil.copyfileobj(upload.file, buffer)

    os.replace(temp_path, target)

    return {
        "ok": True,
        "path": file_path,
        "size": target.stat().st_size,
        "mtime": target.stat().st_mtime,
        "sha256": file_sha256(target),
    }


@app.get("/download/{file_path:path}")
def download_file(
    file_path: str,
    authorization: str | None = Header(default=None),
):
    check_auth(authorization)

    target = safe_path(file_path)

    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(target)


@app.delete("/files/{file_path:path}")
def delete_file(
    file_path: str,
    authorization: str | None = Header(default=None),
):
    check_auth(authorization)

    target = safe_path(file_path)

    if not target.exists():
        raise HTTPException(status_code=404, detail="File not found")

    if target.is_file():
        target.unlink()
        return {"ok": True}

    raise HTTPException(status_code=400, detail="Can only delete files")