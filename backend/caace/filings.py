"""Filings: storing an upload, and reading it step by step in the background."""

import hashlib
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import PurePosixPath

from psycopg import AsyncConnection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from caace import extract, search
from caace.ai import AIError
from caace.auth import User
from caace.fields import FIELDS
from caace.pdf import Page, PdfError, read_pages, split_into_passages
from caace.review import remember
from caace.verify import Term, verify

log = logging.getLogger(__name__)

Connection = AsyncConnection[DictRow]

READING = ["QUEUED", "PARSING", "EXTRACTING", "CHECKING"]


def fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def store(
    connection: Connection, user: User, filename: str, content: bytes, pages: int
) -> str | None:
    """Save an upload and return its id, or None if the same file is already stored."""
    name = PurePosixPath(filename.replace("\\", "/").replace("\x00", "")).name or "filing.pdf"
    cursor = await connection.execute(
        """INSERT INTO filings (filename, sha256, event_type, page_count)
           VALUES (%s, %s, 'BUYBACK', %s) ON CONFLICT (sha256) DO NOTHING RETURNING id""",
        [name[:200], fingerprint(content), pages],
    )
    row = await cursor.fetchone()
    if not row:
        return None
    await connection.execute("INSERT INTO filing_files VALUES (%s, %s)", [row["id"], content])
    await remember(connection, str(row["id"]), "UPLOADED", user)
    return str(row["id"])


# ---- The steps of reading. Called by `workflow`, and safe to repeat. ----
#
# They need autocommit, so that each step is visible on the site as soon as it starts.


async def status_of(connection: Connection, filing_id: str) -> str:
    cursor = await connection.execute("SELECT status FROM filings WHERE id = %s", [filing_id])
    row = await cursor.fetchone()
    if not row:
        raise LookupError(f"There is no filing {filing_id}")
    return str(row["status"])


async def show_step(connection: Connection, filing_id: str, status: str) -> None:
    """Does nothing once people review the filing."""
    await connection.execute(
        "UPDATE filings SET status = %s WHERE id = %s AND status = ANY(%s)",
        [status, filing_id, READING],
    )


async def parse(connection: Connection, filing_id: str) -> None:
    """Store the text of the pages, and the passages to search."""
    if await _load_pages(connection, filing_id):
        return  # done before a crash or a failure
    await show_step(connection, filing_id, "PARSING")
    cursor = await connection.execute(
        "SELECT content FROM filing_files WHERE filing_id = %s", [filing_id]
    )
    row = await cursor.fetchone()
    if not row:
        raise PdfError("The uploaded file is missing. Upload it again.")
    pages = await read_pages(row["content"])
    passages = split_into_passages(pages)
    vectors = await search.embed([passage.text for passage in passages])

    async with connection.transaction(), connection.cursor() as rows:
        await rows.executemany(
            "INSERT INTO pages VALUES (%s, %s, %s, %s)",
            [
                (filing_id, page.number, page.text, Jsonb(page.words, dumps=_compact))
                for page in pages
            ],
        )
        await rows.executemany(
            "INSERT INTO passages (filing_id, page, text, meaning) VALUES (%s, %s, %s, %s)",
            [
                (filing_id, passage.page, passage.text, vector)
                for passage, vector in zip(passages, vectors, strict=True)
            ],
        )


async def check(connection: Connection, filing_id: str, claims: dict[str, extract.Claim]) -> None:
    """Compare every claim of the AI with the pages, save the terms and open the review."""
    await show_step(connection, filing_id, "CHECKING")
    pages = await _load_pages(connection, filing_id)
    terms = [
        verify(field, claims[name].value, claims[name].quote, pages)
        for name, field in FIELDS.items()
    ]
    await _save_terms(connection, filing_id, terms)


@asynccontextmanager
async def failures_shown(connection: Connection, filing_id: str) -> AsyncIterator[None]:
    """Whatever goes wrong inside, the filing says so and is never left hanging."""
    try:
        yield
    except (PdfError, AIError) as error:
        await fail(connection, filing_id, str(error))
    except Exception:
        await fail(connection, filing_id, "Something went wrong in CAACE. The log has details.")
        raise


async def fail(connection: Connection, filing_id: str, reason: str) -> None:
    """Does nothing if no work on the filing was going on."""
    log.warning("Filing %s failed: %s", filing_id, reason)
    async with connection.transaction():
        cursor = await connection.execute(
            """UPDATE filings SET status = 'FAILED', failure_reason = %s
               WHERE id = %s AND status = ANY(%s) RETURNING id""",
            [reason, filing_id, [*READING, "FINALISING"]],
        )
        if await cursor.fetchone():
            await remember(connection, filing_id, "FAILED", reason=reason)


async def _load_pages(connection: Connection, filing_id: str) -> list[Page]:
    cursor = await connection.execute(
        "SELECT number, text, words FROM pages WHERE filing_id = %s ORDER BY number", [filing_id]
    )
    return [
        Page(row["number"], row["text"], [tuple(word) for word in row["words"]])
        for row in await cursor.fetchall()
    ]


def _compact(value: object) -> str:
    return json.dumps(value, separators=(",", ":"))


async def _save_terms(connection: Connection, filing_id: str, terms: list[Term]) -> None:
    company = next(term for term in terms if term.name == "company_name")
    async with connection.transaction(), connection.cursor() as rows:
        await rows.execute(
            """UPDATE filings SET status = 'IN_REVIEW', company_name = %s
               WHERE id = %s AND status = ANY(%s) RETURNING id""",
            [company.value if company.status == "VERIFIED" else None, filing_id, READING],
        )
        if not await rows.fetchone():
            return  # saved just before a crash, so people may have worked on it since
        await rows.executemany(
            """INSERT INTO terms (filing_id, name, status, value, written, quote, page,
                                  quote_boxes, value_boxes, note)
               VALUES (%(filing_id)s, %(name)s, %(status)s, %(value)s, %(written)s, %(quote)s,
                       %(page)s, %(quote_boxes)s, %(value_boxes)s, %(note)s)""",
            [
                asdict(term)
                | {
                    "filing_id": filing_id,
                    "quote_boxes": Jsonb(term.quote_boxes),
                    "value_boxes": Jsonb(term.value_boxes),
                }
                for term in terms
            ],
        )
        await remember(connection, filing_id, "READ")
