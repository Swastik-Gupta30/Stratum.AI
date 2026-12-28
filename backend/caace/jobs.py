"""Background jobs, queued in Postgres.

Start the worker with `procrastinate --app=caace.jobs.app worker`. It runs one job at a time,
which also keeps the AI calls of two filings from using up the same minute's limit.
"""

import procrastinate
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from caace import filings
from caace.config import get_settings

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=get_settings().database_url)
)


@app.task(name="read_filing")
async def read_filing(filing_id: str) -> None:
    async with await AsyncConnection.connect(
        get_settings().database_url, autocommit=True, row_factory=dict_row
    ) as connection:
        await filings.read(connection, filing_id)


async def queue_reading(connection: filings.Connection, filing_id: str) -> None:
    """Queue the job in the caller's transaction, so a filing is never saved without its job."""
    await read_filing.configure(connection=connection).defer_async(filing_id=filing_id)
