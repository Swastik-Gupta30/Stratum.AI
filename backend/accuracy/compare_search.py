"""Compare three ways to search a filing, without any AI model that writes text.

    docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples \
        api python accuracy/compare_search.py [name of a filing ...]

For every answer in filings.json that the filing gives, it looks whether the passages that the AI
would get contain a quote that proves it, and saves the terms without one in search.json for the
Accuracy page. Run it for all filings after a change to the search. Statements over many lines can
be missed by this script although the AI would find them, so compare the three numbers, and don't
read one on its own. It leaves out new filings (`held_back`, not read yet), unless you name them.
Most of the time goes into turning the passages into vectors: about a minute for each long filing.
"""

import asyncio
import os
import re
import sys
from collections import Counter
from datetime import date
from unittest import mock

from measure import get_pdf, prepare_database

from caace import search
from caace.accuracy import FILES, SavedSearch, load_answers, load_readings, load_search
from caace.db import connect
from caace.extract import PASSAGE_CHARACTERS
from caace.fields import EVENTS, Field
from caace.pdf import Page, Passage, extract, split_into_passages
from caace.verify import read_values, verify

BOTH = search._SEARCH
WAYS = {
    "keywords and meaning": BOTH,
    "only keywords": BOTH.replace("1.0 / (60 + by_meaning.place) +", "0 +"),
    "only meaning": BOTH.replace("coalesce(1.0 / (60 + by_word.place), 0)", "0"),
}
assert len(set(WAYS.values())) == 3, "search.py has changed: change these replacements too"


def is_provable(field: Field, answers: list[str], passages: list[Passage]) -> bool:
    for passage in passages:
        page = Page(passage.page, passage.text, [(0, 0, 0, 0)] * len(passage.text.split()))
        lines = passage.text.split("\n")
        for first in range(len(lines)):
            for last in range(first + 1, first + 5):
                quote = "\n".join(lines[first:last])
                if field.kind == "name":
                    text = " ".join(quote.split())  # titles are often in capitals
                    names = "|".join(re.escape(name) for name in answers)
                    claims = re.findall(names, text, re.IGNORECASE)
                else:
                    values = read_values(field.kind, quote, in_cell=field.in_cell)
                    claims = [
                        v.value if field.kind == "yes_no" else quote[v.start : v.end]
                        for v in values
                        if v.value in answers
                    ]
                if any(
                    verify(field, claim, quote, [page]).status == "VERIFIED" for claim in claims
                ):
                    return True
    return False


def save(name: str, missed: dict[str, list[str]]) -> None:
    file = FILES / "search.json"
    filings = load_search().filings if file.exists() else {}
    saved = SavedSearch(measured_on=date.today(), filings=filings | {name: missed})
    file.write_text(saved.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")


async def main() -> None:
    known, readings = load_answers(), load_readings()[2]
    names = sys.argv[1:] or [
        n for n, given in known.items() if not given.held_back or n in readings
    ]
    found: Counter[str] = Counter()
    asked = 0
    async with await connect() as connection:
        for name in names:
            given = known[name]
            event = EVENTS[given.event_type]
            passages = split_into_passages(extract(get_pdf(name, given)))
            vectors = await search.embed([passage.text for passage in passages])
            cursor = await connection.execute(
                """INSERT INTO filings (filename, sha256, event_type, page_count)
                   VALUES (%s, %s, %s, 1) RETURNING id""",
                [name, os.urandom(32).hex(), event.id],
            )
            row = await cursor.fetchone()
            assert row
            for passage, vector in zip(passages, vectors, strict=True):
                await connection.execute(
                    "INSERT INTO passages (filing_id, page, text, meaning) VALUES (%s, %s, %s, %s)",
                    [row["id"], passage.page, passage.text, vector],
                )
            asked += sum(1 for answer in given.terms.values() if answer)
            missed: dict[str, list[str]] = {way: [] for way in WAYS}
            for way, sql in WAYS.items():
                with mock.patch.object(search, "_SEARCH", sql):
                    for group in event.groups:
                        got = await search.find_passages(
                            connection, str(row["id"]), group, PASSAGE_CHARACTERS
                        )
                        for field in group.fields:
                            answer = given.terms[field.name]
                            if answer:
                                values = answer if isinstance(answer, list) else [answer]
                                if is_provable(field, values, got):
                                    found[way] += 1
                                else:
                                    missed[way].append(field.name)
            await connection.execute("DELETE FROM filings WHERE id = %s", [row["id"]])
            save(name, missed)
            print(name, dict(found), "of", asked, flush=True)


if __name__ == "__main__":
    prepare_database()
    asyncio.run(main())
