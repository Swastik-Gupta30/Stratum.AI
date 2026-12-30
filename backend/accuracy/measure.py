"""Read real filings with the real AI, and save what it says in readings.json.

    docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples \
        api python accuracy/measure.py [name of a filing ...]

Without names, it reads those of filings.json that have no reading yet, as far as the quota of the
GROQ_API_KEY goes. It leaves out new ones (`held_back`): they are only new until their first
reading, so name them when everything else is final. It has a database of its own
(`caace_accuracy`), so your filings don't change. A filing takes 4 to 11 calls and 8,000 to 26,000
tokens. Groq's free plan allows 100 calls and 200,000 tokens a day for each model. With WAIT=1 it
waits until more quota is there, instead of stopping; meanwhile there is hardly any left for the app
itself.

After a change to the quote check, `python accuracy/measure.py --check-again` keeps the parts of the
filings that it looks at now. That needs the PDFs, but no AI.

READINGS=other.json saves to another file, for example to compare another LLM_MODEL.
"""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request
from datetime import date
from pathlib import Path
from typing import Any

import psycopg

SERVER = os.environ["DATABASE_URL"]
os.environ["DATABASE_URL"] = f"{SERVER.rsplit('/', 1)[0]}/caace_accuracy"

from caace import filings, workflow  # noqa: E402
from caace.accuracy import (  # noqa: E402
    FILES,
    Answers,
    Reading,
    compare,
    load_answers,
    load_readings,
    page_of,
    without_agents,
)
from caace.config import get_settings  # noqa: E402
from caace.db import connect  # noqa: E402
from caace.fields import EVENTS  # noqa: E402
from caace.pdf import Page, extract  # noqa: E402
from caace.verify import _find, assess, contradictions, verify  # noqa: E402

SAMPLES = Path("/samples")
WAIT = bool(os.environ.get("WAIT"))
READINGS = FILES / os.environ.get("READINGS", "readings.json")


def prepare_database() -> None:
    with psycopg.connect(SERVER, autocommit=True) as connection:
        name = "caace_accuracy"
        found = connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", [name])
        if not found.fetchone():
            connection.execute(f"CREATE DATABASE {name}")
    subprocess.run(["alembic", "upgrade", "head"], check=True, capture_output=True)


def get_pdf(name: str, given: Answers) -> bytes:
    file = next(iter((SAMPLES / name).glob("*.pdf")), SAMPLES / name / "filing.pdf")
    if not file.exists():
        request = urllib.request.Request(given.url, headers={"User-Agent": "Mozilla/5.0"})
        content = urllib.request.urlopen(request, timeout=120).read()
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
    content = file.read_bytes()
    if hashlib.sha256(content).hexdigest() != given.sha256:
        sys.exit(f"{file} isn't the file the answers were read from.")
    return content


def lines_around(
    given: Answers, reading: Reading, pages: list[Page], around: int
) -> dict[int, str]:
    """The lines of each quote, and those where the filing gives another value, with `around` more
    on each side.
    """
    kept: dict[int, set[int]] = {}

    def keep(page: Page, start: int, end: int) -> None:
        first, last = page.text.count("\n", 0, start), page.text.count("\n", 0, end)
        kept.setdefault(page.number, set()).update(range(max(0, first - around), last + around + 1))

    fields = EVENTS[given.event_type].fields
    for name, claim in [*reading.claims.items(), *(reading.replaced or {}).items()]:
        for found in _find(claim[1] or "", pages):
            keep(*found)
        for found in contradictions(fields[name], verify(fields[name], *claim, pages), pages):
            keep(*found)
    text = {page.number: page.text.split("\n") for page in pages}
    return {
        number: "\n".join(line for at, line in enumerate(text[number]) if at in kept[number])
        for number in sorted(kept)
    }


async def add(connection: Any, name: str, event_type: str, content: bytes) -> str:
    cursor = await connection.execute(
        """INSERT INTO filings (filename, sha256, event_type, page_count)
           VALUES (%s, %s, %s, 1) RETURNING id""",
        [name, os.urandom(32).hex(), event_type],  # so the same file can be read again
    )
    filing_id = str((await cursor.fetchone())["id"])
    await connection.execute("INSERT INTO filing_files VALUES (%s, %s)", [filing_id, content])
    return filing_id


async def second_look_cut_short(connection: Any, filing_id: str) -> bool:
    """The critic and the agents carry on without the AI, and only say so in their steps."""
    cursor = await connection.execute(
        "SELECT 1 FROM agent_steps WHERE filing_id = %s AND text LIKE '%%usage limit%%'",
        [filing_id],
    )
    return await cursor.fetchone() is not None


async def read(name: str, given: Answers) -> Reading:
    content = get_pdf(name, given)
    event = EVENTS[given.event_type]
    async with await connect() as connection:
        cursor = await connection.execute("SELECT now() AS now")
        begin = await cursor.fetchone()
        assert begin
        working = 0.0
        filing_id = await add(connection, name, event.id, content)
        while True:
            started = time.monotonic()
            failure = None
            try:
                await workflow.run(filing_id)
            except Exception as error:
                failure = str(error)
            working += time.monotonic() - started
            if not failure and await second_look_cut_short(connection, filing_id):
                # Start again: the replies so far are saved, so it gets back here at no cost.
                failure = "The Groq usage limit is reached."
                filing_id = await add(connection, name, event.id, content)
            if not (WAIT and failure and "usage limit" in failure):
                break
            print(f"{name}: waiting for the quota", flush=True)
            await asyncio.sleep(10 * 60)  # not counted; then it carries on where it was
        seconds = round(working)

        cursor = await connection.execute(
            """SELECT count(*) AS calls,
                      coalesce(sum(prompt_tokens + completion_tokens), 0) AS tokens
               FROM ai_replies WHERE created_at >= %s AND model <> %s""",
            [begin["now"], get_settings().rerank_model],
        )
        cost = await cursor.fetchone()
        assert cost
        pages = await filings.load_pages(connection, filing_id)
        reading = Reading(
            read_on=date.today(),
            seconds=seconds,
            calls=cost["calls"],
            tokens=cost["tokens"],
            pages=len(pages),
            failure=failure,
        )
        if failure:
            return reading

        first, state = await workflow.first_and_latest(connection, filing_id)
        reading.claims = {n: (said["value"], said["quote"]) for n, said in state["claims"].items()}
        reading.replaced = {
            n: (said["value"], said["quote"])
            for n, said in first["claims"].items()
            if said != state["claims"][n]
        }
        reading.doubts = {
            n: old["doubt"]
            for n, old in state["judged"].items()
            if old["doubt"] and reading.claims[n] == (old["value"], old["quote"])
        }
        keep_lines(given, reading, pages)
        return reading


def keep_lines(given: Answers, reading: Reading, pages: list[Page]) -> None:
    """As few lines as possible that lead to the same results as the whole filing."""

    def results(version: Reading, pages: list[Page]) -> list[tuple[str, str | None, str | None]]:
        terms = assess(EVENTS[given.event_type], version.claims, version.doubts, pages)
        return [(term.status, term.value, term.note) for term in terms]

    for around in (2, 5, 10, 20):
        reading.lines = lines_around(given, reading, pages, around)
        kept = [page_of(number, text) for number, text in reading.lines.items()]
        if all(
            results(version, kept) == results(version, pages)
            for version in (reading, without_agents(reading))
        ):
            return
    sys.exit("The saved lines give other results than the whole filing.")


def check_again(answers: dict[str, Answers]) -> None:
    """Without AI: keep other lines of the filings that were read, as the quote check needs now."""
    readings = load_readings()[2]
    for name, reading in readings.items():
        if not reading.failure:
            keep_lines(answers[name], reading, extract(get_pdf(name, answers[name])))
    save(readings)


def save(readings: dict[str, Reading]) -> None:
    settings = get_settings()
    models = {"model": settings.llm_model, "critic": settings.critic_model}
    saved = json.loads(READINGS.read_text(encoding="utf-8")) if READINGS.exists() else {}
    if {key: saved.get(key) for key in models} != models:
        saved = {**models, "filings": {}}
    for name, reading in readings.items():
        saved["filings"][name] = json.loads(reading.model_dump_json(exclude_defaults=True))
    text = json.dumps(saved, ensure_ascii=False, indent=1)
    READINGS.write_text(text + "\n", encoding="utf-8", newline="\n")


async def main() -> None:
    answers = load_answers()
    if sys.argv[1:] == ["--check-again"]:
        return check_again(answers)
    known = json.loads(READINGS.read_text(encoding="utf-8")) if READINGS.exists() else {}
    names = sys.argv[1:] or [
        name
        for name, given in answers.items()
        if name not in known.get("filings", {}) and not given.held_back
    ]
    for name in names:
        reading = await read(name, answers[name])
        if reading.failure and "usage limit" in reading.failure:
            sys.exit(f"{name}: {reading.failure} Not measured.")
        save({name: reading})
        result = compare(answers[name], reading)
        print(
            f"\n{name}: {result.counts} {reading.seconds} s, {reading.calls} calls, "
            f"{reading.tokens} tokens {reading.failure or ''}",
            flush=True,
        )
        for miss in result.misses:
            value = miss.value or miss.written
            print(f"  {miss.verdict}: {miss.label}: {value}, answer: {miss.answer}", flush=True)


if __name__ == "__main__":
    prepare_database()
    asyncio.run(main())
