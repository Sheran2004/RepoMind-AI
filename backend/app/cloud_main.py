"""Single-worker, temporary public-source workspace. Never serves the local DB.
Only bounded static repository scans; remote AI remains synthetic-sample-only.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, closing
from dataclasses import dataclass, field
from io import BytesIO
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from time import monotonic
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile, BadZipFile, LargeZipFile, ZIP_STORED

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool
from app import store
from app.api import architecture, code_search as search_api, impact, ml_risk as risk_api, repositories, security, technical_debt, workspace
from app.api.rag_assistant import AskRequest
from app.services import code_search, github, local_server, ml_risk, rag_assistant, research
from app.services.scanner import scan_archive
from app.services import cloud_ai, cloud_accounts
from uuid import UUID
import json

VERSION = "1.4.0"
COOKIE = "repomind_guest"
MAX_BODY = 16 * 1024
MAX_ARCHIVE = 3 * 1024 * 1024
MAX_EXPANDED = 6 * 1024 * 1024
MAX_ENTRIES = 400
MAX_SOURCE_BYTES = 2 * 1024 * 1024
MAX_LINES = 25000
MAX_REPOS = 2
# app/cloud_main.py -> app -> backend -> repo
DEMO = Path(__file__).resolve().parents[2] / "samples" / "RepoMind-Integration-Demo.zip"


@dataclass(frozen=True)
class Settings:
    origin: str
    secure_cookie: bool = True
    ttl: int = 1800
    max_sessions: int = 8
    max_active: int = 6
    max_session_active: int = 4

    @classmethod
    def from_env(cls):
        origin = os.environ.get("REPOMIND_PUBLIC_ORIGIN") or os.environ.get("RENDER_EXTERNAL_URL", "")
        u = urlsplit(origin)
        if not u.hostname or u.username or u.password or u.query or u.fragment or u.path not in ("", "/"):
            raise RuntimeError("Set REPOMIND_PUBLIC_ORIGIN to the exact public HTTPS origin.")
        dev = os.environ.get("REPOMIND_CLOUD_DEV") == "1"
        if dev:
            if origin.rstrip("/") != "http://127.0.0.1:8003":
                raise RuntimeError("Cloud preview only permits http://127.0.0.1:8003.")
        elif u.scheme != "https":
            raise RuntimeError("Public demo requires an HTTPS origin.")
        return cls(origin.rstrip("/"), secure_cookie=not dev)


@dataclass
class Window:
    start: float = field(default_factory=monotonic)
    count: int = 0

    def take(self, limit, interval):
        t = monotonic()
        if t - self.start >= interval:
            self.start, self.count = t, 0
        if self.count >= limit:
            return False
        self.count += 1
        return True


@dataclass
class Guest:
    path: Path
    expires: float
    active: int = 0
    writing: bool = False
    requests: Window = field(default_factory=Window)
    writes: Window = field(default_factory=Window)
    ai_token: str | None = field(default=None, repr=False)
    ai_uid: str | None = field(default=None, repr=False)
    logins: Window = field(default_factory=Window)
    account_token: str | None = field(default=None, repr=False)
    account_uid: str | None = field(default=None, repr=False)


class Pool:
    """Memory-only bearer-session registry; paths come only from server randomness."""
    def __init__(self, cfg):
        self.cfg = cfg
        self.root = Path(tempfile.mkdtemp(prefix="repomind-cloud-"))
        self.sessions: dict[str, Guest] = {}
        self.active = 0
        self.heavy = 0
        self.creations = Window()
        self.imports = Window()
        self.logins = Window()

    def cleanup(self):
        for token, guest in list(self.sessions.items()):
            if guest.expires <= monotonic() and not guest.active:
                self.drop(token)

    def drop(self, token):
        guest = self.sessions.get(token)
        if guest is not None:
            shutil.rmtree(guest.path.parent, ignore_errors=False)
            self.sessions.pop(token, None)

    def resolve(self, token):
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        result = self.sessions.get(token)
        return result if result is not None and result.expires > monotonic() else None

    def create(self):
        self.cleanup()
        if len(self.sessions) >= self.cfg.max_sessions or not self.creations.take(12, 60):
            raise HTTPException(429, "Demo is busy. Please retry later.")
        token = secrets.token_urlsafe(32)
        folder = self.root / secrets.token_hex(20)
        folder.mkdir(mode=0o700)
        guest = Guest(folder / "workspace.db", monotonic() + self.cfg.ttl)
        scope = store.SCOPED_DB.set(guest.path)
        try:
            store.initialize()
            code_search.initialize()
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        finally:
            store.SCOPED_DB.reset(scope)
        self.sessions[token] = guest
        return token, guest

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)
        self.sessions.clear()


def cookie(response, token, cfg, seconds):
    # Strict same-origin cookie, no JS access, never exposed in JSON or URL.
    response.set_cookie(COOKIE, token, max_age=max(1, int(seconds)), secure=cfg.secure_cookie,
                        httponly=True, samesite="strict", path="/")


def session_info(guest, cfg):
    return {"mode": "temporary_public_demo", "version": VERSION,
            "expires_in_seconds": max(0, int(guest.expires - monotonic())),
            "max_repositories": MAX_REPOS, "max_archive_bytes": MAX_ARCHIVE,
            "account_persistence": cloud_accounts.Config.from_env() is not None, "generation_available": False, "zip_upload_available": True}


class Guard:
    """ASGI-level origin, session, concurrency and actual streaming-body bounds.
    Set the database context before any repository handler runs (including worker threads).
    """
    def __init__(self, app, pool: Pool):
        self.app, self.pool = app, pool

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        req = Request(scope)
        path, method = req.url.path, req.method
        cfg = self.pool.cfg

        async def wrapped_send(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers += [(b"x-content-type-options", b"nosniff"),
                            (b"x-frame-options", b"DENY"), (b"referrer-policy", b"no-referrer"),
                            (b"content-security-policy", b"default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self'; connect-src 'self' https://huggingface.co https://*.hf.co https://*.huggingface.co; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")]
                if path.startswith("/api/") or path == "/":
                    headers = [(k, v) for k, v in headers if k.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"no-store"))
                if cfg.secure_cookie:
                    headers.append((b"strict-transport-security", b"max-age=31536000"))
                message["headers"] = headers
            await send(message)

        async def fail(status, detail):
            await JSONResponse({"detail": detail}, status_code=status)(scope, receive, wrapped_send)

        if method not in {"GET", "HEAD", "POST", "DELETE"}:
            return await fail(405, "Method not allowed.")
        if method in {"POST", "DELETE"} and req.headers.get("origin") != cfg.origin:
            return await fail(403, "Same-origin request required.")
        if req.headers.get("sec-fetch-site") == "cross-site" and path.startswith("/api/"):
            return await fail(403, "Cross-site API requests blocked.")

        public = path in {"/", "/api/health", "/api/cloud/session"} or path.startswith("/assets/")
        guest = None if public else self.pool.resolve(req.cookies.get(COOKIE))
        if not public and not path.startswith("/api/"):
            return await fail(404, "Not found.")
        if not public and guest is None:
            return await fail(401, "Temporary workspace expired. Start a new workspace.")
        # Bound concurrent API work before reading bodies; no indefinite queue.
        api = path.startswith("/api/") and path != "/api/health"
        heavy = bool(re.search(r"/(?:architecture|technical-debt|security|workspace-report|impact|ml-risk/predict|search-index|github|demo|upload|replace|refresh|snapshot\.zip|browser-chunks)$", path) or re.fullmatch(r"/api/cloud/account/(?:save|restore)/[^/]+",path))
        zip_upload = method == "POST" and bool(re.fullmatch(r"/api/repositories/(?:upload|[^/]+/replace)", path))
        max_body = MAX_ARCHIVE if zip_upload else MAX_BODY
        body_limit_message = "ZIP exceeds the 3 MiB cloud limit." if zip_upload else "Request exceeds 16 KiB."
        writing = method in {"POST", "DELETE"}
        if api:
            if self.pool.active >= cfg.max_active or (heavy and self.pool.heavy >= 1):
                return await fail(429, "Demo is busy. Retry in a moment.")
            if guest is not None:
                if guest.active >= cfg.max_session_active or (writing and guest.writing):
                    return await fail(429, "Workspace is busy. Retry in a moment.")
                if not guest.requests.take(120, 60) or (writing and not guest.writes.take(16, 60)):
                    return await fail(429, "Workspace request limit reached. Retry later.")
            self.pool.active += 1
            if heavy: self.pool.heavy += 1
            if guest is not None:
                guest.active += 1
                if writing: guest.writing = True
        context = store.SCOPED_DB.set(guest.path) if guest is not None else None
        try:
            if writing:
                if zip_upload:
                    if req.headers.get("content-type", "").split(";")[0].strip().lower() != "application/zip":
                        return await fail(415, "Only application/zip archive bodies are accepted.")
                    if req.headers.get("x-repomind-public-source") != "1":
                        return await fail(403, "Confirm permission to upload public source without secrets.")
                    if not self.pool.imports.take(6, 60):
                        return await fail(429, "Cloud import limit reached. Retry in a minute.")
                length = req.headers.get("content-length")
                try:
                    if length is not None and not 0 <= int(length) <= max_body:
                        return await fail(413, body_limit_message)
                except ValueError:
                    return await fail(400, "Invalid Content-Length.")
                data = bytearray()
                try:
                    async with asyncio.timeout(15 if zip_upload else 8):
                        while True:
                            msg = await receive()
                            if msg["type"] == "http.disconnect": return
                            if msg["type"] != "http.request": continue
                            chunk = msg.get("body", b"")
                            if len(chunk) + len(data) > max_body:
                                return await fail(413, body_limit_message)
                            data.extend(chunk)
                            if not msg.get("more_body", False): break
                except TimeoutError:
                    return await fail(408, "Request body timed out.")
                if not zip_upload and data and req.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
                    return await fail(415, "Only JSON request bodies are accepted.")
                sent = False
                async def replay():
                    nonlocal sent
                    if not sent:
                        sent = True
                        return {"type":"http.request", "body": bytes(data), "more_body":False}
                    return await receive()
                return await self.app(scope, replay, wrapped_send)
            return await self.app(scope, receive, wrapped_send)
        finally:
            if context is not None: store.SCOPED_DB.reset(context)
            if api:
                self.pool.active -= 1
                if heavy: self.pool.heavy -= 1
                if guest is not None:
                    guest.active -= 1
                    if writing: guest.writing = False


def fetch_public(url, transport=None):
    """Strict GitHub archive host; no redirects, no credentials, bounded time and bytes."""
    owner, repo = github.parse_github_url(url)
    endpoint = f"https://codeload.github.com/{owner}/{repo}/zip/HEAD"
    start = monotonic()
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0), follow_redirects=False,
                          transport=transport, trust_env=False,
                          headers={"User-Agent":"RepoMind-AI-Cloud/1.1", "Accept":"application/zip"}) as client:
            with client.stream("GET", endpoint) as resp:
                if resp.status_code != 200:
                    raise ValueError("Public GitHub archive unavailable or rate limited.")
                data = bytearray()
                for chunk in resp.iter_bytes(16384):
                    if monotonic() - start > 20:
                        raise ValueError("GitHub download timed out.")
                    if len(data) + len(chunk) > MAX_ARCHIVE:
                        raise ValueError("Repository archive exceeds the 3 MiB cloud limit.")
                    data.extend(chunk)
        return bytes(data), f"{owner}/{repo}", f"https://github.com/{owner}/{repo}"
    except httpx.HTTPError as exc:
        raise ValueError("Could not download the public GitHub archive.") from exc


def cloud_scan(data, strip_root=False):
    if len(data) > MAX_ARCHIVE:
        raise ValueError("Repository archive exceeds the 3 MiB cloud limit.")
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES or sum(x.file_size for x in entries) > MAX_EXPANDED:
                raise ValueError("Repository exceeds the cloud archive entry or expanded-size limit.")
    except (BadZipFile, LargeZipFile) as exc:
        raise ValueError("Not a valid repository archive.") from exc
    result = scan_archive(data, strip_root=strip_root)
    if sum(f["size_bytes"] for f in result["files"]) > MAX_SOURCE_BYTES or result["line_count"] > MAX_LINES:
        raise ValueError("Repository exceeds the cloud indexed-source or line limit.")
    if not result["files"]:
        raise ValueError("Repository contains no supported source files.")
    # Static scanning cannot establish that a repository contains no secrets.
    return result


def create_app(settings: Settings | None = None):
    cfg = settings or Settings.from_env()
    pool = Pool(cfg)
    ai = cloud_ai.Config.from_env()
    accounts = cloud_accounts.Config.from_env()

    @asynccontextmanager
    async def lifespan(app):
        async def reap():
            while True:
                await asyncio.sleep(20)
                pool.cleanup()
        task = asyncio.create_task(reap())
        try:
            yield
        finally:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
            pool.close()

    app = FastAPI(title="RepoMind AI Cloud Demo", version=VERSION, docs_url=None, redoc_url=None,
                  openapi_url=None, lifespan=lifespan)
    app.add_middleware(Guard, pool=pool)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlsplit(cfg.origin).hostname])
    app.state.pool = pool

    @app.exception_handler(RequestValidationError)
    async def safe_validation(request, exc):
        if request.url.path.startswith(("/api/cloud/ai/", "/api/cloud/account/")):
            return JSONResponse({"detail":"Invalid private request."}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    def ai_guest(request):
        guest = pool.resolve(request.cookies.get(COOKIE))
        if not guest:
            raise HTTPException(401, "Temporary workspace expired.")
        return guest

    def require_ai():
        if ai is None:
            raise HTTPException(403, "Invited AI beta is not enabled.")
        return ai

    @app.get("/api/cloud/ai/status")
    async def ai_status(request: Request):
        guest = ai_guest(request)
        return {"enabled": ai is not None, "signed_in": bool(ai and guest.ai_token),
                "questions": cloud_ai.QUESTIONS, "model": ai.model if ai else None,
                "global_daily_limit": ai.global_day if ai else None,
                "user_daily_limit": ai.user_day if ai else None, "minimum_seconds_between_calls": 60,
                "daily_reset_at": cloud_ai.next_reset()}

    @app.post("/api/cloud/ai/login")
    async def ai_login(request: Request, body: cloud_ai.Login):
        settings = require_ai()
        guest = ai_guest(request)
        if not body.eligible:
            raise HTTPException(403, "Eligibility confirmation is required.")
        if not pool.logins.take(5, 60) or not guest.logins.take(3, 60):
            raise HTTPException(429, "Sign-in limit reached. Retry in a minute.")
        guest.ai_token = guest.ai_uid = None
        token, uid = await run_in_threadpool(cloud_ai.login, settings, body.email, body.password)
        guest.ai_token, guest.ai_uid = token, uid
        return {"signed_in": True}

    @app.post("/api/cloud/ai/logout")
    async def ai_logout(request: Request):
        guest = ai_guest(request)
        guest.ai_token = guest.ai_uid = None
        return {"signed_in": False}

    @app.post("/api/cloud/ai/ask/{repo_id}")
    async def ai_ask(request: Request, repo_id: int, body: cloud_ai.Ask):
        settings = require_ai()
        guest = ai_guest(request)
        if not guest.ai_token or not guest.ai_uid:
            raise HTTPException(403, "Sign in to an approved account.")
        if not body.eligible or not body.consent:
            raise HTTPException(403, "Eligibility and consent are required.")
        # Invalid/revoked identity clears the beta login. Transient upstream
        # verification failures preserve the login but still deny generation.
        token, account = guest.ai_token, guest.ai_uid
        try:
            uid = await run_in_threadpool(cloud_ai.identity, settings, token)
        except HTTPException as exc:
            if exc.status_code == 403 and guest.ai_token == token:
                guest.ai_token = guest.ai_uid = None
            raise
        if guest.ai_token != token or guest.ai_uid != account:
            raise HTTPException(403, "Account changed. Sign in again.")
        if uid != account:
            guest.ai_token = guest.ai_uid = None
            raise HTTPException(403, "Account changed. Sign in again.")
        return await run_in_threadpool(search_api.run, cloud_ai.answer, settings, uid, repo_id, body)

    # Only allowlist read-only analysis and repository-local deletion.
    # Cloud-specific upload/refresh enforce smaller limits than the local routes.
    for r in repositories.router.routes:
        if (r.path == "/api/repositories" and "GET" in r.methods) or (r.path in {
            "/api/repositories/{repo_id}", "/api/repositories/{repo_id}/files",
            "/api/repositories/{repo_id}/files/{file_id}", "/api/repositories/{repo_id}/dependencies"}):
            app.router.routes.append(r)
    for router in (architecture.router, impact.router, technical_debt.router, security.router,
                   risk_api.router, workspace.router):
        app.include_router(router)

    @app.get("/api/health")
    def health():
        return {"status":"ok", "service":"RepoMind AI Cloud Demo", "version":VERSION}

    @app.get("/api/cloud/session")
    async def get_session(request: Request):
        guest = pool.resolve(request.cookies.get(COOKIE))
        if not guest: raise HTTPException(401, "Start a temporary workspace.")
        return session_info(guest, cfg)

    @app.post("/api/cloud/session", status_code=201)
    async def start_session(request: Request, response: Response):
        token = request.cookies.get(COOKIE)
        guest = pool.resolve(token)
        if guest is None:
            # Small local DB setup; runs synchronously so capacity accounting is atomic.
            token, guest = pool.create()
        cookie(response, token, cfg, guest.expires - monotonic())
        return session_info(guest, cfg)

    @app.delete("/api/cloud/session", status_code=204)
    async def close_session(request: Request):
        token = request.cookies.get(COOKIE)
        guest = pool.sessions.get(token) if token else None
        if guest and guest.active:
            raise HTTPException(409, "Wait for the current operation to finish.")
        if guest: pool.drop(token)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/", secure=cfg.secure_cookie, httponly=True, samesite="strict")
        return response

    @app.get("/api/system/status")
    def status():
        with closing(store.connect()) as db:
            total = db.execute("SELECT COUNT(*) FROM repositories").fetchone()[0]
        try: ml_risk.load_model(); model = True
        except ml_risk.RiskError: model = False
        try: research.load_report(); report = True
        except research.ResearchError: report = False
        return {"version":VERSION,"mode":"temporary_public_demo","database":"ready","repositories":total,
                "indexed_repositories":total,"frontend_built":local_server.frontend_ready(),
                "ml_model_ready":model,"synthetic_report_current":report,"ollama":"disabled",
                "public_hosting_supported":True}

    def ensure_capacity():
        if len(store.list_repositories()) >= MAX_REPOS:
            raise HTTPException(409, "Two repositories per temporary workspace. Delete one first.")

    @app.post("/api/repositories/github", status_code=201)
    async def import_github(body: repositories.GitHubImport):
        # Rate limit on event loop (globally across sessions). Rejected attempts count too.
        if not pool.imports.take(6, 60):
            raise HTTPException(429, "Cloud GitHub import limit reached. Try again in a minute.")
        def import_work():
            ensure_capacity()
            try:
                raw, name, url = fetch_public(body.url)
                result = cloud_scan(raw, strip_root=True)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            return store.save_scan(name, result, "github", url)
        return await run_in_threadpool(import_work)

    async def read_public_zip(request: Request):
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/zip":
            raise HTTPException(415, "Only application/zip archive bodies are accepted.")
        if request.headers.get("x-repomind-public-source") != "1":
            raise HTTPException(403, "Confirm permission to upload public source without secrets.")
        encoded = request.headers.get("x-repomind-archive-name", "")
        if not encoded or len(encoded) > 800:
            raise HTTPException(400, "Provide a ZIP filename.")
        filename = unquote(encoded).replace("\\", "/").rsplit("/", 1)[-1]
        if not filename.lower().endswith(".zip"):
            raise HTTPException(400, "Choose a .zip archive.")
        name = re.sub(r"[^\w .-]", "_", filename[:-4])[:180].strip() or "Public ZIP"
        return name, await request.body()

    def scan_public_zip(raw):
        try:
            return cloud_scan(raw)
        except (ValueError, BadZipFile, RuntimeError, NotImplementedError, OSError):
            raise HTTPException(400, "Invalid ZIP or archive exceeds cloud safety limits.") from None

    def snapshot_bytes(repo_id: int):
        # Portable indexed snapshot only. Never exports the workspace DB, tokens,
        # original excluded files, provider credentials, or research metadata.
        with closing(store.connect()) as db:
            db.execute("BEGIN")
            if not db.execute("SELECT 1 FROM repositories WHERE id=?", (repo_id,)).fetchone():
                raise HTTPException(404, "Repository not found.")
            rows = db.execute("SELECT path,content FROM source_files WHERE repository_id=? ORDER BY path", (repo_id,)).fetchall()
        if not rows:
            raise HTTPException(409, "No indexed source to export.")
        out = BytesIO()
        with ZipFile(out, "w", compression=ZIP_STORED) as archive:
            for row in rows:
                archive.writestr(row["path"], row["content"].encode("utf-8"))
        payload = out.getvalue()
        if len(payload) > MAX_ARCHIVE:
            raise HTTPException(413, "Indexed snapshot exceeds the portable ZIP limit.")
        return payload

    @app.get("/api/repositories/{repo_id}/snapshot.zip")
    def export_snapshot(repo_id: int):
        return Response(snapshot_bytes(repo_id), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="repomind-indexed-snapshot.zip"'})

    def account_config():
        if accounts is None:
            raise HTTPException(403, "Cloud account storage is not enabled.")
        return accounts

    async def account_identity(request):
        conf = account_config()
        guest = ai_guest(request)
        token, uid = guest.account_token, guest.account_uid
        if not token or not uid:
            raise HTTPException(403, "Sign in to your storage account first.")
        try:
            verified = await run_in_threadpool(cloud_accounts.identity, conf, token)
        except HTTPException as exc:
            if exc.status_code == 403 and guest.account_token == token:
                guest.account_token = guest.account_uid = None
            raise
        if verified != uid or guest.account_token != token or guest.account_uid != uid:
            raise HTTPException(403, "Account changed. Sign in again.")
        return conf, uid

    @app.get("/api/cloud/account/status")
    async def account_status(request: Request):
        guest = ai_guest(request)
        return {"enabled":accounts is not None,"signup_enabled":bool(accounts and accounts.signup),
                "signed_in":bool(accounts and guest.account_token),"max_copies":2,"max_archive_bytes":MAX_ARCHIVE}

    @app.post("/api/cloud/account/login")
    async def account_login(request: Request, body: cloud_accounts.Credentials):
        conf = account_config()
        guest = ai_guest(request)
        if not pool.logins.take(5,60) or not guest.logins.take(3,60):
            raise HTTPException(429,"Sign-in limit reached. Retry in a minute.")
        # Switching account in an existing workspace could expose another person's restored data.
        if guest.account_uid or len(store.list_repositories()):
            raise HTTPException(409,"Start a fresh empty workspace before signing in to a storage account.")
        token, uid = await run_in_threadpool(cloud_accounts.login,conf,body.email,body.password)
        guest.account_token, guest.account_uid = token, uid
        return {"signed_in":True}

    @app.post("/api/cloud/account/signup")
    async def account_signup(request: Request, body: cloud_accounts.Credentials):
        conf=account_config()
        guest=ai_guest(request)
        if not pool.logins.take(5,60) or not guest.logins.take(3,60):
            raise HTTPException(429,"Registration limit reached. Retry in a minute.")
        return await run_in_threadpool(cloud_accounts.signup,conf,body,cfg.origin)

    @app.get("/api/cloud/account/copies")
    async def account_list(request: Request):
        conf,uid=await account_identity(request)
        result=await run_in_threadpool(cloud_accounts.rpc,conf,uid,'list')
        return {"copies":result.get("copies",[])}

    @app.post("/api/cloud/account/save/{repo_id}",status_code=201)
    async def account_save(request:Request,repo_id:int,body:cloud_accounts.Save):
        if not body.public_source:
            raise HTTPException(403,"Confirm permission for persistent public-source storage.")
        conf,uid=await account_identity(request)
        def work():
            repo=store.get_repository(repo_id)
            if repo is None: raise HTTPException(404,"Repository not found.")
            return cloud_accounts.save(conf,uid,repo['name'],snapshot_bytes(repo_id))
        return await run_in_threadpool(work)

    @app.post("/api/cloud/account/restore/{saved_id}",status_code=201)
    async def account_restore(request:Request,saved_id:UUID,body:cloud_accounts.Save):
        if not body.public_source:
            raise HTTPException(403,"Confirm public-source restore.")
        if not pool.imports.take(6,60): raise HTTPException(429,"Cloud import limit reached.")
        conf,uid=await account_identity(request)
        def work():
            ensure_capacity()
            name,raw=cloud_accounts.retrieve(conf,uid,saved_id)
            return store.save_scan(name,scan_public_zip(raw),"zip")
        return await run_in_threadpool(work)

    @app.delete("/api/cloud/account/copies/{saved_id}",status_code=204)
    async def account_delete(request:Request,saved_id:UUID):
        conf,uid=await account_identity(request)
        await run_in_threadpool(cloud_accounts.rpc,conf,uid,'delete',p_id=str(saved_id))
        return Response(status_code=204)

    @app.get("/api/repositories/{repo_id}/browser-chunks")
    def browser_chunks(repo_id:int):
        # Bounded existing lexical chunk metadata; no external network call or server-side inference.
        with closing(store.connect()) as db:
            db.execute("BEGIN")
            info=search_api.run(code_search.state,db,repo_id,search_api.run(code_search.snapshot,db,repo_id))
            if not info['ready']: raise HTTPException(409,"Build the lexical index first.")
            if info['chunk_count']>256 or info.get('cap_reached'):
                raise HTTPException(409,"Browser dense search supports up to 256 chunks. Use lexical search for larger repositories.")
            rows=db.execute("SELECT chunk_no,file_id,path,language,start_line,end_line,symbols,excerpt,truncated,terms,term_count FROM code_search_chunks WHERE repository_id=? ORDER BY chunk_no",(repo_id,)).fetchall()
            chunks=[]
            for row in rows:
                c=dict(row)
                c['symbols']=json.loads(c['symbols']);c['terms']=json.loads(c['terms']);c['truncated']=bool(c['truncated'])
                chunks.append(c)
        return {"repository_id":repo_id,"scanned_at":info['scanned_at'],"built_at":info['built_at'],"chunks":chunks}

    @app.post("/api/repositories/upload", status_code=201)
    async def upload_zip(request: Request):
        name, raw = await read_public_zip(request)
        def work():
            ensure_capacity()
            result = scan_public_zip(raw)
            return store.save_scan(name, result, "zip")
        return await run_in_threadpool(work)

    @app.post("/api/repositories/{repo_id}/replace")
    async def replace_zip(repo_id: int, request: Request):
        name, raw = await read_public_zip(request)
        def work():
            if store.get_repository(repo_id) is None:
                raise HTTPException(404, "Repository not found.")
            result = scan_public_zip(raw)
            return store.save_scan(name, result, "zip", repo_id=repo_id)
        return await run_in_threadpool(work)

    @app.post("/api/repositories/{repo_id}/refresh")
    async def refresh_github(repo_id: int):
        if not pool.imports.take(6, 60):
            raise HTTPException(429, "Cloud import limit reached. Retry in a minute.")
        def work():
            repo = store.get_repository(repo_id)
            if repo is None:
                raise HTTPException(404, "Repository not found.")
            if repo["source_type"] != "github":
                raise HTTPException(400, "Only GitHub snapshots can be refreshed.")
            try:
                raw, name, url = fetch_public(repo["source_url"])
                result = cloud_scan(raw, strip_root=True)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from None
            return store.save_scan(name, result, "github", url, repo_id)
        return await run_in_threadpool(work)

    @app.post("/api/cloud/demo", status_code=201)
    def load_demo():
        ensure_capacity()
        if not DEMO.is_file(): raise HTTPException(503, "Demo archive unavailable.")
        result = cloud_scan(DEMO.read_bytes())
        return store.save_scan("RepoMind-Integration-Demo", result, "zip")

    @app.get("/api/repositories/{repo_id}/search-index")
    def index_status(repo_id: int):
        return search_api.run(code_search.status, repo_id)

    @app.post("/api/repositories/{repo_id}/search-index")
    def build_index(repo_id: int, body: search_api.BuildRequest):
        if body.with_embeddings: raise HTTPException(403, "Server supports lexical search; build browser embeddings in Code Search.")
        return search_api.run(code_search.build, repo_id, False)

    @app.post("/api/repositories/{repo_id}/search")
    def search(repo_id: int, body: search_api.SearchRequest):
        if body.mode != "lexical": raise HTTPException(403, "Server supports lexical search; build browser embeddings in Code Search.")
        return search_api.run(code_search.search, repo_id, body.query, "lexical", body.limit, body.language, body.path_prefix)

    @app.get("/api/search/embedding-status")
    def embeddings():
        return {"available":False,"model":"all-minilm","message":"Server embeddings are disabled; optional browser embeddings are available in Code Search."}

    @app.get("/api/assistant/status")
    def provider():
        return {"available":False,"models":[{"name":name,"installed":False} for name in rag_assistant.MODELS],
                "message":"Generation is disabled. Evidence-only lexical retrieval is available."}

    @app.post("/api/repositories/{repo_id}/assistant/ask")
    def ask(repo_id: int, body: AskRequest):
        if not body.evidence_only or body.retrieval_mode != "lexical":
            raise HTTPException(403, "Cloud demo only allows evidence-only lexical retrieval.")
        return search_api.run(rag_assistant.ask, repo_id, body.question, "lexical", body.model, body.source_count,
                              True, body.language, body.path_prefix)

    @app.get("/api/research/synthetic")
    def synthetic():
        try: return research.load_report()
        except research.ResearchError as exc: raise HTTPException(exc.status, exc.message) from None

    @app.get("/", include_in_schema=False)
    @app.head("/", include_in_schema=False)
    def index():
        return local_server.root_document()

    @app.get("/assets/{path:path}", include_in_schema=False)
    @app.head("/assets/{path:path}", include_in_schema=False)
    def assets(path: str):
        return local_server.asset_file(path)

    return app
