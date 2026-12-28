"""Finding the passages of a filing that are likely to hold a term, by keyword and by meaning."""

import asyncio
from functools import lru_cache

from fastembed import TextEmbedding
from psycopg import AsyncConnection
from psycopg.rows import DictRow

from caace.fields import Group
from caace.pdf import Passage

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"  # the Dockerfile downloads it into the image


@lru_cache
def _model() -> TextEmbedding:
    return TextEmbedding(EMBEDDING_MODEL)


async def embed(texts: list[str]) -> list[str]:
    """Each text's meaning as a vector, in the format pgvector reads."""

    def run() -> list[str]:
        return [str(vector.tolist()) for vector in _model().embed(texts, batch_size=32)]

    return await asyncio.to_thread(run)


# Each search ranks the passages its own way, and scores can't be compared between them. So a
# passage gets 1 / (60 + its place) from each search ("reciprocal rank fusion").
_SEARCH = """
    WITH by_word AS (
        SELECT id, row_number() OVER (ORDER BY ts_rank_cd(words, query, 1) DESC, id) AS place
        FROM passages, to_tsquery('english', %(keywords)s) AS query
        WHERE filing_id = %(filing)s AND words @@ query
    ), by_meaning AS (
        SELECT id, row_number() OVER (ORDER BY meaning <=> %(vector)s::vector, id) AS place
        FROM passages WHERE filing_id = %(filing)s
    )
    SELECT id, page, text
    FROM passages JOIN by_meaning USING (id) LEFT JOIN by_word USING (id)
    ORDER BY 1.0 / (60 + by_meaning.place) + coalesce(1.0 / (60 + by_word.place), 0) DESC, id
    LIMIT 10
"""


async def find_passages(
    connection: AsyncConnection[DictRow], filing_id: str, group: Group, max_characters: int
) -> list[Passage]:
    """The best passages for every field of the group, in page order, within the size limit."""
    vectors = await embed([field.wording for field in group.fields])
    results = []
    for field, vector in zip(group.fields, vectors, strict=True):
        cursor = await connection.execute(
            _SEARCH, {"filing": filing_id, "keywords": field.keywords, "vector": vector}
        )
        results.append(await cursor.fetchall())

    # Everyone's best passage first, then everyone's second best, until the space is used up.
    chosen: dict[int, Passage] = {}
    space = max_characters
    for same_place in zip(*results, strict=True):
        for row in same_place:
            if row["id"] not in chosen and len(row["text"]) <= space:
                chosen[row["id"]] = Passage(row["page"], row["text"])
                space -= len(row["text"])
    return [chosen[key] for key in sorted(chosen)]
