"""The HTTP API. Start with `uvicorn caace.api:app`."""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import datetime
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

import psycopg
from fastapi import FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from caace import (
    accuracy,
    agents,
    ask,
    auditor,
    auth,
    export,
    filings,
    hints,
    jobs,
    memory,
    pdf,
    regulations,
    review,
)
from caace.auth import Analyst, Approver, Viewer
from caace.buyback import BuybackInput, BuybackResult, calculate
from caace.db import Pool, connect, create_pool
from caace.fields import EVENTS, recognise
from caace.inputs import today_in_india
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


@app.exception_handler(review.Refused)
async def refused(_: Request, error: review.Refused) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=error.status)


def _connection(request: Request) -> AbstractAsyncContextManager[review.Connection]:
    """A transaction: saved when the block ends, undone if it raises."""
    pool: Pool = request.app.state.pool
    return pool.connection()


RECOGNISED_BY = 3  # pages: later ones often name other types of filing too


class Filing(BaseModel):
    id: UUID
    filename: str
    event_type: str
    company_name: str | None
    status: str
    failure_reason: str | None
    page_count: int
    to_check: int  # terms that a person still has to settle
    created_at: datetime
    updated_at: datetime


FILING_COLUMNS = """id, filename, event_type, company_name, status, failure_reason, page_count,
                    created_at, updated_at,
                    (SELECT count(*) FROM terms WHERE terms.filing_id = filings.id
                     AND terms.status = 'NEEDS_CHECK' AND NOT EXISTS (
                         SELECT FROM history WHERE history.filing_id = filings.id
                         AND history.term = terms.name AND history.action = 'CORRECTED')
                    ) AS to_check"""


class WrittenReport(review.Report):
    summary: str | None  # with codes such as [offer_price] where the approved values go
    summary_note: str | None  # why the summary isn't the AI's


class FilingDetails(Filing):
    version: int  # sent back with every change
    working: str | None  # the agent that is busy right now
    notes: str
    groups: list[review.TermGroup]  # empty until the filing has been read
    example_investor: review.Investor
    history: list[review.Change]  # newest first
    agent_steps: list[agents.Step]  # oldest first
    questions: list[ask.Question]  # newest first
    audits: list[auditor.Audit]
    report: WrittenReport | None  # once approved


class NewFiling(BaseModel):
    id: UUID


@app.get("/api/health")
async def health() -> dict[str, bool]:
    """The API process is up. Says nothing about what it depends on; see /api/status."""
    return {"ok": True}


@app.get("/api/status")
async def status(request: Request) -> Status:
    return await get_status(request.app.state.pool)


class SignIn(BaseModel):
    username: Annotated[str, Field(max_length=100)]
    password: Annotated[str, Field(max_length=200)]


class Session(BaseModel):
    user: auth.User | None
    accounts_exist: bool


@app.get("/api/session")
async def session(request: Request) -> Session:
    """Who is signed in, if anyone."""
    user = await auth.user_of(request)
    if user:
        return Session(user=user, accounts_exist=True)
    async with _connection(request) as connection:
        cursor = await connection.execute("SELECT 1 FROM users LIMIT 1")
        return Session(user=None, accounts_exist=await cursor.fetchone() is not None)


@app.post("/api/session")
async def sign_in(request: Request, response: Response, given: SignIn) -> Session:
    async with _connection(request) as connection:
        signed_in = await auth.sign_in(connection, given.username, given.password)
    if not signed_in:
        raise HTTPException(401, "The username or the password is wrong.")
    user, token = signed_in
    # Strict: another site can't make the browser send this cookie, so it can't act as the user.
    response.set_cookie(
        auth.COOKIE,
        token,
        max_age=auth.SESSION_HOURS * 3600,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return Session(user=user, accounts_exist=True)


@app.delete("/api/session")
async def sign_out(request: Request, response: Response) -> Session:
    if token := request.cookies.get(auth.COOKIE):
        async with _connection(request) as connection:
            await auth.sign_out(connection, token)
    response.delete_cookie(auth.COOKIE)
    return Session(user=None, accounts_exist=True)


@app.get("/api/filings", response_model=list[Filing])
async def list_filings(request: Request, _: Viewer) -> list[dict[str, Any]]:
    async with _connection(request) as connection:
        cursor = await connection.execute(
            f"SELECT {FILING_COLUMNS} FROM filings ORDER BY created_at DESC LIMIT 200"  # noqa: S608
        )
        return await cursor.fetchall()


@app.post("/api/filings", status_code=201)
async def upload(
    request: Request, user: Analyst, file: UploadFile, event_type: Annotated[str, Form()] = ""
) -> NewFiling:
    """Without an `event_type`, CAACE looks at the first pages to see what kind of filing it is."""
    if event_type and event_type not in EVENTS:
        raise HTTPException(422, "CAACE doesn't know this type of filing.")
    if (file.size or 0) > pdf.MAX_BYTES:
        limit = pdf.MAX_BYTES // 1024 // 1024
        raise HTTPException(413, f"This file is too large. The limit is {limit} MB.")
    content = await file.read()
    try:
        pages = await asyncio.to_thread(pdf.check_upload, content)
    except pdf.PdfError as error:
        raise HTTPException(422, str(error)) from error
    event = EVENTS[event_type] if event_type else recognise(pages[:RECOGNISED_BY])
    if not event:
        raise HTTPException(
            422,
            "CAACE can't tell what kind of filing this is. If it is one of the types in the list, "
            "choose it there and upload the file again.",
        )

    async with _connection(request) as connection:
        filing_id = await filings.store(
            connection, user, file.filename or "", content, len(pages), event
        )
        if filing_id:
            await jobs.queue_workflow(connection, filing_id)
            return NewFiling(id=UUID(filing_id))
        cursor = await connection.execute(
            "SELECT id FROM filings WHERE sha256 = %s AND event_type = %s",
            [filings.fingerprint(content), event.id],
        )
        existing = await cursor.fetchone()
    raise HTTPException(
        409,
        {
            "message": "This file was already uploaded.",
            "filing_id": str(existing["id"]) if existing else None,
        },
    )


async def _details(connection: review.Connection, filing_id: UUID) -> FilingDetails:
    cursor = await connection.execute(
        f"""SELECT {FILING_COLUMNS}, version, working, notes, content, summary, summary_note
            FROM filings LEFT JOIN reports ON filing_id = id WHERE id = %s""",  # noqa: S608
        [filing_id],
    )
    filing = await cursor.fetchone()
    if not filing:
        raise review.Unknown("This filing doesn't exist.")
    groups = await review.load_groups(connection, str(filing_id))
    report = filing["content"] and {
        **filing["content"],
        "summary": filing["summary"],
        "summary_note": filing["summary_note"],
    }
    return FilingDetails.model_validate(
        {
            **filing,
            "groups": groups,
            "example_investor": review.example_investor(EVENTS[filing["event_type"]], groups),
            "history": await review.load_history(connection, str(filing_id)),
            "agent_steps": await agents.load_steps(connection, str(filing_id)),
            "questions": await ask.load(connection, str(filing_id)),
            "audits": await auditor.load(connection, str(filing_id), review.all_terms(groups)),
            "report": report,
        }
    )


@app.get("/api/filings/{filing_id}")
async def filing_details(request: Request, filing_id: UUID, _: Viewer) -> FilingDetails:
    async with _connection(request) as connection:
        return await _details(connection, filing_id)


@app.get("/api/filings/{filing_id}/pages/{number}")
async def page_image(request: Request, filing_id: UUID, number: int, _: Viewer) -> Response:
    async with _connection(request) as connection:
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
async def retry(request: Request, filing_id: UUID, user: Analyst) -> NewFiling:
    async with _connection(request) as connection:
        cursor = await connection.execute(
            """UPDATE filings SET failure_reason = NULL, status = CASE
                   WHEN EXISTS (SELECT 1 FROM reports WHERE filing_id = id) THEN 'FINALISING'
                   ELSE 'QUEUED' END
               WHERE id = %s AND status = 'FAILED' RETURNING id""",
            [filing_id],
        )
        if not await cursor.fetchone():
            raise HTTPException(409, "Only a filing that failed can be tried again.")
        await review.remember(connection, str(filing_id), "RETRIED", user)
        await jobs.queue_workflow(connection, str(filing_id))
    return NewFiling(id=filing_id)


@app.post("/api/filings/{filing_id}/outcome")
async def outcome(
    request: Request, filing_id: UUID, _: Viewer, investor: review.Investor
) -> review.ReviewOutcome:
    """The result for any investor, with the values as they are now. Changes nothing."""
    async with _connection(request) as connection:
        event = await review.event_of(connection, str(filing_id))
        groups = await review.load_groups(connection, str(filing_id))
    return review.work_out(event, groups, investor, today_in_india())


Text = Annotated[str, Field(max_length=5000)]


class Versioned(BaseModel):
    version: int


class TermChange(Versioned):
    value: Annotated[str, Field(max_length=300)] | None  # null: the filing doesn't state it
    reason: Text


class Hint(Versioned):
    hint: Annotated[str, Field(max_length=500)]


class NotesChange(Versioned):
    notes: Text


class Approval(Versioned):
    investor: review.Investor


class Rejection(Versioned):
    reason: Text


# These answer with the changed filing. If one is refused, its transaction changes nothing.


@app.put("/api/filings/{filing_id}/terms/{name}")
async def correct(
    request: Request, filing_id: UUID, name: str, user: Analyst, given: TermChange
) -> FilingDetails:
    async with _connection(request) as connection:
        await review.correct(
            connection,
            str(filing_id),
            user,
            version=given.version,
            name=name,
            typed=given.value,
            reason=given.reason,
        )
        return await _details(connection, filing_id)


@app.post("/api/filings/{filing_id}/terms/{name}/search")
async def search_again(
    request: Request, filing_id: UUID, name: str, user: Analyst, given: Hint
) -> FilingDetails:
    """Send the term's agent back into the filing. The review is closed until it is done."""
    async with _connection(request) as connection:
        await hints.send(
            connection, str(filing_id), user, version=given.version, name=name, hint=given.hint
        )
        await jobs.queue_workflow(connection, str(filing_id))
        return await _details(connection, filing_id)


@app.put("/api/filings/{filing_id}/notes")
async def take_notes(
    request: Request, filing_id: UUID, user: Analyst, given: NotesChange
) -> FilingDetails:
    async with _connection(request) as connection:
        await review.take_notes(
            connection, str(filing_id), user, version=given.version, notes=given.notes
        )
        return await _details(connection, filing_id)


@app.post("/api/filings/{filing_id}/approve")
async def approve(
    request: Request, filing_id: UUID, user: Approver, given: Approval
) -> FilingDetails:
    async with _connection(request) as connection:
        await review.approve(
            connection, str(filing_id), user, version=given.version, investor=given.investor
        )
        await jobs.queue_workflow(connection, str(filing_id))
        return await _details(connection, filing_id)


@app.post("/api/filings/{filing_id}/reject")
async def reject(
    request: Request, filing_id: UUID, user: Approver, given: Rejection
) -> FilingDetails:
    async with _connection(request) as connection:
        await review.reject(
            connection, str(filing_id), user, version=given.version, reason=given.reason
        )
        await jobs.queue_workflow(connection, str(filing_id))
        return await _details(connection, filing_id)


def _file(report: export.ExportedReport, ending: str) -> dict[str, str]:
    kind = EVENTS[report.event_type].name.lower()
    name = quote(f"{report.company or report.filename} {kind} report.{ending}", safe="")
    return {"Content-Disposition": f"attachment; filename*=UTF-8''{name}"}


@app.get("/api/filings/{filing_id}/report.json")
async def report_as_json(request: Request, filing_id: UUID, _: Viewer) -> Response:
    async with _connection(request) as connection:
        report = await export.load(connection, str(filing_id))
    content = report.model_dump_json(indent=2)
    return Response(content, media_type="application/json", headers=_file(report, "json"))


@app.get("/api/filings/{filing_id}/report.pdf")
async def report_as_pdf(request: Request, filing_id: UUID, _: Viewer) -> Response:
    async with _connection(request) as connection:
        report = await export.load(connection, str(filing_id))
    content = await asyncio.to_thread(export.as_pdf, report)
    return Response(content, media_type="application/pdf", headers=_file(report, "pdf"))


class NewQuestion(BaseModel):
    question: Annotated[str, Field(max_length=300)]


@app.post("/api/filings/{filing_id}/questions")
async def ask_filing(
    request: Request, filing_id: UUID, user: Analyst, given: NewQuestion
) -> FilingDetails:
    """The answer comes later, in `questions`. Only analysts ask, because it uses AI quota."""
    async with _connection(request) as connection:
        question_id = await ask.put(connection, str(filing_id), user, given.question)
        await jobs.queue_question(connection, question_id)
        return await _details(connection, filing_id)


@app.post("/api/filings/{filing_id}/checks/{rule_id}/audit")
async def audit_check(
    request: Request, filing_id: UUID, rule_id: str, user: Analyst
) -> FilingDetails:
    """Send the auditor to a check that isn't a pass. What it finds comes later, in `audits`."""
    async with _connection(request) as connection:
        audit_id = await auditor.put(connection, str(filing_id), rule_id)
        await jobs.queue_audit(connection, audit_id)
        return await _details(connection, filing_id)


@app.get("/api/rules/{rule_id}")
async def explain_rule(rule_id: str, _: Viewer) -> regulations.Explanation:
    """SEBI's text behind a check, and what it means. The AI is asked once, then never again."""
    async with await connect() as connection:
        explanation = await regulations.explain(connection, rule_id)
    if not explanation:
        raise HTTPException(404, "This rule doesn't exist.")
    return explanation


@app.get("/api/lessons")
async def lessons(request: Request, _: Viewer) -> list[memory.Lesson]:
    """What CAACE learned from corrections, newest first."""
    async with _connection(request) as connection:
        return await memory.load_lessons(connection)


@app.delete("/api/lessons/{lesson_id}")
async def forget_lesson(request: Request, lesson_id: int, _: Approver) -> list[memory.Lesson]:
    async with _connection(request) as connection:
        if not await memory.forget(connection, lesson_id):
            raise HTTPException(404, "This lesson was already removed.")
        return await memory.load_lessons(connection)


@app.get("/api/accuracy")
async def accuracy_of_real_filings() -> accuracy.Accuracy:
    """Real filings compared with reference answers. Worked out from saved AI replies."""
    return accuracy.measured()


@app.post("/api/calculator/buyback")
async def buyback(given: BuybackInput) -> BuybackResult:
    return calculate(given, today_in_india())
