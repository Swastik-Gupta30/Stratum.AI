"""Is everything CAACE depends on working right now?"""

import asyncio
import logging
import time
from typing import Literal

import psycopg
from pydantic import BaseModel

from caace.ai import AIError, check_models
from caace.config import get_settings
from caace.db import Pool

log = logging.getLogger(__name__)

# Procrastinate's worker writes a heartbeat every 10 seconds.
WORKER_SILENT_AFTER_SECONDS = 30
AI_RESULT_REUSED_FOR_SECONDS = 30


class Service(BaseModel):
    id: Literal["database", "worker", "ai"]
    ok: bool
    message: str


class Status(BaseModel):
    ok: bool
    services: list[Service]


async def _database_and_worker(pool: Pool) -> list[Service]:
    try:
        async with pool.connection(timeout=3) as connection:
            cursor = await connection.execute(
                """SELECT coalesce(max(last_heartbeat) > now() - make_interval(secs => %s), false)
                          AS alive
                   FROM procrastinate_workers""",
                [WORKER_SILENT_AFTER_SECONDS],
            )
            row = await cursor.fetchone()
    except psycopg.Error:
        log.exception("Database check failed")
        return [
            Service(id="database", ok=False, message="The database isn't responding."),
            Service(id="worker", ok=False, message="Unknown while the database is down."),
        ]
    alive = bool(row and row["alive"])
    return [
        Service(id="database", ok=True, message="Connected."),
        Service(
            id="worker",
            ok=alive,
            message="Running." if alive else "Not running, so filings won't be processed.",
        ),
    ]


_ai_result: tuple[float, Service] | None = None


async def _ai() -> Service:
    """Reuse the last answer briefly, so open browser tabs don't flood Groq."""
    global _ai_result
    if _ai_result and time.monotonic() - _ai_result[0] < AI_RESULT_REUSED_FOR_SECONDS:
        return _ai_result[1]
    try:
        await check_models()
        settings = get_settings()
        message = f"Using {settings.llm_model}, checked by {settings.critic_model}. " + (
            f"{settings.rerank_model} of Cohere sorts what searches find."
            if settings.cohere_api_key.get_secret_value()
            else "Without a COHERE_API_KEY, nothing sorts what searches find."
        )
        service = Service(id="ai", ok=True, message=message)
    except AIError as error:
        service = Service(id="ai", ok=False, message=str(error))
    _ai_result = (time.monotonic(), service)
    return service


async def get_status(pool: Pool) -> Status:
    database_and_worker, ai = await asyncio.gather(_database_and_worker(pool), _ai())
    services = [*database_and_worker, ai]
    return Status(ok=all(service.ok for service in services), services=services)
