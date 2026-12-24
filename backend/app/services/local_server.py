"""Serve only the built Vite frontend, never storage, configuration, or source."""
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import FileResponse, JSONResponse

FRONTEND_DIST=Path(__file__).resolve().parents[3]/"frontend"/"dist"

def safe_file(root,relative):
    # No absolute paths, Windows separators, drive prefixes, dot segments or symlink escapes.
    if not relative or "\\" in relative or ":" in relative or any(p in ("",".","..") for p in relative.split("/")):
        raise HTTPException(404,"Asset not found.")
    try:
        root=root.resolve()
        target=(root/relative).resolve()
        target.relative_to(root)
        if not target.is_file():raise FileNotFoundError()
        return target
    except (OSError,ValueError,RuntimeError):
        raise HTTPException(404,"Asset not found.") from None

def root_document():
    try:index=safe_file(FRONTEND_DIST,"index.html")
    except HTTPException:
        return JSONResponse({"service":"RepoMind AI","frontend":"not_built","action":"Run npm run build inside frontend (or start scripts/start_repomind.ps1).","health":"/api/health"},status_code=503)
    return FileResponse(index,media_type="text/html",headers={"Cache-Control":"no-store"})

def asset_file(path):
    # Vite's build assets are under dist/assets. Do not serve arbitrary dist files.
    # Reject an assets directory symlink that points outside the build tree as well.
    dist=FRONTEND_DIST.resolve()
    asset_root=(dist/"assets").resolve()
    if not asset_root.is_relative_to(dist):raise HTTPException(404,"Asset not found.")
    target=safe_file(asset_root,path)
    return FileResponse(target,headers={"Cache-Control":"private, max-age=3600"})

def frontend_ready():
    try:safe_file(FRONTEND_DIST,"index.html")
    except HTTPException:return False
    return True
