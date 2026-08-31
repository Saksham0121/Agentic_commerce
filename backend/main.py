import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from backend.core.db import db, redis_cache

load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: connect to db, redis
    await db.connect()
    await redis_cache.connect()
    yield
    # Shutdown: close connections
    await db.disconnect()
    await redis_cache.disconnect()

app = FastAPI(title="Agentic Commerce Backend", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # For demo purposes
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/health")
async def health_check():
    return {"status": "ok"}

from backend.api import chat, plans, webhooks, console

app.include_router(chat.router, prefix="/api")
app.include_router(plans.router, prefix="/api")
app.include_router(webhooks.router, prefix="/api")
app.include_router(console.router)
