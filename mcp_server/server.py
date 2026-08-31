import asyncio
import os
import json
import hashlib
from mcp.server import Server
import mcp.types as types
from dotenv import load_dotenv
import asyncpg
from redis.asyncio import Redis

load_dotenv()

app = Server("agentic-commerce-mcp")

# Global connections for MCP server
db_pool = None
redis_client = None

async def init_connections():
    global db_pool, redis_client
    db_url = os.getenv("DATABASE_URL", "postgresql://admin:password@localhost:5432/agentic_commerce")
    redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    db_pool = await asyncpg.create_pool(db_url)
    redis_client = Redis.from_url(redis_url, decode_responses=True)

async def idempotent_call(key: str, payload: dict, operation_name: str, fn):
    payload_hash = hash(json.dumps(payload, sort_keys=True))
    
    # Check cache
    cached_query = "SELECT request_hash, response_json FROM idempotency_cache WHERE key = $1"
    cached = await db_pool.fetchrow(cached_query, key)
    if cached:
        if cached['request_hash'] != payload_hash:
            return {"error": "Idempotency key reused with different payload"}
        return json.loads(cached['response_json'])

    # Acquire lock
    lock_key = f"lock:{key}"
    lock_acquired = await redis_client.set(lock_key, "1", nx=True, ex=30)
    if not lock_acquired:
        return {"error": "Concurrent request in flight for this key, retry shortly"}

    try:
        # Execute the actual function
        response = await fn(payload, key)
        
        # Publish to dev console event stream
        await redis_client.publish("console_events", json.dumps({
            "ts": asyncio.get_event_loop().time() * 1000,
            "source": "mcp_bridge",
            "type": "tool_call",
            "tool": operation_name,
            "payload": {
                "request": payload,
                "response": response,
                "idempotency_key": key
            }
        }))
        
        # Store in db cache
        insert_cache = "INSERT INTO idempotency_cache (key, request_hash, response_json, expires_at) VALUES ($1, $2, $3, NOW() + INTERVAL '1 day')"
        await db_pool.execute(insert_cache, key, payload_hash, json.dumps(response))
        return response
    finally:
        await redis_client.delete(lock_key)

async def mock_create_mandate(payload, key):
    plan_id = payload["plan_id"]
    # Check plan status
    plan = await db_pool.fetchrow("SELECT amount_cap_paise, duration_days, status, user_id FROM plans WHERE plan_id = $1", plan_id)
    if not plan or plan['status'] != 'APPROVED':
        return {"error": "Plan not approved"}
        
    existing = await db_pool.fetchrow("SELECT mandate_id FROM mandates WHERE plan_id = $1", plan_id)
    if existing:
        return {"mandate_id": existing['mandate_id'], "status": "existing"}

    # Mock razorpay response
    mandate_id = f"mandate_mock_{key[:8]}"
    
    await db_pool.execute(
        "INSERT INTO mandates (mandate_id, plan_id, upi_vpa, blocked_amount_paise, status) VALUES ($1, $2, $3, $4, $5)",
        mandate_id, plan_id, "mock@upi", plan['amount_cap_paise'], "PENDING"
    )
    await db_pool.execute("UPDATE plans SET status = 'EXECUTING' WHERE plan_id = $1", plan_id)
    return {"mandate_id": mandate_id, "status": "created_pending_upi_approval"}

async def mock_capture_debit(payload, key):
    mandate_id = payload["mandate_id"]
    amount = payload["amount_paise"]
    usage_ref = payload["usage_reference"]
    
    mandate = await db_pool.fetchrow("SELECT blocked_amount_paise, status FROM mandates WHERE mandate_id = $1", mandate_id)
    if not mandate or mandate['status'] != 'ACTIVE':
        return {"error": "Mandate not active"}
        
    # Debit mock logic
    debit_id = f"debit_mock_{key[:8]}"
    await db_pool.execute(
        "INSERT INTO debits (debit_id, mandate_id, amount_paise, usage_reference, idempotency_key, status) VALUES ($1, $2, $3, $4, $5, $6)",
        debit_id, mandate_id, amount, usage_ref, key, "captured"
    )
    return {"debit_id": debit_id, "status": "captured"}

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    if db_pool is None:
        await init_connections()
        
    if name == "create_mandate":
        res = await idempotent_call(arguments["idempotency_key"], {"plan_id": arguments["plan_id"]}, "create_mandate", mock_create_mandate)
        return [types.TextContent(type="text", text=json.dumps(res))]
        
    elif name == "capture_partial_debit":
        res = await idempotent_call(arguments["idempotency_key"], arguments, "capture_partial_debit", mock_capture_debit)
        return [types.TextContent(type="text", text=json.dumps(res))]
        
    elif name == "check_mandate_status":
        if db_pool is None:
            await init_connections()
        mandate_id = arguments["mandate_id"]
        mandate = await db_pool.fetchrow("SELECT status, blocked_amount_paise FROM mandates WHERE mandate_id = $1", mandate_id)
        return [types.TextContent(type="text", text=json.dumps(dict(mandate) if mandate else {"error": "not found"}))]

    return [types.TextContent(type="text", text=f"Unknown tool {name}")]

@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="create_mandate",
            description="Create a UPI mandate",
            inputSchema={
                "type": "object",
                "properties": {
                    "plan_id": {"type": "string"},
                    "idempotency_key": {"type": "string"}
                },
                "required": ["plan_id", "idempotency_key"]
            }
        ),
        types.Tool(
            name="capture_partial_debit",
            description="Capture a partial debit against a mandate",
            inputSchema={
                "type": "object",
                "properties": {
                    "mandate_id": {"type": "string"},
                    "amount_paise": {"type": "integer"},
                    "usage_reference": {"type": "string"},
                    "idempotency_key": {"type": "string"}
                },
                "required": ["mandate_id", "amount_paise", "usage_reference", "idempotency_key"]
            }
        ),
        types.Tool(
            name="check_mandate_status",
            description="Check the status of a mandate",
            inputSchema={
                "type": "object",
                "properties": {
                    "mandate_id": {"type": "string"}
                },
                "required": ["mandate_id"]
            }
        )
    ]

async def main():
    await init_connections()
    from mcp.server.stdio import stdio_server
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )

if __name__ == "__main__":
    asyncio.run(main())
