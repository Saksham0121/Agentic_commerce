import asyncio
import os
import httpx
from mcp.server import Server
import mcp.types as types
from dotenv import load_dotenv

load_dotenv()

app = Server("agentic-commerce-mcp")

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    # Placeholder for actual tool routing
    return [types.TextContent(type="text", text=f"Executed {name} with args {arguments}")]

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
        ),
        types.Tool(
            name="cancel_mandate",
            description="Cancel an active mandate",
            inputSchema={
                "type": "object",
                "properties": {
                    "mandate_id": {"type": "string"},
                    "reason": {"type": "string"},
                    "idempotency_key": {"type": "string"}
                },
                "required": ["mandate_id", "reason", "idempotency_key"]
            }
        )
    ]

async def main():
    from mcp.server.stdio import stdio_server
    async with stdio_server() as (read_stream, write_stream):
        await app.run(
            read_stream,
            write_stream,
            app.create_initialization_options()
        )

if __name__ == "__main__":
    asyncio.run(main())
