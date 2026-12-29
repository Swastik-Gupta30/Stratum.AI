"""Background jobs, queued in Postgres.

Start the worker with `procrastinate --app=caace.jobs.app worker`. It runs one job at a time,
which also keeps the AI calls of two filings from using up the same minute's limit.
"""

import logging

import procrastinate
from procrastinate.jobs import Status

from caace import filings, workflow
from caace.config import get_settings
from caace.db import connect

log = logging.getLogger(__name__)

MAX_STARTS = 3

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=get_settings().database_url)
)


@app.task(name="run_workflow")
async def run_workflow(filing_id: str) -> None:
    async with await connect() as connection, filings.failures_shown(connection, filing_id):
        await workflow.run(filing_id)


async def queue_workflow(connection: filings.Connection, filing_id: str) -> None:
    """Start the filing's workflow, or carry it on after a person decided.

    Uses the caller's transaction, so a filing never waits for a job that isn't there. The lock
    keeps a second worker from running the same workflow at the same time.
    """
    await run_workflow.configure(connection=connection, lock=filing_id).defer_async(
        filing_id=filing_id
    )


@app.periodic(cron="* * * * *", priority=10)
@app.task(name="recover_lost_jobs", queueing_lock="recover_lost_jobs")
async def recover_lost_jobs(timestamp: int) -> None:
    """Start jobs again whose worker was killed. The workflow carries on where it stopped.

    A job that keeps killing its worker is given up, or it would block all others forever.
    """
    for job in await app.job_manager.get_stalled_jobs():
        if job.attempts + 1 < MAX_STARTS:
            log.warning("Job %s lost its worker. It starts again.", job.id)
            await app.job_manager.retry_job(job)
            continue
        if filing_id := job.task_kwargs.get("filing_id"):
            async with await connect() as connection:
                await filings.fail(
                    connection,
                    str(filing_id),
                    f"CAACE stopped {MAX_STARTS} times while doing this.",
                )
        await app.job_manager.finish_job(job, Status.FAILED, delete_job=False)
