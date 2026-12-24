from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.impact import analyze_repository_change

router = APIRouter(prefix="/api/repositories", tags=["impact"])


class ImpactRequest(BaseModel):
    changed_paths: list[Annotated[str, Field(min_length=1, max_length=700)]] = Field(min_length=1, max_length=20)
    change_type: Literal["implementation", "interface", "deletion", "documentation"] = "implementation"
    max_depth: int | None = Field(default=None, ge=1, le=50)
    expected_scanned_at: str | None = Field(default=None, max_length=100)


@router.post("/{repo_id}/impact")
def simulate_impact(repo_id: int, body: ImpactRequest):
    try:
        result = analyze_repository_change(repo_id, body.changed_paths, body.change_type, body.max_depth, body.expected_scanned_at)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Repository not found")
    if not result["indexed"]:
        raise HTTPException(409, "This repository requires source indexing first.")
    if result.get("stale"):
        raise HTTPException(409, "Repository snapshot changed. Reload the file list and run the simulation again.")
    return result
