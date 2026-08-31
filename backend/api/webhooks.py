from fastapi import APIRouter, Request, Response, HTTPException
import hmac
import hashlib
from backend.core.config import settings
from backend.core.db import db
import json

router = APIRouter()

@router.post("/webhooks/razorpay")
async def razorpay_webhook(request: Request):
    signature = request.headers.get("X-Razorpay-Signature")
    if not signature:
        return Response(status_code=400)

    body = await request.body()
    expected = hmac.new(settings.WEBHOOK_SECRET.encode(), body, hashlib.sha256).hexdigest()
    
    if not hmac.compare_digest(signature, expected):
        # Log failed signature
        await db.pool.execute(
            "INSERT INTO webhook_events (event_id, razorpay_event_id, event_type, payload_json, verified_signature) VALUES ($1, $2, $3, $4, $5)",
            "failed_" + str(hash(body)), "failed_" + str(hash(body)), "unknown", body.decode(), False
        )
        return Response(status_code=400)

    try:
        payload = json.loads(body)
        event_id = payload.get("id", "evt_unknown")
        event_type = payload.get("event", "unknown")
        
        # Deduplicate
        try:
            await db.pool.execute(
                "INSERT INTO webhook_events (event_id, razorpay_event_id, event_type, payload_json, verified_signature) VALUES ($1, $2, $3, $4, $5)",
                event_id, event_id, event_type, json.dumps(payload), True
            )
        except Exception as e:
            # Assume unique violation
            return Response(status_code=200)

        # Process event
        if event_type == "mandate.confirmed":
            mandate_id = payload.get("payload", {}).get("mandate", {}).get("entity", {}).get("id")
            if mandate_id:
                await db.pool.execute("UPDATE mandates SET status = 'ACTIVE' WHERE mandate_id = $1", mandate_id)
                # We would also push to WebSocket here
                
    except Exception as e:
        print(f"Webhook error: {e}")
        
    # Always return 200 once recorded
    return Response(status_code=200)
