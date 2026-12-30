"""Search again with a hint: a person says where to look, and the term's own agent goes there.

A hint is only advice. What the agent brings back passes the same checks as everything else, and
it replaces what was there only if it is at least as good.
"""

from dataclasses import fields, replace

from caace import agents, filings, memory
from caace.auth import User
from caace.review import (
    Connection,
    Invalid,
    Refused,
    Unknown,
    event_of,
    load_groups,
    lock,
    remember,
)
from caace.verify import Term, proven_dates, settle, verify, with_conflict

# In the agents' notes, 0 and 1 are the two rounds of reading and 2 is after the approval.
ROUNDS_BEFORE = 2


async def send(
    connection: Connection, filing_id: str, user: User, *, version: int, name: str, hint: str
) -> None:
    """Close the review for now. The caller queues the workflow, which does the search."""
    if name not in (await event_of(connection, filing_id)).fields:
        raise Unknown("This term doesn't exist.")
    if not hint.strip():
        raise Invalid("Give a hint, such as a page or words to look for.")
    await lock(connection, filing_id, version)
    if name in await _set_by_people(connection, filing_id):
        raise Refused("A person already set this value, so no agent may change it.")
    await connection.execute("UPDATE filings SET status = 'SEARCHING' WHERE id = %s", [filing_id])
    await remember(connection, filing_id, "SEARCHED", user, term=name, reason=hint.strip())


async def carry_out(connection: Connection, filing_id: str) -> None:
    """Do the newest search and open the review again. Does nothing if that already happened."""
    if await filings.status_of(connection, filing_id) != "SEARCHING":
        return
    cursor = await connection.execute(
        """SELECT term, reason, count(*) OVER () AS searches FROM history
           WHERE filing_id = %s AND action = 'SEARCHED' ORDER BY id DESC LIMIT 1""",
        [filing_id],
    )
    search = await cursor.fetchone()
    assert search  # noqa: S101  # `send` saved it together with the status
    name, round_ = search["term"], ROUNDS_BEFORE + search["searches"]
    event = await event_of(connection, filing_id)
    before = await _load_terms(connection, filing_id)
    pages = await filings.load_pages(connection, filing_id)

    old, agent = before[name], agents.agent_of(event, name)
    await agents.start(connection, filing_id, agent)
    order = f"The person who reviews this filing gives you a hint: {search['reason']}"
    if old.written:
        order += f"\nUntil now: {old.written} (quote: {old.quote}). They may think it is wrong."
    lessons = await memory.recall(
        connection,
        event,
        {name: memory.situation(event.fields[name], old.note or "Found nothing.")},
    )
    answer = await agents.look_again(
        connection, event, filing_id, round_, agent, {name: order}, lessons, pages
    )
    asked = event.fields[name]
    found = verify(asked, answer[name].value, answer[name].quote, pages)
    dates = proven_dates(event, [term for term in before.values() if term.name != name])
    new = with_conflict(asked, found, pages, dates)
    if new.proven:
        await agents.start(connection, filing_id, "critic")
        doubt = (await agents.criticise(connection, event, [new], pages))[name]
        new = replace(new, doubt=doubt)
        text = f"Doubts this quote: {doubt}" if doubt else "Agreed with this quote."
        await agents.note(connection, filing_id, round_, "critic", 0, text)

    by_people = await _set_by_people(connection, filing_id)
    after = {
        term.name: term for term in settle(event, [*(before | {name: new}).values()], by_people)
    }
    # What this one answer changes about the others: they may fit together now, or no longer.
    others = [
        after[term.name]
        for term in settle(event, [*before.values()], by_people)
        if term.name != name and term != after[term.name]
    ]
    await _save(connection, filing_id, old, after[name], others)


async def _save(
    connection: Connection, filing_id: str, old: Term, new: Term, others: list[Term]
) -> None:
    accepted = _worth(new) > _worth(old) or (new.proven and _worth(new) == _worth(old))
    async with connection.transaction():
        cursor = await connection.execute(
            """UPDATE filings SET status = 'IN_REVIEW', working = NULL, version = version + 1
               WHERE id = %s AND status = 'SEARCHING' RETURNING id""",
            [filing_id],
        )
        if not await cursor.fetchone():
            return
        if accepted:
            await filings.write_terms(connection, filing_id, [new, *others])
            if new.name == "company_name":
                await connection.execute(
                    "UPDATE filings SET company_name = %s WHERE id = %s",
                    [new.value if new.status == "VERIFIED" else None, filing_id],
                )
        await remember(
            connection,
            filing_id,
            "SEARCH_ENDED",
            term=new.name,
            old_value=old.value,
            new_value=new.value if accepted else old.value,
            reason=_result(old, new, accepted),
        )


def _worth(term: Term) -> int:
    if term.status == "VERIFIED":
        return 3
    return 2 if term.proven else 1 if term.status == "NEEDS_CHECK" else 0


def _result(old: Term, new: Term, accepted: bool) -> str:
    if new.status == "NOT_FOUND":
        return "The agent found nothing, so nothing changed."
    if not accepted:
        return f"The agent found “{new.written}”, but nothing changed. {new.note}"
    if new.status == "NEEDS_CHECK":
        return f"The agent found something on page {new.page or '?'} that needs a check. {new.note}"
    if new.value == old.value and old.status == "VERIFIED":
        return f"The agent found the same value again, on page {new.page}."
    return f"The agent found it, proven on page {new.page}."


async def _load_terms(connection: Connection, filing_id: str) -> dict[str, Term]:
    """The terms as they were read, without people's corrections."""
    cursor = await connection.execute("SELECT * FROM terms WHERE filing_id = %s", [filing_id])
    names = [field.name for field in fields(Term)]
    return {
        row["name"]: Term(**{name: row[name] for name in names}) for row in await cursor.fetchall()
    }


async def _set_by_people(connection: Connection, filing_id: str) -> dict[str, str | None]:
    return {
        term.name: term.value
        for group in await load_groups(connection, filing_id)
        for term in group.terms
        if term.correction
    }
