from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services import rag_assistant as assistant
from app.services.code_search import SearchError

router=APIRouter(prefix="/api",tags=["repository AI assistant"])

class AskRequest(BaseModel):
    question:str=Field(min_length=1,max_length=500)
    retrieval_mode:Literal["lexical","semantic","hybrid"]="lexical"
    model:Literal["qwen2.5:1.5b","qwen2.5:3b"]="qwen2.5:1.5b"
    source_count:int=Field(default=4,ge=1,le=5)
    evidence_only:bool=False
    language:str|None=Field(default=None,max_length=50)
    path_prefix:str|None=Field(default=None,max_length=200)

@router.get("/assistant/status")
def status():
    return assistant.provider_status()

@router.post("/repositories/{repo_id}/assistant/ask")
def ask(repo_id:int,body:AskRequest):
    try:
        return assistant.ask(repo_id,body.question,body.retrieval_mode,body.model,body.source_count,body.evidence_only,body.language,body.path_prefix)
    except SearchError as exc:
        raise HTTPException(exc.status,exc.message) from None
