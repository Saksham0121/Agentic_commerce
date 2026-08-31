import asyncio
import hashlib
from backend.core.db import db
from backend.services.execution_agent import execution_agent

async def process_usage_event(usage_event_id: str):
    # Fetch event
    event = await db.pool.fetchrow("SELECT mandate_id, units, processed FROM usage_events WHERE usage_event_id = $1", usage_event_id)
    if not event or event['processed']:
        return

    mandate = await db.pool.fetchrow("SELECT plan_id, blocked_amount_paise FROM mandates WHERE mandate_id = $1", event['mandate_id'])
    
    # Calculate dummy amount
    amount_due = event['units'] * 100 # 1 INR per unit
    
    # If insufficient, alert (mock)
    if amount_due > mandate['blocked_amount_paise']:
        await db.pool.execute("UPDATE plans SET status = 'INSUFFICIENT_BALANCE' WHERE plan_id = $1", mandate['plan_id'])
        return
        
    # Generate deterministic idempotency key
    key_str = f"{event['mandate_id']}:{usage_event_id}"
    idempotency_key = hashlib.sha256(key_str.encode()).hexdigest()[:36]
    
    # Simulate MCP call to capture debit
    # In real app: mcp_client.capture_partial_debit(...)
    
    print(f"Usage worker triggering capture_partial_debit with key {idempotency_key}")
    
    # Mark processed
    await db.pool.execute("UPDATE usage_events SET processed = TRUE WHERE usage_event_id = $1", usage_event_id)
