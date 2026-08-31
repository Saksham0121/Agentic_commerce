from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Dict, Any
from backend.services.negotiation_agent import negotiation_app, NegotiationState
from langchain_core.messages import HumanMessage

router = APIRouter()

class ChatRequest(BaseModel):
    message: str
    session_id: str
    slots: Dict[str, Any] = {}

class ChatResponse(BaseModel):
    reply: str
    slots: Dict[str, Any]
    plan_ready: bool
    missing_slots: list[str]

@router.post("/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    initial_state = NegotiationState(
        messages=[HumanMessage(content=request.message)],
        slots=request.slots,
        missing_slots=[],
        plan_ready=False,
        validation_error=None
    )
    
    # Run the graph
    result = negotiation_app.invoke(initial_state)
    
    # Extract the last message from the result
    reply = ""
    if result.get("messages") and len(result["messages"]) > 0:
        reply = result["messages"][-1].content
        
    return ChatResponse(
        reply=reply,
        slots=result.get("slots", {}),
        plan_ready=result.get("plan_ready", False),
        missing_slots=result.get("missing_slots", [])
    )
