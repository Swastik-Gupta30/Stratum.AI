"""Database connections: a pool for the API, single ones for the jobs."""

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from caace.config import get_settings

Pool = AsyncConnectionPool[AsyncConnection[DictRow]]


async def connect() -> AsyncConnection[DictRow]:
    """A connection that saves every statement at once. Use it with `async with await`."""
    return await AsyncConnection.connect(
        get_settings().database_url, autocommit=True, row_factory=dict_row
    )


def create_pool() -> Pool:
    """Build a closed pool. Open it inside the running event loop."""
    return AsyncConnectionPool(
        get_settings().database_url,
        open=False,
        min_size=1,
        max_size=10,
        timeout=5,
        kwargs={"row_factory": dict_row},
        check=AsyncConnectionPool.check_connection,
    )
