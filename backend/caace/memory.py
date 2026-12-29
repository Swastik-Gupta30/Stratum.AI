"""Correction memory: what people's corrections teach about reading the next filing.

A lesson says what went wrong and where the right value stood. It never holds a value: those belong
to one filing, and an agent that knew an old one might "find" it again. Lessons are only learned
from approved filings, and an approver can remove one.
"""

import re
from datetime import datetime

from psycopg.rows import DictRow
from pydantic import BaseModel

from caace import search
from caace.fields import EVENTS, Event, Field
from caace.review import Connection, FilingTerm, Report
from caace.verify import read_values

PER_TERM = 2  # in one question to an agent

_MONTHS = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may(?=\W+\d)|june?|july?|aug(?:ust)?"
    r"|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.IGNORECASE,
)
# "One" on its own stays: it is mostly a pronoun, as in "the wrong one".
_WORD = (
    r"(?:two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|(?:thir|four|fif|six|seven"
    r"|eigh|nine)teen|(?:twen|thir|for|fif|six|seven|eigh|nine)ty|hundred|thousand|lakh|lac"
    r"|crore|million|billion)s?"
)
_SPELLED = re.compile(
    rf"\b(?:one[\s-]+)?{_WORD}(?:[\s-]+(?:and\s+)?(?:one|{_WORD}))*\b", re.IGNORECASE
)


def without_values(text: str, *names: str | None) -> str:
    """The text with "#" for every number and month, in digits or words, and "…" for the names."""
    for name in names:
        if name:
            text = re.sub(re.escape(name), "…", text, flags=re.IGNORECASE)
    text = _SPELLED.sub("#", _MONTHS.sub("#", text))
    return " ".join(re.sub(r"\d[\d,./:-]*\d|\d", "#", text).split())


async def learn(connection: Connection, filing_id: str) -> int:
    """Save a lesson for every correction in an approved report. Returns how many there are.

    A correction that was undone again teaches nothing.
    """
    cursor = await connection.execute(
        """SELECT content, event_type, company_name FROM reports JOIN filings ON id = filing_id
           WHERE filing_id = %s""",
        [filing_id],
    )
    row = await cursor.fetchone()
    if not row:
        raise LookupError(f"Filing {filing_id} has no report")
    report = Report.model_validate(row["content"])
    cursor = await connection.execute(
        "SELECT name, status, value, note FROM terms WHERE filing_id = %s", [filing_id]
    )
    read = {term["name"]: term for term in await cursor.fetchall()}
    corrected = [
        term
        for group in report.groups
        for term in group.terms
        if term.correction
        and (read[term.name]["status"], read[term.name]["value"]) != ("VERIFIED", term.value)
    ]
    for term in corrected:
        assert term.correction  # noqa: S101  # for the type checker
        first = read[term.name]
        names = [row["company_name"]]
        if term.kind == "name":
            names += [term.value, first["value"]]
        problem = without_values(_problem(first, term), *names)
        reason = without_values(term.correction.reason, *names)
        field = EVENTS[row["event_type"]].fields[term.name]
        wording = await _wording(connection, filing_id, field, term)
        [meaning] = await search.embed([f"{term.label}. {problem} {reason}"])
        await connection.execute(
            """INSERT INTO lessons (filing_id, event_type, term, problem, reason, wording, meaning)
               VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (filing_id, term) DO NOTHING""",
            [
                filing_id,
                row["event_type"],
                term.name,
                problem,
                reason,
                wording and without_values(wording, *names),
                meaning,
            ],
        )
    return len(corrected)


def _problem(first: DictRow, now: FilingTerm) -> str:
    if first["status"] == "NOT_FOUND":
        return "The AI found nothing."
    if now.value is None:
        return "The AI gave a value, but the filing doesn't state one."
    if first["status"] == "VERIFIED":
        return "The AI took another value, with a quote that seemed to prove it."
    if first["value"] == now.value:
        return f"The AI's value was right, but it was questioned. {first['note']}"
    return f"The AI couldn't prove its value. {first['note']}"


async def _wording(
    connection: Connection, filing_id: str, field: Field, term: FilingTerm
) -> str | None:
    """How the filing puts the right value, if it stands there next to the words we expect."""
    if term.value is None or term.kind in ("name", "yes_no"):
        return None  # without its value, such a wording would say nothing or give it away
    cursor = await connection.execute(
        "SELECT text FROM passages WHERE filing_id = %s ORDER BY id", [filing_id]
    )
    for row in await cursor.fetchall():
        text: str = row["text"]
        for found in read_values(field.kind, text, in_cell=field.in_cell):
            before = text[max(0, found.start - 160) : found.start]
            if found.value == term.value and field.cue.search(before + text[found.start :][:1]):
                after = text[found.start : found.end + 40]
                if found.start > 160:  # don't begin or end in the middle of a word
                    before = before.partition(" ")[2]
                if found.end + 40 < len(text):
                    after = after.rpartition(" ")[0]
                return before + after
    return None


async def recall(
    connection: Connection, event: Event, situations: dict[str, str]
) -> dict[str, list[str]]:
    """Lessons for these terms from filings of the same type, as lines for an agent. The ones about
    the most similar situation come first. `situations` says for each term what the agent is facing.
    """
    cursor = await connection.execute(
        "SELECT DISTINCT term FROM lessons WHERE event_type = %s AND term = ANY(%s)",
        [event.id, list(situations)],
    )
    known = [row["term"] for row in await cursor.fetchall()]
    lessons = {}
    vectors = await search.embed([situations[name] for name in known]) if known else []
    for name, vector in zip(known, vectors, strict=True):
        cursor = await connection.execute(
            """SELECT problem, reason, wording FROM lessons
               WHERE event_type = %s AND term = %s
               ORDER BY meaning <=> %s::vector, id DESC LIMIT %s""",
            [event.id, name, vector, PER_TERM],
        )
        lessons[name] = [_line(row) for row in await cursor.fetchall()]
    return lessons


def _line(lesson: DictRow) -> str:
    text = (
        f"Lesson from another filing, without its values: {lesson['problem']} "
        f"A person corrected it: “{lesson['reason']}”."
    )
    return f"{text} There it stood like this: “{lesson['wording']}”." if lesson["wording"] else text


def situation(field: Field, problem: str | None = None) -> str:
    return f"{field.label}. {problem or field.wording}"


# ---- For the site ----


class Lesson(BaseModel):
    id: int
    label: str
    company_name: str | None
    problem: str
    reason: str
    wording: str | None
    created_at: datetime


async def load_lessons(connection: Connection) -> list[Lesson]:
    cursor = await connection.execute(
        """SELECT lessons.*, company_name FROM lessons JOIN filings ON filings.id = filing_id
           ORDER BY lessons.id DESC LIMIT 200"""
    )
    return [
        Lesson.model_validate({**row, "label": EVENTS[row["event_type"]].fields[row["term"]].label})
        for row in await cursor.fetchall()
    ]


async def forget(connection: Connection, lesson_id: int) -> bool:
    cursor = await connection.execute("DELETE FROM lessons WHERE id = %s RETURNING id", [lesson_id])
    return await cursor.fetchone() is not None
