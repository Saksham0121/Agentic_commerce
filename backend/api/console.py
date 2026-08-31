import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from backend.core.db import redis_cache

router = APIRouter()

@router.websocket("/ws/console")
async def console_ws(websocket: WebSocket):
    await websocket.accept()
    pubsub = redis_cache.client.pubsub()
    await pubsub.subscribe("console_events")
    
    try:
        async for message in pubsub.listen():
            if message["type"] == "message":
                event = json.loads(message["data"])
                # Redact logic could go here
                await websocket.send_json(event)
    except WebSocketDisconnect:
        await pubsub.unsubscribe("console_events")
    except Exception as e:
        print(f"WS Error: {e}")
        await pubsub.unsubscribe("console_events")
