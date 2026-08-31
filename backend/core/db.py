import asyncpg
from redis.asyncio import Redis
from backend.core.config import settings

class Database:
    def __init__(self):
        self.pool = None

    async def connect(self):
        self.pool = await asyncpg.create_pool(dsn=settings.DATABASE_URL)

    async def disconnect(self):
        if self.pool:
            await self.pool.close()

db = Database()

class RedisCache:
    def __init__(self):
        self.client = None

    async def connect(self):
        self.client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
    
    async def disconnect(self):
        if self.client:
            await self.client.close()

redis_cache = RedisCache()
