"""Compare three ways to search a filing, without any AI model that writes text.

    docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples \
        api python accuracy/compare_search.py [name of a filing ...]

For every answer in filings.json that the filing gives, it looks whether the passages that the AI
would get contain a quote that proves it. Statements over many lines can be missed by this script
although the AI would find them, so compare the three numbers, and don't read one on its own.
It uses the filings that were used while building, unless you name others. Most of the time goes
into turning the passages into vectors: about a minute for each long filing.
"""

import asyncio
import os
import sys
from collections import Counter
from unittest import mock

from measure import get_pdf, prepare_database

from caace import search
from caace.accuracy import load_answers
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
                    claims = [name for name in answers if name in " ".join(quote.split())]
                else:
                    values = read_values(field.kind, quote, in_cell=field.in_cell)
                    claims = [quote[v.start : v.end] for v in values if v.value in answers]
                if any(
                    verify(field, claim, quote, [page]).status == "VERIFIED" for claim in claims
                ):
                    return True
    return False


async def main() -> None:
    known = load_answers()
    names = sys.argv[1:] or [name for name, given in known.items() if not given.held_back]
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
                                found[way] += is_provable(field, values, got)
            await connection.execute("DELETE FROM filings WHERE id = %s", [row["id"]])
            print(name, dict(found), "of", asked, flush=True)


if __name__ == "__main__":
    prepare_database()
    asyncio.run(main())
