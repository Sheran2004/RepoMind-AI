from typing import Annotated, Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from app.services import ml_risk as ml

router=APIRouter(prefix="/api",tags=["ML change-risk experiment"])

class PredictionRequest(BaseModel):
    changed_paths:list[Annotated[str,Field(min_length=1,max_length=700)]]=Field(min_length=1,max_length=20)
    change_type:Literal["implementation","interface","deletion","documentation"]="implementation"
    expected_scanned_at:str|None=Field(default=None,max_length=100)

@router.get("/ml-risk/model")
def model():
    try:return ml.model_info()
    except ml.RiskError as exc:raise HTTPException(exc.status,exc.message) from None

@router.post("/repositories/{repo_id}/ml-risk/predict")
def predict(repo_id:int,body:PredictionRequest):
    try:return ml.predict(repo_id,body.changed_paths,body.change_type,body.expected_scanned_at)
    except ml.RiskError as exc:raise HTTPException(exc.status,exc.message) from None
