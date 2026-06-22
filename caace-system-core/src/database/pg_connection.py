"""
PostgreSQL connection management module using asyncpg.
"""
import asyncpg
import logging
from typing import Optional, AsyncGenerator
from contextlib import asynccontextmanager

from src.config import settings

logger = logging.getLogger(__name__)

_pool: Optional[asyncpg.Pool] = None

async def get_db_pool() -> asyncpg.Pool:
    """
    Initializes and returns the asyncpg connection pool.
    """
    global _pool
    if _pool is None:
        logger.info("Initializing PostgreSQL connection pool...")
        _pool = await asyncpg.create_pool(
            dsn=settings.DATABASE_URL,
            min_size=1,
            max_size=10
        )
        logger.info("PostgreSQL connection pool initialized.")
    return _pool

@asynccontextmanager
async def get_db_connection() -> AsyncGenerator[asyncpg.Connection, None]:
    """
    Async context manager that provides a connection from the pool.
    """
    pool = await get_db_pool()
    async with pool.acquire() as connection:
        yield connection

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
