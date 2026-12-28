"""The HTTP API. Start with `uvicorn caace.api:app`."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from caace.buyback import BuybackInput, BuybackResult, calculate, today_in_india
from caace.db import Pool, create_pool
from caace.status import Status, get_status

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Doesn't wait for the database: if it is down, the status page can say so.
    app.state.pool = create_pool()
    await app.state.pool.open()
    yield
    await app.state.pool.close()


app = FastAPI(
    title="CAACE", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json"
)


@app.exception_handler(psycopg.OperationalError)
async def database_unavailable(_: Request, error: psycopg.OperationalError) -> JSONResponse:
    log.error("Database unavailable: %s", error)
    return JSONResponse({"detail": "The database isn't responding."}, status_code=503)


class Filing(BaseModel):
    id: UUID
    filename: str
    event_type: str
    company_name: str | None
    status: str
    failure_reason: str | None
    created_at: datetime
    updated_at: datetime


@app.get("/api/health")
async def health() -> dict[str, bool]:
    """The API process is up. Says nothing about what it depends on; see /api/status."""
    return {"ok": True}


@app.get("/api/status")
async def status(request: Request) -> Status:
    return await get_status(request.app.state.pool)


@app.get("/api/filings", response_model=list[Filing])
async def filings(request: Request) -> list[dict[str, Any]]:
    pool: Pool = request.app.state.pool
    async with pool.connection() as connection:
        cursor = await connection.execute(
            """SELECT id, filename, event_type, company_name, status, failure_reason,
                      created_at, updated_at
               FROM filings ORDER BY created_at DESC LIMIT 200"""
        )
        return await cursor.fetchall()


@app.post("/api/calculator/buyback")
async def buyback(given: BuybackInput) -> BuybackResult:
    return calculate(given, today_in_india())
