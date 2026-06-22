"""
Configuration module for the CAACE system using pydantic-settings.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict
import logging

logger = logging.getLogger(__name__)

class Settings(BaseSettings):
    """
    Application settings loaded from .env file and environment variables.
    """
    DATABASE_URL: str
    QDRANT_URL: str
    QDRANT_API_KEY: str = ""
    REDIS_URL: str
    RABBITMQ_URL: str
    
    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    COHERE_API_KEY: str = ""
    LANGSMITH_API_KEY: str = ""
    
    ENVIRONMENT: str = "dev"
    LOG_LEVEL: str = "INFO"
    
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
