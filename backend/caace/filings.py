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

from caace import search
from caace.ai import AIError
from caace.auth import User
from caace.fields import Event
from caace.pdf import Page, PdfError, read_pages, split_into_passages
from caace.review import remember
from caace.verify import Term

log = logging.getLogger(__name__)

Connection = AsyncConnection[DictRow]

READING = ["QUEUED", "PARSING", "EXTRACTING", "CHECKING"]


def fingerprint(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def store(
    connection: Connection, user: User, filename: str, content: bytes, pages: int, event: Event
) -> str | None:
    """Save an upload and return its id, or None if this file is already stored as this type."""
    name = PurePosixPath(filename.replace("\\", "/").replace("\x00", "")).name or "filing.pdf"
    cursor = await connection.execute(
        """INSERT INTO filings (filename, sha256, event_type, page_count)
           VALUES (%s, %s, %s, %s) ON CONFLICT (sha256, event_type) DO NOTHING RETURNING id""",
        [name[:200], fingerprint(content), event.id, pages],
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
    if await load_pages(connection, filing_id):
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
        # A search that failed takes nothing away: the review just opens again.
        cursor = await connection.execute(
            """UPDATE filings SET status = 'IN_REVIEW', working = NULL, version = version + 1
               WHERE id = %s AND status = 'SEARCHING' RETURNING id""",
            [filing_id],
        )
        if await cursor.fetchone():
            await connection.execute(
                """INSERT INTO history (filing_id, action, term, old_value, new_value, reason)
                   SELECT filing_id, 'SEARCH_ENDED', name, value, value, %s
                   FROM terms WHERE filing_id = %s AND name = (
                       SELECT term FROM history WHERE filing_id = %s AND action = 'SEARCHED'
                       ORDER BY id DESC LIMIT 1)""",
                [f"The search failed, so nothing changed. {reason}", filing_id, filing_id],
            )
            return
        cursor = await connection.execute(
            """UPDATE filings SET status = 'FAILED', working = NULL, failure_reason = %s
               WHERE id = %s AND status = ANY(%s) RETURNING id""",
            [reason, filing_id, [*READING, "FINALISING"]],
        )
        if await cursor.fetchone():
            await remember(connection, filing_id, "FAILED", reason=reason)


async def load_pages(connection: Connection, filing_id: str) -> list[Page]:
    cursor = await connection.execute(
        "SELECT number, text, words FROM pages WHERE filing_id = %s ORDER BY number", [filing_id]
    )
    return [
        Page(row["number"], row["text"], [tuple(word) for word in row["words"]])
        for row in await cursor.fetchall()
    ]


def _compact(value: object) -> str:
    return json.dumps(value, separators=(",", ":"))


async def save_terms(connection: Connection, filing_id: str, terms: list[Term]) -> None:
    """Save what was read and open the review."""
    company = next(term for term in terms if term.name == "company_name")
    async with connection.transaction():
        cursor = await connection.execute(
            """UPDATE filings SET status = 'IN_REVIEW', working = NULL, company_name = %s
               WHERE id = %s AND status = ANY(%s) RETURNING id""",
            [company.value if company.status == "VERIFIED" else None, filing_id, READING],
        )
        if not await cursor.fetchone():
            return  # saved just before a crash, so people may have worked on it since
        await write_terms(connection, filing_id, terms)
        await remember(connection, filing_id, "READ")


async def write_terms(connection: Connection, filing_id: str, terms: list[Term]) -> None:
    async with connection.cursor() as rows:
        await rows.executemany(
            """INSERT INTO terms (filing_id, name, status, value, written, quote, page,
                                  quote_boxes, value_boxes, note, proven, doubt, conflict)
               VALUES (%(filing_id)s, %(name)s, %(status)s, %(value)s, %(written)s, %(quote)s,
                       %(page)s, %(quote_boxes)s, %(value_boxes)s, %(note)s, %(proven)s, %(doubt)s,
                       %(conflict)s)
               ON CONFLICT (filing_id, name) DO UPDATE SET
                   status = excluded.status, value = excluded.value, written = excluded.written,
                   quote = excluded.quote, page = excluded.page, note = excluded.note,
                   quote_boxes = excluded.quote_boxes, value_boxes = excluded.value_boxes,
                   proven = excluded.proven, doubt = excluded.doubt,
                   conflict = excluded.conflict""",
            [
                asdict(term)
                | {
                    "filing_id": filing_id,
                    "quote_boxes": Jsonb(term.quote_boxes),
                    "value_boxes": Jsonb(term.value_boxes),
                    "conflict": Jsonb(term.conflict) if term.conflict else None,
                }
                for term in terms
            ],
        )
