from fastapi import APIRouter, HTTPException
from app.services.workspace_report import report

router=APIRouter(prefix="/api",tags=["workspace report"])

@router.get("/repositories/{repo_id}/workspace-report")
def repository_report(repo_id:int):
    result=report(repo_id)
    if result is None:raise HTTPException(404,"Repository not found.")
    if not result["indexed"]:raise HTTPException(409,"Reindex the repository before generating a workspace report.")
    return result
