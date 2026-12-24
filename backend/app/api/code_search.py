from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services import code_search as engine

router=APIRouter(prefix="/api",tags=["code retrieval"])

class BuildRequest(BaseModel):
    with_embeddings:bool=False

class SearchRequest(BaseModel):
    query:str=Field(min_length=1,max_length=500)
    mode:Literal["lexical","semantic","hybrid"]="lexical"
    limit:int=Field(default=10,ge=1,le=30)
    language:str|None=Field(default=None,max_length=50)
    path_prefix:str|None=Field(default=None,max_length=200)

def run(fn,*args):
    try:return fn(*args)
    except engine.SearchError as exc:raise HTTPException(exc.status,exc.message) from None

@router.get("/search/embedding-status")
def embedding_status():
    return engine.embedding_status()

@router.get("/repositories/{repo_id}/search-index")
def index_status(repo_id:int):
    return run(engine.status,repo_id)

@router.post("/repositories/{repo_id}/search-index")
def build_index(repo_id:int,body:BuildRequest):
    return run(engine.build,repo_id,body.with_embeddings)

@router.post("/repositories/{repo_id}/search")
def search(repo_id:int,body:SearchRequest):
    return run(engine.search,repo_id,body.query,body.mode,body.limit,body.language,body.path_prefix)
