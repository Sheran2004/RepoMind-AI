from fastapi import APIRouter, HTTPException
from app.services.security import analyze_repository

router=APIRouter(prefix="/api/repositories",tags=["security review"])

@router.get("/{repo_id}/security")
def security_review(repo_id:int):
    report=analyze_repository(repo_id)
    if report is None:
        raise HTTPException(404,"Repository not found")
    if not report["indexed"]:
        raise HTTPException(409,"This repository requires source indexing first.")
    return report
