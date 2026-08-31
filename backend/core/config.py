import os
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    PROJECT_NAME: str = "Agentic Commerce"
    DATABASE_URL: str = os.getenv("DATABASE_URL", "postgresql://admin:password@localhost:5432/agentic_commerce")
    REDIS_URL: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    WEBHOOK_SECRET: str = os.getenv("WEBHOOK_SECRET", "test_secret")

    class Config:
        env_file = ".env"

settings = Settings()
