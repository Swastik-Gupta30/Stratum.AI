"""The API's database connection pool."""

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from caace.config import get_settings

Pool = AsyncConnectionPool[AsyncConnection[DictRow]]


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
