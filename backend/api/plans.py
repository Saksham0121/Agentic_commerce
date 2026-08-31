from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Dict, Any
from backend.core.db import db
import uuid
import datetime

router = APIRouter()

class PlanCreateRequest(BaseModel):
    user_id: str
    amount_cap_paise: int
    duration_days: int
    billing_trigger: str
    debit_rule: str
    human_summary: str

@router.post("/plans", response_model=Dict[str, Any])
async def create_plan(request: PlanCreateRequest):
    # Hard limits enforced server-side
    if request.amount_cap_paise > 1_000_000:
        raise HTTPException(status_code=400, detail="Amount exceeds limit")
    if request.duration_days > 90:
        raise HTTPException(status_code=400, detail="Duration exceeds limit")

    plan_id = uuid.uuid4()
    
    query = """
    INSERT INTO plans (plan_id, user_id, amount_cap_paise, duration_days, billing_trigger, debit_rule, human_summary, status)
    VALUES ($1, $2, $3, $4, $5, $6, $7, 'PENDING_APPROVAL')
    """
    await db.pool.execute(query, plan_id, request.user_id, request.amount_cap_paise, request.duration_days, request.billing_trigger, request.debit_rule, request.human_summary)
    
    return {"plan_id": str(plan_id), "status": "PENDING_APPROVAL", "confirmation_token": "demo_token_123"}

class PlanApproveRequest(BaseModel):
    confirmation_token: str

@router.post("/plans/{plan_id}/approve")
async def approve_plan(plan_id: str, request: PlanApproveRequest):
    if request.confirmation_token != "demo_token_123":
        raise HTTPException(status_code=403, detail="Invalid token")

    query = """
    UPDATE plans 
    SET status = 'APPROVED', approved_at = $1 
    WHERE plan_id = $2 AND status = 'PENDING_APPROVAL'
    """
    result = await db.pool.execute(query, datetime.datetime.now(datetime.timezone.utc), uuid.UUID(plan_id))
    
    if result == 'UPDATE 0':
        raise HTTPException(status_code=400, detail="Plan not found or not in PENDING_APPROVAL state")

    return {"status": "APPROVED"}

@router.post("/plans/{plan_id}/reject")
async def reject_plan(plan_id: str):
    query = """
    UPDATE plans 
    SET status = 'REJECTED' 
    WHERE plan_id = $1 AND status = 'PENDING_APPROVAL'
    """
    result = await db.pool.execute(query, uuid.UUID(plan_id))
    
    if result == 'UPDATE 0':
        raise HTTPException(status_code=400, detail="Plan not found or not in PENDING_APPROVAL state")

    return {"status": "REJECTED"}
