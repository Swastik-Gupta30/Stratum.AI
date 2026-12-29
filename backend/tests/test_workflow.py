"""The LangGraph workflow: pausing for the review, carrying on, and what happens in between."""

import asyncio

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from caace import extract, filings
from tests import fake_groq
from tests.test_filings import AI_DOWN, details, good_answer, upload, work
from tests.test_review import approve, correct, filing, ready, terms_of  # noqa: F401  # a fixture


def progress(db) -> int:
    """How many saved steps there are, of all filings."""
    return db.execute("SELECT count(*) FROM checkpoints").fetchone()[0]


async def paused_at(connection, filing_id: str) -> tuple[str, ...]:
    """Where LangGraph itself says this filing waits for a person."""
    from caace.workflow import GRAPH

    graph = GRAPH.compile(checkpointer=AsyncPostgresSaver(connection))
    saved = await graph.aget_state({"configurable": {"thread_id": filing_id}})
    return saved.next if saved.interrupts else ()


async def reject(client, filing):  # noqa: F811
    return await client.post(
        f"/api/filings/{filing['id']}/reject",
        json={"version": filing["version"], "reason": "Not a buyback"},
    )


async def test_it_pauses_for_the_review_and_goes_on_after_it(
    api,
    db,
    connection,
    filing,  # noqa: F811
    groq_replies,
):
    assert await paused_at(connection, filing["id"]) == ("review",)
    filing = await ready(api, filing)  # corrections don't wake it
    assert await paused_at(connection, filing["id"]) == ("review",)

    assert (await approve(api, filing)).json()["status"] == "FINALISING"
    groq_replies += [good_answer]  # only the summary: nothing is read again
    await work()
    done = await details(api, filing["id"])
    assert (done["status"], done["report"]["summary"]) == ("COMPLETED", fake_groq.SUMMARY)
    assert progress(db) == 0


async def test_a_rejection_ends_it(api, db, filing):  # noqa: F811
    await reject(api, filing)
    await work()  # an AI call would fail
    assert (await details(api, filing["id"]))["status"] == "REJECTED"
    assert progress(db) == 0


@pytest.mark.parametrize("decide", [approve, reject])
async def test_a_filing_read_before_the_workflow_existed(
    api,
    db,
    filing,  # noqa: F811
    groq_replies,
    decide,
):
    filing = await ready(api, filing)
    db.execute("TRUNCATE checkpoints, checkpoint_blobs, checkpoint_writes")
    db.execute("DELETE FROM ai_replies")  # so reading it again would be noticed
    assert (await decide(api, filing)).status_code == 200
    groq_replies += [good_answer] if decide is approve else []
    await work()
    expected = "COMPLETED" if decide is approve else "REJECTED"
    assert (await details(api, filing["id"]))["status"] == expected
    assert groq_replies == [] and progress(db) == 0


async def test_a_late_job_changes_nothing(api, db, connection, filing, groq_replies):  # noqa: F811
    from caace import jobs

    filing = await ready(api, filing)
    for _ in range(2):
        await jobs.run_workflow.func(filing["id"])
        assert await details(api, filing["id"]) == filing
        assert await paused_at(connection, filing["id"]) == ("review",)

    await approve(api, filing)
    groq_replies += [good_answer]
    await work()
    done = await details(api, filing["id"])
    await jobs.run_workflow.func(filing["id"])
    assert await details(api, filing["id"]) == done
    assert progress(db) == 0


async def test_a_late_job_leaves_a_failed_filing_alone(api, db, groq_replies):
    from caace import jobs

    filing_id = (await upload(api)).json()["id"]
    groq_replies += [AI_DOWN]
    await work()
    failed = await details(api, filing_id)
    assert failed["status"] == "FAILED"
    groq_replies += [good_answer] * 3
    await jobs.run_workflow.func(filing_id)  # nobody pressed "Try again"
    assert await details(api, filing_id) == failed
    assert len(groq_replies) == 3


async def test_a_crash_right_after_the_terms_were_saved(
    api, db, connection, groq_replies, monkeypatch
):
    """People can already work on the filing, but LangGraph didn't save that the step was done."""
    check = filings.check

    async def crash_after(*given):
        await check(*given)
        raise SystemError

    filing_id = (await upload(api)).json()["id"]
    groq_replies += [good_answer] * 3
    with monkeypatch.context() as patch:
        patch.setattr(filings, "check", crash_after)
        await work()
    assert await paused_at(connection, filing_id) == ()
    found = await ready(api, await details(api, filing_id))
    found = (await correct(api, found, "offer_price", "700")).json()
    await approve(api, found)

    groq_replies += [good_answer]
    await work()
    done = await details(api, filing_id)
    assert done["status"] == "COMPLETED"
    assert terms_of(done)["offer_price"]["value"] == "700"
    assert [event["action"] for event in done["history"]].count("READ") == 1


async def test_a_crash_before_the_progress_of_an_ended_workflow_is_removed(
    api,
    db,
    filing,  # noqa: F811
    monkeypatch,
):
    async def crash(*_):
        raise SystemError

    await reject(api, filing)
    with monkeypatch.context() as patch:
        patch.setattr(AsyncPostgresSaver, "adelete_thread", crash)
        await work()
    assert progress(db) > 0

    from caace import jobs

    await jobs.run_workflow.func(filing["id"])
    assert (await details(api, filing["id"]))["status"] == "REJECTED"
    assert progress(db) == 0


async def test_the_three_groups_take_turns(api, db, monkeypatch):
    """They share Groq's limit per minute."""
    running, most = 0, 0

    async def slow(_connection, group, _passages):
        nonlocal running, most
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.05)
        running -= 1
        return {field.name: extract.Claim(quote=None, value=None) for field in group.fields}

    monkeypatch.setattr(extract, "ask_for_terms", slow)
    filing_id = (await upload(api)).json()["id"]
    await work()
    assert (await details(api, filing_id))["status"] == "IN_REVIEW"
    assert most == 1


async def test_the_workflow_tables_are_the_ones_langgraph_expects(connection, db):
    count = "SELECT count(*) FROM checkpoint_migrations"
    before = db.execute(count).fetchone()
    assert before == (len(AsyncPostgresSaver.MIGRATIONS),)
    await AsyncPostgresSaver(connection).setup()  # does nothing if all is there
    assert db.execute(count).fetchone() == before
