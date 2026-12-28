"""Background jobs, queued in Postgres.

Start the worker with `procrastinate --app=caace.jobs.app worker`. It runs one job at a time,
which also keeps the AI calls of two filings from using up the same minute's limit.
"""

import logging

import procrastinate
from procrastinate.jobs import Status
from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row

from caace import filings, report
from caace.config import get_settings

log = logging.getLogger(__name__)

MAX_STARTS = 3

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=get_settings().database_url)
)


async def _connect() -> AsyncConnection[DictRow]:
    return await AsyncConnection.connect(
        get_settings().database_url, autocommit=True, row_factory=dict_row
    )


@app.task(name="read_filing")
async def read_filing(filing_id: str) -> None:
    async with await _connect() as connection, filings.failures_shown(connection, filing_id):
        await filings.read(connection, filing_id)


@app.task(name="write_report")
async def write_report(filing_id: str) -> None:
    async with await _connect() as connection, filings.failures_shown(connection, filing_id):
        await report.finish(connection, filing_id)


# Both use the caller's transaction, so a filing never waits for a job that isn't there.


async def queue_reading(connection: filings.Connection, filing_id: str) -> None:
    await read_filing.configure(connection=connection).defer_async(filing_id=filing_id)


async def queue_report(connection: filings.Connection, filing_id: str) -> None:
    await write_report.configure(connection=connection).defer_async(filing_id=filing_id)


@app.periodic(cron="* * * * *", priority=10)
@app.task(name="recover_lost_jobs", queueing_lock="recover_lost_jobs")
async def recover_lost_jobs(timestamp: int) -> None:
    """Start jobs again whose worker was killed. Both jobs carry on where they stopped.

    A job that keeps killing its worker is given up, or it would block all others forever.
    """
    for job in await app.job_manager.get_stalled_jobs():
        if job.attempts + 1 < MAX_STARTS:
            log.warning("Job %s lost its worker. It starts again.", job.id)
            await app.job_manager.retry_job(job)
            continue
        if filing_id := job.task_kwargs.get("filing_id"):
            async with await _connect() as connection:
                await filings.fail(
                    connection,
                    str(filing_id),
                    f"CAACE stopped {MAX_STARTS} times while doing this.",
                )
        await app.job_manager.finish_job(job, Status.FAILED, delete_job=False)
