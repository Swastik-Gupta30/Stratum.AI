"""The workflow of a filing, as a LangGraph graph.

    parse ─┬─ extract_price ───────┬─ check ── review ─┬─ write_report
           ├─ extract_dates ───────┤          (pauses) └─ end, if rejected
           └─ extract_entitlement ─┘

LangGraph saves its progress after every step, under the id of the filing. So a workflow that was
stopped carries on where it was: after a crash, after a failure, or weeks later when a person has
decided. The saved progress only says which step comes next. What the filing says, what people
changed and what they decided is in CAACE's own tables, and every step looks there.

A paused filing waits at the step named "review". Never rename that one.
"""

import operator
from typing import Annotated, Any, Literal, TypedDict

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from caace import extract, filings, report, search
from caace.db import connect
from caace.fields import BUYBACK, Group


class State(TypedDict):
    filing_id: str
    # What the AI said, by term. Nothing here is trusted: `check` decides what goes into `terms`.
    claims: Annotated[dict[str, dict[str, str | None]], operator.or_]


# Every step opens its own connection. When a step fails, LangGraph stops the ones beside it, and
# stopping one in the middle of a query closes its connection.


async def _start_at(state: State) -> Literal["parse", "review"]:
    """Filings that were read before this workflow existed go straight to their review."""
    async with await connect() as connection:
        status = await filings.status_of(connection, state["filing_id"])
    return "parse" if status in filings.READING else "review"


async def _parse(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        await filings.parse(connection, state["filing_id"])
    return {}


def _extract(group: Group) -> Any:  # a step, like the others
    async def step(state: State) -> dict[str, Any]:
        async with await connect() as connection:
            await filings.show_step(connection, state["filing_id"], "EXTRACTING")
            passages = await search.find_passages(
                connection, state["filing_id"], group, extract.PASSAGE_CHARACTERS
            )
            claims = await extract.ask_for_terms(connection, group, passages)
        return {"claims": {name: claim.model_dump() for name, claim in claims.items()}}

    return step


async def _check(state: State) -> dict[str, Any]:
    claims = {name: extract.Claim(**claim) for name, claim in state["claims"].items()}
    async with await connect() as connection:
        await filings.check(connection, state["filing_id"], claims)
    return {}


async def _review(state: State) -> Command[Literal["write_report", "__end__"]]:
    """Wait for a person. This step starts over when the workflow goes on, so it only reads."""
    async with await connect() as connection:
        status = await filings.status_of(connection, state["filing_id"])
    if status == "IN_REVIEW":
        interrupt("Waiting for a person to approve or reject this filing")
    if status == "FINALISING":
        return Command(goto="write_report")
    return Command(goto="__end__")


async def _write_report(state: State) -> dict[str, Any]:
    async with await connect() as connection:
        await report.finish(connection, state["filing_id"])
    return {}


def _build() -> StateGraph[State, None, State, State]:
    graph = StateGraph(State)
    graph.add_node("parse", _parse)
    graph.add_node("check", _check)
    graph.add_node("review", _review)
    graph.add_node("write_report", _write_report)
    graph.add_conditional_edges(START, _start_at)
    extracting = []
    for group in BUYBACK:
        name = f"extract_{group.title.split()[0].lower()}"
        graph.add_node(name, _extract(group))
        graph.add_edge("parse", name)
        extracting.append(name)
    graph.add_edge(extracting, "check")
    graph.add_edge("check", "review")
    graph.add_edge("write_report", END)
    return graph


GRAPH = _build()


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
            begin = State(filing_id=filing_id, claims={})
        elif saved.interrupts:
            begin = Command(resume=status)
        await graph.ainvoke(begin, config, durability="sync")

        if not (await graph.aget_state(config)).next:
            await saver.adelete_thread(filing_id)  # ended, so nobody needs its progress
