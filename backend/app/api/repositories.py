from pathlib import Path
import re
from fastapi import APIRouter, File, HTTPException, Query, UploadFile, Response
from pydantic import BaseModel, Field
from app import store
from app.services.github import download_archive, parse_github_url
from app.services.scanner import scan_archive, MAX_ARCHIVE_BYTES

router = APIRouter(prefix="/api/repositories", tags=["repositories"])


class GitHubImport(BaseModel):
    url: str = Field(min_length=1, max_length=400)


def require_repo(repo_id):
    repo = store.get_repository(repo_id)
    if repo is None: raise HTTPException(404, "Repository not found")
    return repo

def scan_zip(file):
    filename = Path((file.filename or "").replace("\\", "/")).name
    if not filename.lower().endswith(".zip"): raise HTTPException(400,"Please upload a .zip archive")
    name = re.sub(r"[^\w .-]", "_", Path(filename).stem)[:180].strip() or "Untitled repository"
    try:
        return name, scan_archive(file.file.read(MAX_ARCHIVE_BYTES+1))
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc
    finally: file.file.close()

def scan_github(url):
    try:
        owner, repo = parse_github_url(url)
        canonical = f"https://github.com/{owner}/{repo}"
        result = scan_archive(download_archive(canonical), strip_root=True)
        return f"{owner}/{repo}", canonical, result
    except ValueError as exc:
        raise HTTPException(400,str(exc)) from exc

@router.get("")
def list_repositories():
    return store.list_repositories()

@router.post("/upload", status_code=201)
def upload_repository(file: UploadFile = File(...)):
    name, result = scan_zip(file)
    return store.save_scan(name,result,"zip")

@router.post("/github", status_code=201)
def import_github(body: GitHubImport):
    name,url,result = scan_github(body.url)
    return store.save_scan(name,result,"github",url)

@router.get("/{repo_id}")
def get_repository(repo_id: int):
    return require_repo(repo_id)

@router.get("/{repo_id}/files")
def list_files(repo_id: int):
    require_repo(repo_id)
    return store.get_files(repo_id)

@router.get("/{repo_id}/files/{file_id}")
def get_file(repo_id: int, file_id: int):
    require_repo(repo_id)
    file = store.get_file(repo_id,file_id)
    if file is None: raise HTTPException(404,"File not found")
    return file

@router.get("/{repo_id}/dependencies")
def dependencies(repo_id: int, offset: int = Query(0,ge=0), limit: int = Query(100,ge=1,le=500)):
    require_repo(repo_id)
    return store.get_dependencies(repo_id,offset,limit)

@router.post("/{repo_id}/replace")
def replace_repository(repo_id: int, file: UploadFile = File(...)):
    require_repo(repo_id)
    name,result = scan_zip(file)
    try: return store.save_scan(name,result,"zip",repo_id=repo_id)
    except KeyError: raise HTTPException(404,"Repository not found")

@router.post("/{repo_id}/refresh")
def refresh_repository(repo_id: int):
    existing = require_repo(repo_id)
    if existing["source_type"] != "github": raise HTTPException(400,"Upload the original or updated ZIP to reindex this repository")
    name,url,result = scan_github(existing["source_url"])
    try: return store.save_scan(name,result,"github",url,repo_id)
    except KeyError: raise HTTPException(404,"Repository not found")

@router.delete("/{repo_id}", status_code=204)
def delete_repository(repo_id: int):
    if not store.delete_repository(repo_id): raise HTTPException(404,"Repository not found")
    return Response(status_code=204)
