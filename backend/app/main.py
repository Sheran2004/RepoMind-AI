from contextlib import asynccontextmanager, closing
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app import store
from app.services import code_search, research, ml_risk, local_server
from app.api.code_search import router as search_router
from app.api.rag_assistant import router as assistant_router
from app.api.ml_risk import router as ml_router
from app.api.research import router as research_router
from app.api.repositories import router as repositories_router
from app.api.architecture import router as architecture_router
from app.api.impact import router as impact_router
from app.api.technical_debt import router as debt_router
from app.api.security import router as security_router
from app.api.workspace import router as workspace_router

VERSION="1.0.0"
ORIGINS=["http://localhost:5173","http://127.0.0.1:5173","http://localhost:8002","http://127.0.0.1:8002"]
BODY_LIMIT=16*1024*1024

@asynccontextmanager
async def lifespan(app: FastAPI):
    store.initialize()
    code_search.initialize()
    research.initialize()
    yield

class BoundedBody:
    """Bound the actual ASGI streaming upload, not only Content-Length."""
    def __init__(self,app):self.app=app
    async def __call__(self,scope,receive,send):
        if scope["type"]!="http" or scope["method"] not in {"POST","PUT","PATCH","DELETE"}:
            return await self.app(scope,receive,send)
        data=bytearray()
        while True:
            msg=await receive()
            if msg["type"]=="http.disconnect":return
            if msg["type"]!="http.request":continue
            chunk=msg.get("body",b"")
            if len(data)+len(chunk)>BODY_LIMIT:
                return await JSONResponse({"detail":"Request exceeds 16 MiB"},status_code=413)(scope,receive,send)
            data.extend(chunk)
            if not msg.get("more_body",False):break
        replayed=False
        async def replay():
            nonlocal replayed
            if not replayed:
                replayed=True
                return {"type":"http.request","body":bytes(data),"more_body":False}
            return await receive()
        await self.app(scope,replay,send)

app=FastAPI(title="RepoMind AI API",version=VERSION,lifespan=lifespan)
app.add_middleware(BoundedBody)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"])
app.add_middleware(CORSMiddleware,allow_origins=ORIGINS,allow_credentials=False,allow_methods=["GET","POST","DELETE"],allow_headers=["*"])

@app.middleware("http")
async def localhost_guard(request:Request,call_next):
    length=request.headers.get("content-length")
    origin=request.headers.get("origin")
    response=None
    if request.method in {"POST","PUT","PATCH","DELETE"} and length is not None:
        try:
            n=int(length)
            if n<0:raise ValueError()
            if n>BODY_LIMIT:response=JSONResponse({"detail":"Request exceeds 16 MiB"},status_code=413)
        except ValueError:
            response=JSONResponse({"detail":"Invalid Content-Length"},status_code=400)
    if response is None and request.method not in {"GET","HEAD","OPTIONS"} and origin and origin not in ORIGINS:
        response=JSONResponse({"detail":"Origin not allowed"},status_code=403)
    if response is None:response=await call_next(request)
    response.headers["X-Content-Type-Options"]="nosniff"
    response.headers["Referrer-Policy"]="no-referrer"
    response.headers["X-Frame-Options"]="DENY"
    if request.url.path.startswith("/api/") or request.url.path=="/":
        response.headers["Cache-Control"]="no-store"
    return response

for router in (repositories_router,architecture_router,impact_router,debt_router,security_router,search_router,assistant_router,ml_router,research_router,workspace_router):
    app.include_router(router)

@app.get("/api/health")
def health():
    return {"status":"ok","service":"RepoMind AI","version":VERSION}

@app.get("/api/system/status")
def system_status():
    with closing(store.connect()) as db:
        total=db.execute("SELECT COUNT(*) FROM repositories").fetchone()[0]
        indexed=db.execute("SELECT COUNT(*) FROM repo_snapshots").fetchone()[0]
    try:ml_risk.load_model();model=True
    except ml_risk.RiskError:model=False
    try:research.load_report();report=True
    except research.ResearchError:report=False
    return {"version":VERSION,"mode":"local_single_user","database":"ready","repositories":total,"indexed_repositories":indexed,
            "frontend_built":local_server.frontend_ready(),"ml_model_ready":model,"synthetic_report_current":report,
            "ollama":"optional_not_probed","public_hosting_supported":False}

@app.get("/",include_in_schema=False)
@app.head("/",include_in_schema=False)
def frontend():
    return local_server.root_document()

@app.get("/assets/{path:path}",include_in_schema=False)
@app.head("/assets/{path:path}",include_in_schema=False)
def frontend_assets(path:str):
    return local_server.asset_file(path)
