from typing import Annotated, Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StrictInt
from app.services import research as r, ml_risk as ml

router=APIRouter(prefix="/api/research",tags=["Research evaluation"])
class CaptureRequest(BaseModel):
    repository_id:Annotated[int,Field(gt=0)]
    changed_paths:list[Annotated[str,Field(min_length=1,max_length=700)]]=Field(min_length=1,max_length=20)
    expected_scanned_at:str=Field(min_length=1,max_length=100)
    change_type:Literal["implementation","interface","deletion","documentation"]
    group:str=Field(min_length=1,max_length=180)
    event_id:str=Field(min_length=1,max_length=180)
    baseline_ref:str=Field(min_length=1,max_length=300)
    attested:Literal[True]
class OutcomeRequest(BaseModel):
    label:Annotated[StrictInt,Field(ge=0,le=1)]
    observed_at:str=Field(min_length=1,max_length=100)
    before_evidence:str=Field(min_length=1,max_length=500)
    after_evidence:str=Field(min_length=1,max_length=500)
    verification_note:str=Field(min_length=1,max_length=1000)
    attested:Literal[True]

def handle(fn,*args):
    try:return fn(*args)
    except (r.ResearchError,ml.RiskError) as exc:raise HTTPException(exc.status,exc.message) from None

@router.get("/synthetic")
def synthetic():return handle(r.load_report)
@router.get("/observations")
def observations():return handle(r.records)
@router.get("/observed")
def observed():return handle(r.observed_report)
@router.post("/observations",status_code=201)
def capture(body:CaptureRequest):return handle(r.capture,body.model_dump())
@router.post("/observations/{record_id}/outcome")
def outcome(record_id:str,body:OutcomeRequest):return handle(r.complete,record_id,body.model_dump())
@router.delete("/observations/{record_id}")
def delete(record_id:str):
    handle(r.delete,record_id)
    return {"deleted":True}
