from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from uuid import UUID

class PlanBase(BaseModel):
    amount_cap_paise: int = Field(le=1000000) # Max 10,000 INR
    duration_days: int = Field(le=90)
    billing_trigger: str
    debit_rule: str
    human_summary: str

class PlanCreate(PlanBase):
    user_id: str

class PlanResponse(PlanBase):
    plan_id: UUID
    user_id: str
    status: str
    approved_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True

class ApprovalRequest(BaseModel):
    confirmation_token: str
