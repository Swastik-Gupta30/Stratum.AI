"""
PostgreSQL connection management module using asyncpg.
"""
import asyncpg
import logging
from typing import Optional, AsyncGenerator
from contextlib import asynccontextmanager

from src.config import settings

logger = logging.getLogger(__name__)

@asynccontextmanager
async def get_db_connection() -> AsyncGenerator[asyncpg.Connection, None]:
    """
    Async context manager that provides a direct database connection.
    This avoids event loop conflicts across Celery tasks.
    """
    conn = await asyncpg.connect(settings.DATABASE_URL)
    try:
        yield conn
    finally:
        await conn.close()

async def run_migration(filepath: str) -> None:
    """
    Reads and executes a SQL migration file.
    
    Args:
        filepath (str): Path to the SQL file.
    """
    logger.info(f"Running migration from {filepath}")
    with open(filepath, "r", encoding="utf-8") as f:
        sql = f.read()
    
    async with get_db_connection() as conn:
        await conn.execute(sql)
    logger.info(f"Migration {filepath} executed successfully.")

async def health_check() -> bool:
    """
    Checks the health of the database connection.
    
    Returns:
        bool: True if healthy, False otherwise.
    """
    try:
        async with get_db_connection() as conn:
            result = await conn.fetchval("SELECT 1")
            return result == 1
    except Exception as e:
        logger.error(f"PostgreSQL health check failed: {e}")
        return False
