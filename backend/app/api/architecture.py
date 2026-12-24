from fastapi import APIRouter, HTTPException

from app.services.architecture import get_architecture

router = APIRouter(prefix="/api/repositories", tags=["architecture"])


@router.get("/{repo_id}/architecture")
def architecture(repo_id: int):
    result = get_architecture(repo_id)
    if result is None:
        raise HTTPException(404, "Repository not found")
    if not result["indexed"]:
        raise HTTPException(409, "This repository was imported before source indexing. Reindex its original ZIP first.")
    return result
