"""Which passages the AI gets to read."""

from caace import search
from caace.fields import EVENTS


async def test_names_always_bring_the_cover_page(connection):
    """It names the companies, often in words that neither search ranks high."""
    event = EVENTS["OPEN_OFFER"]
    texts = [(1, "TO THE SHAREHOLDERS OF NEEM TOOLS LIMITED"), (1, "Email: office@example.com")]
    texts += [
        (number, f"Definitions: Target Company and Acquirer, term {number}, price per share")
        for number in range(2, 40)
    ]
    cursor = await connection.execute(
        """INSERT INTO filings (filename, sha256, event_type, page_count)
           VALUES ('a.pdf', %s, 'OPEN_OFFER', 40) RETURNING id""",
        ["a" * 64],
    )
    filing_id = str((await cursor.fetchone())["id"])
    vectors = await search.embed([text for _, text in texts])
    for (number, text), vector in zip(texts, vectors, strict=True):
        await connection.execute(
            "INSERT INTO passages (filing_id, page, text, meaning) VALUES (%s, %s, %s, %s)",
            [filing_id, number, text, vector],
        )
    names, dates = event.groups[0], event.groups[1]
    assert names.fields[0].kind == "name" and all(field.kind != "name" for field in dates.fields)
    # There is room for only a few passages, and the cover page is among them.
    found = await search.find_passages(connection, filing_id, names, 400)
    assert texts[0][1] in [passage.text for passage in found]
    assert any(passage.page > 1 for passage in found)
    found = await search.find_passages(connection, filing_id, dates, 400)
    assert texts[0][1] not in [passage.text for passage in found]
