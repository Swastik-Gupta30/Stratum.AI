"""Measure what each part of the search adds.

    docker compose run --rm --no-deps -v ./backend/accuracy:/app/accuracy -v ./samples:/samples \
        api python accuracy/compare_search.py [name of a filing ...]

It uses every answer in filings.json that the filing gives, and saves the results in search.json for
the Accuracy page. A passage counts as right if it holds a quote that proves the answer.

- Terms: do the passages that the AI gets for its first reading hold the proof of the value?
- Questions: questions.json has an everyday question for each term, written before any search was
  tried on them. At which place is the first passage with the proof?

Run it for all filings after a change to the search. Statements over many lines can be missed by
this script although the AI would find them, so compare the numbers, and don't read one on its own.
It leaves out new filings (`held_back`, not read yet), unless you name them.

Other wordings come from the AI (one short call for each of the questions, then they are saved), and
Cohere is asked once for each answer: more than 300 of the 1,000 calls a month of a trial key, at
most 10 a minute. So it takes over half an hour. Results are saved after each filing.
"""

import asyncio
import json
import re
import sys
from collections import Counter
from collections.abc import Awaitable, Callable
from datetime import date
from unittest import mock

from measure import add, get_pdf, prepare_database

from caace import ai, ask, search
from caace.accuracy import FILES, SavedSearch, Searched, load_answers, load_readings, load_search
from caace.db import connect
from caace.extract import PASSAGE_CHARACTERS
from caace.fields import EVENTS, Field
from caace.pdf import Page, Passage, extract, split_into_passages
from caace.verify import read_values, verify

KEYWORDS, WORDS, MEANING = search._BY_KEYWORDS, search._BY_WORDS, search._BY_MEANING

# Close to how CAACE searched before: Postgres's own ranking, and the meaning of whole passages.
ANY_WORD = KEYWORDS.replace(
    "to_tsquery('english', %(sought)s)",
    "CAST(replace(CAST(plainto_tsquery('english', %(sought)s) AS text), '&', '|') AS tsquery)",
)
WHOLE = """
    SELECT id FROM passages JOIN whole ON passage_id = id WHERE filing_id = %(filing)s
    ORDER BY meaning <=> %(sought)s::vector, id
"""
assert ANY_WORD != KEYWORDS, "search.py has changed: change this replacement too"

Ways = dict[str, str]  # what to use for a way to rank. One that isn't there is left out.

FOR_TERMS: dict[str, Ways] = {  # the first is the one that CAACE uses
    "All three": {KEYWORDS: KEYWORDS, WORDS: WORDS, MEANING: MEANING},
    "Without BM25": {KEYWORDS: KEYWORDS, MEANING: MEANING},
    "Without small pieces": {KEYWORDS: KEYWORDS, WORDS: WORDS, MEANING: WHOLE},
    "Without both": {KEYWORDS: KEYWORDS, MEANING: WHOLE},
}
# Each adds one thing. The last is the one that CAACE uses.
FOR_QUESTIONS: dict[str, tuple[Ways, bool, bool]] = {  # the ways, other wordings, Cohere
    "Keywords and meaning": ({WORDS: ANY_WORD, MEANING: WHOLE}, False, False),
    "BM25 for the keywords": ({WORDS: WORDS, MEANING: WHOLE}, False, False),
    "Small pieces for the meaning": ({WORDS: WORDS, MEANING: MEANING}, False, False),
    "Other wordings by AI": ({WORDS: WORDS, MEANING: MEANING}, True, False),
    "Cohere sorts the best 30": ({WORDS: WORDS, MEANING: MEANING}, True, True),
}
assert search.SORTED_BY_COHERE == 30


Rank = Callable[..., Awaitable[list[int]]]


def using(ways: Ways) -> Rank:
    real = search._rank

    async def rank(connection: search.Connection, way: str, filing: str, sought: str) -> list[int]:
        return await real(connection, ways[way], filing, sought) if way in ways else []

    return rank


sort_with_cohere = ai.rerank


async def unsorted(connection: search.Connection, query: str, texts: list[str]) -> list[int]:
    return list(range(len(texts)))


async def patient(connection: search.Connection, query: str, texts: list[str]) -> list[int]:
    while True:
        try:
            return await sort_with_cohere(connection, query, texts)
        except ai.AIError as error:
            if "usage limit" not in str(error):
                sys.exit(str(error))
            await asyncio.sleep(7)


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


def save(name: str, searched: Searched) -> None:
    file = FILES / "search.json"
    filings = load_search().filings if file.exists() else {}
    saved = SavedSearch(measured_on=date.today(), filings=filings | {name: searched})
    file.write_text(saved.model_dump_json(indent=1) + "\n", encoding="utf-8", newline="\n")


async def main() -> None:
    known, readings = load_answers(), load_readings()[2]
    questions = json.loads((FILES / "questions.json").read_text(encoding="utf-8"))
    names = sys.argv[1:] or [
        n for n, given in known.items() if not given.held_back or n in readings
    ]
    asked = 0
    found: Counter[str] = Counter()
    async with await connect() as connection:
        await connection.execute("CREATE TEMP TABLE whole (passage_id bigint, meaning vector(384))")
        for name in names:
            given = known[name]
            event = EVENTS[given.event_type]
            answers = {
                field: value if isinstance(value, list) else [value]
                for field, value in given.terms.items()
                if value
            }
            content = get_pdf(name, given)
            filing_id = await add(connection, name, event.id, content)
            passages = split_into_passages(extract(content))
            await search.save(connection, filing_id, await search.prepare(passages))
            stored = await search._load(connection, filing_id)
            vectors = await search.embed([passage.text for passage in stored.values()])
            async with connection.cursor() as rows:
                await rows.executemany(
                    "INSERT INTO whole VALUES (%s, %s)", list(zip(stored, vectors, strict=True))
                )

            missed: dict[str, list[str]] = {}
            for way, ways in FOR_TERMS.items():
                with mock.patch.object(search, "_rank", using(ways)):
                    missed[way] = [
                        field.name
                        for group in event.groups
                        for got in [
                            await search.find_passages(
                                connection, filing_id, group, PASSAGE_CHARACTERS
                            )
                        ]
                        for field in group.fields
                        if field.name in answers
                        and not is_provable(field, answers[field.name], got)
                    ]
                found[way] += len(answers) - len(missed[way])

            places: dict[str, dict[str, int | None]] = {way: {} for way in FOR_QUESTIONS}
            for field in answers:
                question = questions[event.id][field]
                wordings = await ask.reword(connection, event, question)
                for way, (ways, reworded, by_cohere) in FOR_QUESTIONS.items():
                    sort = patient if by_cohere else unsorted
                    with (
                        mock.patch.object(search, "_rank", using(ways)),
                        mock.patch.object(ai, "rerank", sort),
                    ):
                        searches = [question, *wordings] if reworded else [question]
                        got = (await search.find(connection, filing_id, searches, 30)).passages
                    places[way][field] = next(
                        (
                            place
                            for place, passage in enumerate(got, 1)
                            if is_provable(event.fields[field], answers[field], [passage])
                        ),
                        None,
                    )
            for way, by_field in places.items():
                found[way] += sum(1 for place in by_field.values() if place and place <= 5)
            asked += len(answers)
            await connection.execute("DELETE FROM filings WHERE id = %s", [filing_id])
            save(name, Searched(terms=missed, questions=places))
            print(name, dict(found), "of", asked, flush=True)


if __name__ == "__main__":
    prepare_database()
    asyncio.run(main())
