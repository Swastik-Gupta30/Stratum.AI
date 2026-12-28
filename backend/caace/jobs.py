"""Background jobs, queued in Postgres.

Start the worker with `procrastinate --app=caace.jobs.app worker`.
"""

import procrastinate

from caace.config import get_settings

app = procrastinate.App(
    connector=procrastinate.PsycopgConnector(conninfo=get_settings().database_url)
)
