from typing import Literal
from fastapi import APIRouter, HTTPException
from app.services.technical_debt import analyze_repository

router=APIRouter(prefix="/api/repositories",tags=["technical debt"])

@router.get("/{repo_id}/technical-debt")
def technical_debt(repo_id:int,profile:Literal["balanced","strict"]="balanced"):
    result=analyze_repository(repo_id,profile)
    if result is None:
        raise HTTPException(404,"Repository not found")
    if not result["indexed"]:
        raise HTTPException(409,"This repository requires source indexing first.")
    return result
