"""Which passages the AI gets to read."""

import httpx
import pytest

from caace import search
from caace.fields import EVENTS
from caace.pdf import PIECE_LIMIT, Passage, split_into_pieces


async def add(connection, texts: list[tuple[int, str]], event: str = "OPEN_OFFER") -> str:
    cursor = await connection.execute(
        """INSERT INTO filings (filename, sha256, event_type, page_count)
           VALUES ('a.pdf', %s, %s, 40) RETURNING id""",
        ["a" * 64, event],
    )
    filing_id = str((await cursor.fetchone())["id"])
    prepared = await search.prepare([Passage(page, text) for page, text in texts])
    await search.save(connection, filing_id, prepared)
    return filing_id


async def test_names_always_bring_the_cover_page(connection, monkeypatch):
    """It names the companies, often in words that no search ranks high."""
    texts = [(1, "NEEM TOOLS"), (1, "Email: office@example.com")]
    texts += [
        (number, f"Definitions: Target Company and Acquirer, term {number}, price per share")
        for number in range(2, 40)
    ]
    filing_id = await add(connection, texts)
    names = EVENTS["OPEN_OFFER"].groups[0]
    assert names.fields[0].kind == "name"
    # There is room for only a few passages, and the cover page is among them.
    found = await search.find_passages(connection, filing_id, names, 400)
    assert texts[0][1] in [passage.text for passage in found]
    assert any(passage.page > 1 for passage in found)
    monkeypatch.setattr(search, "COVER_FOR_NAMES", 0)
    found = await search.find_passages(connection, filing_id, names, 400)
    assert texts[0][1] not in [passage.text for passage in found]


async def ranked(connection, way: str, filing_id: str, sought: str) -> list[int]:
    """The pages, the best first."""
    passages = await search._load(connection, filing_id)
    return [passages[key].page for key in await search._rank(connection, way, filing_id, sought)]


async def test_bm25(connection):
    filing_id = await add(
        connection,
        [
            (1, "offer offer offer offer offer offer"),  # a common word, again and again
            (2, "offer escrow " + "and many other words about something else " * 3),
            (3, "offer escrow"),  # the rare word, in a short passage
            (4, "offer"),
            (5, "nothing of that"),
        ],
    )
    found = await ranked(connection, search._BY_WORDS, filing_id, "The escrow of the offers")
    assert found == [3, 2, 1, 4]
    # What people type is never read as search commands.
    assert await ranked(connection, search._BY_WORDS, filing_id, "escrow & ! ( 'x' <->") == [3, 2]
    assert await ranked(connection, search._BY_WORDS, filing_id, "the of") == []


async def test_a_small_piece_finds_its_whole_passage(connection):
    filler = "The company was founded long ago and makes tools for farmers in many states.\n" * 12
    row = "Shareholders receive their money by bank transfer within ten days.\n"
    filing_id = await add(connection, [(1, filler), (2, filler + row + filler), (3, filler)])
    cursor = await connection.execute(
        "SELECT count(*) AS pieces FROM pieces GROUP BY passage_id ORDER BY passage_id"
    )
    assert [row["pieces"] >= 4 for row in await cursor.fetchall()] == [True] * 3
    [vector] = await search.embed(["When are shareholders paid?"])
    assert (await ranked(connection, search._BY_MEANING, filing_id, vector))[0] == 2
    found = await search.find(connection, filing_id, ["When are shareholders paid?"], 1)
    assert found.passages == [Passage(2, filler + row + filler)]


def test_pieces_hold_the_whole_passage():
    text = "\n".join(["Record Date | March 9, 2027"] * 30 + ["word " * 200, "The end"])
    pieces = split_into_pieces(text)
    assert all(len(piece) <= PIECE_LIMIT for piece in pieces)
    assert " ".join(" ".join(pieces).split()) == " ".join(text.split())
    assert len(pieces) < 10  # short lines share a piece


async def test_cohere_has_the_last_word_on_the_order(connection, cohere_replies):
    texts = [(1, "Payment of the price"), (2, "Payment date"), (3, "Date of the payment, too")]
    filing_id = await add(connection, texts)

    def last_first(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"results": [{"index": place} for place in (2, 1, 0)]})

    cohere_replies += [httpx.Response(429), last_first]
    own = await search.find(connection, filing_id, ["payment date"], 3)
    assert own.problem == "The Cohere usage limit is reached."
    sorted_ = await search.find(connection, filing_id, ["payment date"], 3)
    assert (sorted_.passages, sorted_.problem) == (own.passages[::-1], None)


async def test_other_wordings_find_what_the_question_does_not(connection, cohere_replies):
    texts = [(1, "Last date of settlement of bids")]
    texts += [(number, f"Money, money and money again, part {number}") for number in range(2, 9)]
    filing_id = await add(connection, texts)
    cohere_replies += [httpx.Response(429)] * 2
    alone = await search.find(connection, filing_id, ["When do I get money?"], 2)
    assert 1 not in [passage.page for passage in alone.passages]
    wordings = ["When do I get money?", "Settlement of bids", "Date of settlement"]
    more = await search.find(connection, filing_id, wordings, 2)
    assert 1 in [passage.page for passage in more.passages]


@pytest.mark.parametrize("searches", [["anything"], ["one", "two"]])
async def test_nothing_to_find(connection, searches):
    filing_id = await add(connection, [])
    assert await search.find(connection, filing_id, searches, 5) == search.Found([], None)
