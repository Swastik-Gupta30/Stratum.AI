"""The workflow of a filing, as a LangGraph graph.

    parse ─┬─ price_agent ───────┬─ check ── critic ─┬─ auditor ── save ── review
           ├─ dates_agent ───────┤                   │                    (pauses)
           └─ entitlement_agent ─┘                   │ problems, once
                   ▲                                 │
                   └────────── supervisor ◄──────────┘

    review ─┬─ learn ── write_report
            ├─ end, if rejected
            └─ search_again, with a person's hint ── back to review

LangGraph saves its progress after every step, under the id of the filing. So a workflow that was
stopped carries on where it was: after a crash, after a failure, or weeks later when a person has
decided. The saved progress holds which step comes next and what the agents claim so far. What the
filing says, what people changed and what they decided is in CAACE's own tables.

The supervisor chooses which specialists look again and for what. Code sets the limits: one round,
and a few moves each. See `agents`. The auditor only explains: see `auditor`.

A paused filing waits at the step named "review". Never rename that one.
"""

import operator
from typing import Annotated, Any, Literal, TypedDict, cast

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from caace import agents, auditor, extract, filings, hints, memory, report, search
from caace.ai import AIError
from caace.db import connect
from caace.fields import BUYBACK, Event, Group
from caace.pdf import Page
from caace.review import event_of
from caace.verify import Term, assess, verify

Claims = dict[str, tuple[str | None, str | None]]


class Said(TypedDict):
    """An AI's answer for one term. Nothing here is trusted: `verify` decides what is proven."""

    value: str | None
    quote: str | None


class Judged(Said):
    doubt: str | None  # what the critic holds against exactly this answer


class State(TypedDict):
    filing_id: str
    claims: Annotated[dict[str, Said], operator.or_]
    judged: Annotated[dict[str, Judged], operator.or_]
    round: int  # 0: the first reading, 1: the second look
    orders: dict[str, str]  # the supervisor's instruction for each term to look at again


def _claims(state: State) -> Claims:
    return {name: (said["value"], said["quote"]) for name, said in state["claims"].items()}


def _terms(event: Event, state: State, pages: list[Page]) -> list[Term]:
    """Where every term stands now."""
    doubts = {
        name: judged["doubt"]
        for name, judged in state["judged"].items()
        if judged["doubt"] and _claims(state)[name] == (judged["value"], judged["quote"])
    }
    return assess(event, _claims(state), doubts, pages)


def _labels(event: Event, names: list[str]) -> str:
    return ", ".join(event.fields[name].label for name in names)


# Every step opens its own connection. When a step fails, LangGraph stops the ones beside it, and
# stopping one in the middle of a query closes its connection.


async def _start_at(state: State) -> Literal["parse", "review"]:
    """Filings that were read before this workflow existed go straight to their review."""
    async with await connect() as connection:
        status = await filings.status_of(connection, state["filing_id"])
    return "parse" if status in filings.READING else "review"


async def _parse(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        filing_id = state["filing_id"]
        await agents.start(connection, filing_id, "reader")
        await filings.parse(connection, filing_id)
        cursor = await connection.execute(
            """SELECT (SELECT count(*) FROM pages WHERE filing_id = %(id)s) AS pages,
                      (SELECT count(*) FROM passages WHERE filing_id = %(id)s) AS passages""",
            {"id": filing_id},
        )
        row = await cursor.fetchone()
        if row:
            text = f"Read {row['pages']} pages and cut them into {row['passages']} passages."
            await agents.note(connection, filing_id, 0, "reader", 0, text)
    return {}


def _specialist(agent: str) -> Any:  # a step, like the others
    async def step(state: State) -> dict[str, Any]:
        look = _look_again if state["round"] else _read
        async with await connect() as connection:
            event = await event_of(connection, state["filing_id"])
            group = next(group for group in event.groups if group.agent == agent)
            await agents.start(connection, state["filing_id"], agent)
            return {"claims": await look(connection, event, state, group)}

    return step


async def _read(
    connection: filings.Connection, event: Event, state: State, group: Group
) -> dict[str, Said]:
    filing_id = state["filing_id"]
    await filings.show_step(connection, filing_id, "EXTRACTING")
    passages = await search.find_passages(connection, filing_id, group, extract.PASSAGE_CHARACTERS)
    lessons = await memory.recall(
        connection, event, {field.name: memory.situation(field) for field in group.fields}
    )
    claims = await extract.ask_for_terms(connection, group, passages, lessons)
    found = sum(claim.value is not None for claim in claims.values())
    text = f"Read {len(passages)} passages and gave {found} of {len(claims)} terms."
    if lessons:
        text += f" Used lessons about {_labels(event, list(lessons))}."
    await agents.note(connection, filing_id, 0, group.agent, 0, text)
    return {name: Said(value=claim.value, quote=claim.quote) for name, claim in claims.items()}


async def _look_again(
    connection: filings.Connection, event: Event, state: State, group: Group
) -> dict[str, Said]:
    """Only an answer that is better than the first one replaces it."""
    filing_id = state["filing_id"]
    orders = {
        field.name: f"Your supervisor: {state['orders'][field.name]}"
        for field in group.fields
        if field.name in state["orders"]
    }
    pages = await filings.load_pages(connection, filing_id)
    before = {term.name: term for term in _terms(event, state, pages)}
    try:
        answer = await agents.look_again(
            connection,
            event,
            filing_id,
            1,
            group.agent,
            orders,
            await _lessons(connection, event, before, orders),
            pages,
        )
    except AIError as error:
        # The first reading is still good, so a person can go on with that.
        text = f"Couldn't finish the second look. {error}"
        await agents.note(connection, filing_id, 1, group.agent, agents.MAX_MOVES + 1, text)
        return {}
    better = {}
    for name, claim in answer.items():
        status = verify(event.fields[name], claim.value, claim.quote, pages).status
        if status == "VERIFIED" or (status, before[name].status) == ("NEEDS_CHECK", "NOT_FOUND"):
            better[name] = Said(value=claim.value, quote=claim.quote)
    return better


async def _lessons(
    connection: filings.Connection, event: Event, terms: dict[str, Term], names: Any
) -> dict[str, list[str]]:
    return await memory.recall(
        connection,
        event,
        {
            name: memory.situation(event.fields[name], terms[name].note or "Found nothing.")
            for name in names
        },
    )


async def _check(state: State) -> dict[str, Any]:
    """Tell people what the quote check says. The steps after this one ask it again themselves."""
    async with await connect() as connection:
        await filings.show_step(connection, state["filing_id"], "CHECKING")
        await agents.start(connection, state["filing_id"], "check")
        event = await event_of(connection, state["filing_id"])
        terms = _terms(event, state, await filings.load_pages(connection, state["filing_id"]))
        by_status = {
            status: [term.name for term in terms if term.status == status]
            for status in ("VERIFIED", "NEEDS_CHECK", "NOT_FOUND")
        }
        text = f"{len(by_status['VERIFIED'])} of {len(terms)} terms are proven by their quotes."
        twice = [term.name for term in terms if term.conflict]
        if names := [name for name in by_status["NEEDS_CHECK"] if name not in twice]:
            text += f" Not proven: {_labels(event, names)}."
        if twice:
            text += f" The filing gives more than one value: {_labels(event, twice)}."
        if names := by_status["NOT_FOUND"]:
            text += f" Not found: {_labels(event, names)}."
        await agents.note(connection, state["filing_id"], state["round"], "check", 0, text)
    return {}


async def _critic(state: State) -> dict[str, Any]:
    """Judge every proven answer that the critic hasn't seen yet."""
    filing_id, claims = state["filing_id"], _claims(state)
    seen = {name: (old["value"], old["quote"]) for name, old in state["judged"].items()}
    async with await connect() as connection:
        event = await event_of(connection, filing_id)
        pages = await filings.load_pages(connection, filing_id)
        unseen = [name for name, claim in claims.items() if seen.get(name) != claim]
        new = [
            term
            for term in (verify(event.fields[name], *claims[name], pages) for name in unseen)
            if term.status == "VERIFIED"
        ]
        if not new:
            return {}
        await agents.start(connection, filing_id, "critic")
        doubts = await agents.criticise(connection, event, new, pages)
        doubted = [
            f"{event.fields[name].label}: {doubt}" for name, doubt in doubts.items() if doubt
        ]
        text = f"Agreed with {len(new) - len(doubted)} of {len(new)} quotes."
        await agents.note(
            connection, filing_id, state["round"], "critic", 0, " ".join([text, *doubted])
        )
    return {
        "judged": {
            name: Judged(value=claims[name][0], quote=claims[name][1], doubt=doubt)
            for name, doubt in doubts.items()
        }
    }


async def _after_critic(state: State) -> Literal["supervisor", "auditor"]:
    if state["round"]:
        return "auditor"
    async with await connect() as connection:
        event = await event_of(connection, state["filing_id"])
        terms = _terms(event, state, await filings.load_pages(connection, state["filing_id"]))
    return "supervisor" if any(_can_improve(term) for term in terms) else "auditor"


def _can_improve(term: Term) -> bool:
    """Whether a second look could help. If the filing itself gives two values, it can't."""
    return term.status != "VERIFIED" and (term.doubt is not None or term.conflict is None)


async def _supervisor(
    state: State,
) -> Command[Literal["price_agent", "dates_agent", "entitlement_agent", "auditor"]]:
    filing_id = state["filing_id"]
    async with await connect() as connection:
        event = await event_of(connection, filing_id)
        terms = _terms(event, state, await filings.load_pages(connection, filing_id))
        problems = {term.name: term for term in terms if _can_improve(term)}
        await agents.start(connection, filing_id, "supervisor")
        try:
            orders = await agents.supervise(
                connection,
                event,
                list(problems.values()),
                await _lessons(connection, event, problems, problems),
            )
        except AIError as error:
            text = f"Couldn't plan a second look. {error}"
            await agents.note(connection, filing_id, 1, "supervisor", 0, text)
            return Command(goto="auditor")
        for number, (name, order) in enumerate(orders.items()):
            what = "Look again" if order.look_again else "Left to a person"
            text = f"{event.fields[name].label}. {what}: {order.instruction}"
            await agents.note(connection, filing_id, 1, "supervisor", number, text)
    again = {name: order.instruction for name, order in orders.items() if order.look_again}
    if not again:
        return Command(goto="auditor")
    chosen: Any = sorted({f"{agents.agent_of(event, name)}_agent" for name in again})
    return Command(goto=chosen, update={"round": 1, "orders": again})


async def _auditor(state: State) -> dict[str, Any]:
    """Look for what explains the SEBI checks that aren't a pass. It can't change a result."""
    filing_id = state["filing_id"]
    async with await connect() as connection:
        event = await event_of(connection, filing_id)
        pages = await filings.load_pages(connection, filing_id)
        terms = {term.name: term for term in _terms(event, state, pages)}
        await agents.start(connection, filing_id, "auditor")
        await auditor.look(connection, filing_id, event, terms, pages, state["round"])
    return {}


async def _save(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        event = await event_of(connection, state["filing_id"])
        pages = await filings.load_pages(connection, state["filing_id"])
        await filings.save_terms(connection, state["filing_id"], _terms(event, state, pages))
    return {}


async def _review(state: State) -> Command[Literal["learn", "search_again", "__end__"]]:
    """Wait for a person. This step starts over when the workflow goes on, so it only reads."""
    async with await connect() as connection:
        status = await filings.status_of(connection, state["filing_id"])
    if status == "IN_REVIEW":
        interrupt("Waiting for a person to approve or reject this filing, or to give a hint")
    if status == "SEARCHING":
        return Command(goto="search_again")
    if status == "FINALISING":
        return Command(goto="learn")
    return Command(goto="__end__")


async def _search_again(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        await hints.carry_out(connection, state["filing_id"])
    return {}


async def _learn(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        await agents.start(connection, state["filing_id"], "memory")
        learned = await memory.learn(connection, state["filing_id"])
        if learned:
            text = f"Remembered {learned} corrections for later filings."
            if learned == 1:
                text = "Remembered 1 correction for later filings."
            await agents.note(connection, state["filing_id"], 2, "memory", 0, text)
    return {}


async def _write_report(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        await agents.start(connection, state["filing_id"], "writer")
        await report.finish(connection, state["filing_id"])
        cursor = await connection.execute(
            "SELECT summary_note FROM reports WHERE filing_id = %s", [state["filing_id"]]
        )
        row = await cursor.fetchone()
        text = "Worded the summary. Code put the approved values in."
        if row and row["summary_note"]:
            text = f"Code wrote the summary instead. {row['summary_note']}"
        await agents.note(connection, state["filing_id"], 2, "writer", 0, text)
    return {}


def _build() -> StateGraph[State, None, State, State]:
    graph = StateGraph(State)
    graph.add_node("parse", _parse)
    graph.add_node("check", _check)
    graph.add_node("critic", _critic)
    graph.add_node("supervisor", _supervisor)
    graph.add_node("auditor", _auditor)
    graph.add_node("save", _save)
    graph.add_node("review", _review)
    graph.add_node("search_again", _search_again)
    graph.add_node("learn", _learn)
    graph.add_node("write_report", _write_report)
    graph.add_conditional_edges(START, _start_at)
    # The same three for every type of filing. What each looks for depends on the type.
    for group in BUYBACK.groups:
        name = f"{group.agent}_agent"
        graph.add_node(name, _specialist(group.agent))
        graph.add_edge("parse", name)
        # Not one edge from all three: that would wait for those the supervisor didn't choose.
        # Those that run do so in the same step, so the check still runs once, after the last.
        graph.add_edge(name, "check")
    graph.add_edge("check", "critic")
    graph.add_conditional_edges("critic", _after_critic)
    graph.add_edge("auditor", "save")
    graph.add_edge("save", "review")
    graph.add_edge("search_again", "review")
    graph.add_edge("learn", "write_report")
    graph.add_edge("write_report", END)
    return graph


GRAPH = _build()


async def first_and_latest(connection: Any, filing_id: str) -> tuple[State, State]:
    """What the agents claimed before the critic and the second look, and what they claim now."""
    graph = GRAPH.compile(checkpointer=AsyncPostgresSaver(connection))
    config: Any = {"configurable": {"thread_id": filing_id}}
    states = [saved async for saved in graph.aget_state_history(config)]  # the latest comes first
    first = next(s for s in states if s.next == ("critic",) and s.values["round"] == 0)
    return cast(State, first.values), cast(State, states[0].values)


async def run(filing_id: str) -> None:
    """Carry the workflow on from where it is, until it needs a person or has ended.

    Safe to call at any time: if there is nothing to do, it does nothing.
    """
    async with await connect() as connection:
        saver = AsyncPostgresSaver(connection)
        graph = GRAPH.compile(checkpointer=saver)
        # One step at a time, because Groq has a limit per minute.
        config: Any = {"configurable": {"thread_id": filing_id}, "max_concurrency": 1}

        status = await filings.status_of(connection, filing_id)
        saved = await graph.aget_state(config)
        if status == "FAILED" or (saved.interrupts and status == "IN_REVIEW"):
            return  # a person has to act first

        begin: Any = None  # carry on
        if saved.created_at is None:
            begin = State(filing_id=filing_id, claims={}, judged={}, round=0, orders={})
        elif saved.interrupts:
            begin = Command(resume=status)
        await graph.ainvoke(begin, config, durability="sync")

        if not (await graph.aget_state(config)).next:
            await saver.adelete_thread(filing_id)  # ended, so nobody needs its progress
