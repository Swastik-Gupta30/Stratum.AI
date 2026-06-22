"""
Redis client management module using redis.asyncio.
"""
import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional
import redis.asyncio as redis
from redis.asyncio.lock import Lock

from src.config import settings

logger = logging.getLogger(__name__)

class RedisManager:
    """
    Manager class for Redis operations.
    """
    def __init__(self):
        self.client = redis.from_url(settings.REDIS_URL, decode_responses=True)
        
    @asynccontextmanager
    async def get_lock(self, key: str, timeout: int = 60) -> AsyncGenerator[Lock, None]:
        """
        Acquires an asynchronous lock.
        
        Args:
            key (str): The lock key.
            timeout (int): The lock timeout in seconds.
            
        Yields:
            Lock: The acquired lock.
        """
        lock = self.client.lock(name=key, timeout=timeout)
        acquired = await lock.acquire(blocking=False)
        if not acquired:
            logger.warning(f"Could not acquire lock for key: {key}")
            yield None
        else:
            try:
                yield lock
            finally:
                try:
                    await lock.release()
                except redis.exceptions.LockError:
                    logger.warning(f"Lock {key} already released or expired")

    async def set_cache(self, key: str, value: str, ttl: int = 86400) -> None:
        """
        Sets a cache value with a TTL.
        
        Args:
            key (str): The cache key.
            value (str): The value to store.
            ttl (int): The time-to-live in seconds.
        """
        await self.client.set(name=key, value=value, ex=ttl)
        logger.debug(f"Cache set for key: {key}")

    async def get_cache(self, key: str) -> Optional[str]:
        """
        Retrieves a cache value by key.
        
        Args:
            key (str): The cache key.
            
        Returns:
            Optional[str]: The cached value if exists, else None.
        """
        value = await self.client.get(name=key)
        return value

    async def health_check(self) -> bool:
        """
        Checks the health of the Redis connection.
        
        Returns:
            bool: True if healthy, False otherwise.
        """
        try:
            return await self.client.ping()
        except Exception as e:
            logger.error(f"Redis health check failed: {e}")
            return False
