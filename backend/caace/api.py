"""The HTTP API. Start with `uvicorn caace.api:app`."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from caace import filings, jobs, pdf
from caace.buyback import BuybackInput, BuybackResult, calculate, today_in_india
from caace.db import Pool, create_pool
from caace.fields import BUYBACK, Kind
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
    page_count: int
    created_at: datetime
    updated_at: datetime


FILING_COLUMNS = """id, filename, event_type, company_name, status, failure_reason, page_count,
                    created_at, updated_at"""


class FilingTerm(BaseModel):
    name: str
    label: str
    kind: Kind
    status: str
    value: str | None
    written: str | None
    quote: str | None
    page: int | None
    quote_boxes: list[pdf.Box]
    value_boxes: list[pdf.Box]
    note: str | None


class TermGroup(BaseModel):
    title: str
    terms: list[FilingTerm]


class FilingDetails(Filing):
    groups: list[TermGroup]  # empty until the filing has been read


class NewFiling(BaseModel):
    id: UUID


@app.get("/api/health")
async def health() -> dict[str, bool]:
    """The API process is up. Says nothing about what it depends on; see /api/status."""
    return {"ok": True}


@app.get("/api/status")
async def status(request: Request) -> Status:
    return await get_status(request.app.state.pool)


@app.get("/api/filings", response_model=list[Filing])
async def list_filings(request: Request) -> list[dict[str, Any]]:
    pool: Pool = request.app.state.pool
    async with pool.connection() as connection:
        cursor = await connection.execute(
            f"SELECT {FILING_COLUMNS} FROM filings ORDER BY created_at DESC LIMIT 200"  # noqa: S608
        )
        return await cursor.fetchall()


@app.post("/api/filings", status_code=201)
async def upload(request: Request, file: UploadFile) -> NewFiling:
    if (file.size or 0) > pdf.MAX_BYTES:
        limit = pdf.MAX_BYTES // 1024 // 1024
        raise HTTPException(413, f"This file is too large. The limit is {limit} MB.")
    content = await file.read()
    try:
        pages = await asyncio.to_thread(pdf.check_upload, content)
    except pdf.PdfError as error:
        raise HTTPException(422, str(error)) from error

    pool: Pool = request.app.state.pool
    async with pool.connection() as connection:
        filing_id = await filings.store(connection, file.filename or "", content, pages)
        if filing_id:
            await jobs.queue_reading(connection, filing_id)
            return NewFiling(id=UUID(filing_id))
        cursor = await connection.execute(
            "SELECT id FROM filings WHERE sha256 = %s", [filings.fingerprint(content)]
        )
        existing = await cursor.fetchone()
    raise HTTPException(
        409,
        {
            "message": "This file was already uploaded.",
            "filing_id": str(existing["id"]) if existing else None,
        },
    )


@app.get("/api/filings/{filing_id}")
async def filing_details(request: Request, filing_id: UUID) -> FilingDetails:
    pool: Pool = request.app.state.pool
    async with pool.connection() as connection:
        cursor = await connection.execute(
            f"SELECT {FILING_COLUMNS} FROM filings WHERE id = %s",  # noqa: S608
            [filing_id],
        )
        filing = await cursor.fetchone()
        if not filing:
            raise HTTPException(404, "This filing doesn't exist.")
        cursor = await connection.execute("SELECT * FROM terms WHERE filing_id = %s", [filing_id])
        terms = {row["name"]: row for row in await cursor.fetchall()}
    groups = [
        {
            "title": group.title,
            "terms": [
                {**terms[field.name], "label": field.label, "kind": field.kind}
                for field in group.fields
            ],
        }
        for group in BUYBACK
        if terms
    ]
    return FilingDetails.model_validate({**filing, "groups": groups})


@app.get("/api/filings/{filing_id}/pages/{number}")
async def page_image(request: Request, filing_id: UUID, number: int) -> Response:
    pool: Pool = request.app.state.pool
    async with pool.connection() as connection:
        cursor = await connection.execute(
            """SELECT content FROM filing_files JOIN filings ON id = filing_id
               WHERE id = %s AND %s BETWEEN 1 AND page_count""",
            [filing_id, number],
        )
        row = await cursor.fetchone()
    if not row:
        raise HTTPException(404, "This page doesn't exist.")
    image = await asyncio.to_thread(pdf.page_image, row["content"], number)
    # A stored filing never changes, so the browser can keep its pages.
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    return Response(image, media_type="image/webp", headers=headers)


@app.post("/api/filings/{filing_id}/retry", status_code=202)
async def retry(request: Request, filing_id: UUID) -> NewFiling:
    pool: Pool = request.app.state.pool
    async with pool.connection() as connection:
        cursor = await connection.execute(
            """UPDATE filings SET status = 'QUEUED', failure_reason = NULL
               WHERE id = %s AND status = 'FAILED' RETURNING id""",
            [filing_id],
        )
        if not await cursor.fetchone():
            raise HTTPException(409, "Only a filing that failed can be tried again.")
        await jobs.queue_reading(connection, str(filing_id))
    return NewFiling(id=filing_id)


@app.post("/api/calculator/buyback")
async def buyback(given: BuybackInput) -> BuybackResult:
    return calculate(given, today_in_india())
