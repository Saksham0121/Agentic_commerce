from typing import TypedDict, Optional, List, Dict, Any, Tuple
from langgraph.graph import StateGraph, END
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage

class NegotiationState(TypedDict):
    messages: List[BaseMessage]
    slots: Dict[str, Any]
    missing_slots: List[str]
    plan_ready: bool
    validation_error: Optional[str]

required_fields = {"amount_cap_paise", "duration_days", "billing_trigger", "debit_rule", "human_summary"}

def extract_node(state: NegotiationState) -> Dict:
    # Here we would call the LLM with a forced tool call to `record_slots`
    # For now, we mock the extraction based on the latest message or return existing slots
    # Mocking LLM extraction
    return {"slots": state.get("slots", {})}

def check_completeness_node(state: NegotiationState) -> Dict:
    slots = state.get("slots", {})
    missing_slots = list(required_fields - set(slots.keys()))
    return {"missing_slots": missing_slots}

def respond_node(state: NegotiationState) -> Dict:
    # If missing slots, ask for them. If validation error, explain and ask again.
    missing_slots = state.get("missing_slots", [])
    validation_error = state.get("validation_error")
    
    if validation_error:
        msg = f"I cannot accept that plan: {validation_error}. Let's adjust."
    elif missing_slots:
        msg = f"I still need to know: {', '.join(missing_slots)}."
    else:
        msg = "Are you ready to proceed?"
        
    messages = state.get("messages", []) + [AIMessage(content=msg)]
    return {"messages": messages}

def validate(slots: dict) -> Tuple[bool, Optional[str]]:
    if slots.get("amount_cap_paise", 0) > 1_000_000:
        return False, "Amount exceeds ₹10,000 UPI Reserve Pay limit"
    if slots.get("duration_days", 0) > 90:
        return False, "Duration exceeds 90-day mandate limit"
    if slots.get("billing_trigger") not in ("usage", "calendar", "milestone"):
        return False, "Unknown billing trigger"
    return True, None

def validate_node(state: NegotiationState) -> Dict:
    slots = state.get("slots", {})
    is_valid, error = validate(slots)
    
    if not is_valid:
        return {"validation_error": error, "plan_ready": False}
    return {"validation_error": None, "plan_ready": True}

def should_continue(state: NegotiationState):
    if state.get("missing_slots"):
        return "respond"
    return "validate"

def handle_validation_result(state: NegotiationState):
    if not state.get("plan_ready"):
        return "respond"
    return END

graph = StateGraph(NegotiationState)

graph.add_node("extract", extract_node)
graph.add_node("check_completeness", check_completeness_node)
graph.add_node("respond", respond_node)
graph.add_node("validate", validate_node)

graph.set_entry_point("extract")
graph.add_edge("extract", "check_completeness")
graph.add_conditional_edges("check_completeness", should_continue, {"respond": "respond", "validate": "validate"})
graph.add_conditional_edges("validate", handle_validation_result, {"respond": "respond", END: END})
graph.add_edge("respond", END)

negotiation_app = graph.compile()
