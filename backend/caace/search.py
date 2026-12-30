"""Finding the passages of a filing that are likely to hold an answer.

For a term, CAACE knows how filings word it: `Field` holds its keywords and a typical sentence.
Questions and the words of an agent can be about anything, so `find` does more for them: it takes
several wordings at once, and lets Cohere sort what they bring up.

Searching by meaning compares with the small pieces of a passage, but gives the whole passage
back ("small-to-big"): a small piece is about one thing, and the AI needs the text around it.
"""

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import zip_longest

from fastembed import TextEmbedding
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from caace import ai
from caace.fields import Field, Group
from caace.pdf import Passage, split_into_pieces

Connection = AsyncConnection[DictRow]

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # the Dockerfile downloads it into the image


@lru_cache
def _model() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL)


async def embed(texts: list[str]) -> list[str]:
    """Each text's meaning as a vector, in the format pgvector reads."""

    def run() -> list[str]:
        return [str(vector.tolist()) for vector in _model().embed(texts, batch_size=32)]

    return await asyncio.to_thread(run)


Prepared = list[tuple[Passage, list[str]]]


async def prepare(passages: list[Passage]) -> Prepared:
    """Each passage with the meaning of its pieces. Takes long, so do it before a transaction."""
    pieces = [split_into_pieces(passage.text) for passage in passages]
    vectors = iter(await embed([piece for some in pieces for piece in some]))
    return [
        (passage, [next(vectors) for _ in some])
        for passage, some in zip(passages, pieces, strict=True)
    ]


async def save(connection: Connection, filing_id: str, prepared: Prepared) -> None:
    async with connection.cursor() as rows:
        await rows.executemany(
            """WITH passage AS (
                   INSERT INTO passages (filing_id, page, text) VALUES (%s, %s, %s) RETURNING id
               )
               INSERT INTO pieces SELECT id, unnest(%s::vector[]) FROM passage""",
            [(filing_id, passage.page, passage.text, vectors) for passage, vectors in prepared],
        )


# ---- Three ways to rank the passages of a filing ----


_BY_KEYWORDS = """
    SELECT id FROM passages, to_tsquery('english', %(sought)s) AS query
    WHERE filing_id = %(filing)s AND words @@ query
    ORDER BY ts_rank_cd(words, query, 1) DESC, id
"""

# BM25, which Postgres doesn't have. A word counts more if few passages have it, less each time it
# is repeated, and less in a long passage. 1.2 and 0.75 are the usual settings.
_BY_WORDS = """
    WITH asked AS (
        SELECT DISTINCT lexeme FROM unnest(to_tsvector('english', %(sought)s))
    ), sized AS (
        SELECT id, words, (SELECT sum(cardinality(positions)) FROM unnest(words)) AS size
        FROM passages WHERE filing_id = %(filing)s
    ), hits AS (
        SELECT id, size, lexeme, cardinality(word.positions) AS times
        FROM sized CROSS JOIN LATERAL unnest(words) AS word JOIN asked USING (lexeme)
    ), weights AS (
        SELECT lexeme,
            ln(1 + ((SELECT count(*) FROM sized) - count(*) + 0.5) / (count(*) + 0.5)) AS weight
        FROM hits GROUP BY lexeme
    )
    SELECT id FROM hits JOIN weights USING (lexeme), (SELECT avg(size) AS usual FROM sized)
    GROUP BY id
    ORDER BY sum(weight * times * 2.2 / (times + 1.2 * (0.25 + 0.75 * size / usual))) DESC, id
"""

_BY_MEANING = """
    SELECT id FROM passages JOIN pieces ON passage_id = id WHERE filing_id = %(filing)s
    GROUP BY id ORDER BY min(meaning <=> %(sought)s::vector), id
"""

# How deep each ranking goes. What is further down in all of them can't get to the top.
DEPTH = 60


async def _rank(connection: Connection, way: str, filing_id: str, sought: str) -> list[int]:
    cursor = await connection.execute(
        f"{way} LIMIT {DEPTH}", {"filing": filing_id, "sought": sought}
    )
    return [row["id"] for row in await cursor.fetchall()]


def _merge(rankings: list[list[int]]) -> list[int]:
    """One ranking from several. Their scores can't be compared, so a passage gets 1 / (60 + its
    place) from each ("reciprocal rank fusion").
    """
    scores: defaultdict[int, float] = defaultdict(float)
    for ranking in rankings:
        for place, key in enumerate(ranking, 1):
            scores[key] += 1 / (60 + place)
    return sorted(scores, key=lambda key: (-scores[key], key))


async def _load(connection: Connection, filing_id: str) -> dict[int, Passage]:
    cursor = await connection.execute(
        "SELECT id, page, text FROM passages WHERE filing_id = %s", [filing_id]
    )
    return {row["id"]: Passage(row["page"], row["text"]) for row in await cursor.fetchall()}


# ---- Searching for a term ----


# Every filing names its companies on the first page, often in capitals and far from words such as
# "Definitions".
COVER_FOR_NAMES = 2


async def _rank_for(
    connection: Connection, filing_id: str, field: Field, vector: str, passages: dict[int, Passage]
) -> list[int]:
    ranking = _merge(
        [
            await _rank(connection, _BY_KEYWORDS, filing_id, field.keywords),
            await _rank(connection, _BY_WORDS, filing_id, field.wording),
            await _rank(connection, _BY_MEANING, filing_id, vector),
        ]
    )
    if field.kind != "name":
        return ranking
    cover = [key for key in ranking if passages[key].page == 1][:COVER_FOR_NAMES]
    return cover + [key for key in ranking if key not in cover]


async def find_for_term(
    connection: Connection, filing_id: str, field: Field, limit: int
) -> list[Passage]:
    """The passages that fit a term best, the best one first."""
    [vector] = await embed([field.wording])
    passages = await _load(connection, filing_id)
    ranking = await _rank_for(connection, filing_id, field, vector, passages)
    return [passages[key] for key in ranking[:limit]]


async def find_passages(
    connection: Connection, filing_id: str, group: Group, max_characters: int
) -> list[Passage]:
    """The best passages for every field of the group, in page order, within the size limit."""
    vectors = await embed([field.wording for field in group.fields])
    passages = await _load(connection, filing_id)
    rankings = [
        await _rank_for(connection, filing_id, field, vector, passages)
        for field, vector in zip(group.fields, vectors, strict=True)
    ]

    # Everyone's best passage first, then everyone's second best, until the space is used up.
    chosen: set[int] = set()
    space = max_characters
    for same_place in zip_longest(*(ranking[:10] for ranking in rankings)):
        for key in same_place:
            if key is not None and key not in chosen and len(passages[key].text) <= space:
                chosen.add(key)
                space -= len(passages[key].text)
    return [passages[key] for key in sorted(chosen)]


# ---- Searching for anything else ----


# Cohere reads this many passages for each search. More take longer and rarely help.
SORTED_BY_COHERE = 30


@dataclass(frozen=True)
class Found:
    passages: list[Passage]  # the best one first
    problem: str | None  # why Cohere didn't sort them


async def find(connection: Connection, filing_id: str, searches: list[str], limit: int) -> Found:
    """The passages that fit best. `searches` are different wordings of one question; Cohere sorts
    by the first. Without Cohere the order is less good, but a search never fails for that.
    """
    passages = await _load(connection, filing_id)
    ranking = _merge(
        [
            ranking
            for sought, vector in zip(searches, await embed(searches), strict=True)
            for ranking in (
                await _rank(connection, _BY_WORDS, filing_id, sought),
                await _rank(connection, _BY_MEANING, filing_id, vector),
            )
        ]
    )
    found = [passages[key] for key in ranking[:SORTED_BY_COHERE]]
    if not found:
        return Found([], None)
    try:
        order = await ai.rerank(connection, searches[0], [passage.text for passage in found])
    except ai.AIError as error:
        return Found(found[:limit], str(error))
    return Found([found[place] for place in order[:limit]], None)
