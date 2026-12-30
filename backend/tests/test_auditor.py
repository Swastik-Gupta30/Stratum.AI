"""The auditor: when it runs, what it may show, and that it never decides anything."""

import asyncio
import json
from dataclasses import replace

import pytest

from caace import auditor, rules
from tests import fake_groq
from tests.test_ask import Brain
from tests.test_events import read
from tests.test_filings import AI_DOWN, details, good_answer, upload, work
from tests.test_review import (
    ANSWERED,
    correct,
    filing,
    kill_worker_during_ai_call,
    outcome,
    recover,
    slow_groq,
)

WINDOW = "BUYBACK-WINDOW"
OFFICIAL = fake_groq.LONGER[1]
IN_LETTER = {
    "quote": "Buyback Window Closing Date | March 19, 2027",
    "text": "The window closes on March 19, 2027.",
}


def failing(monkeypatch, *ids: str) -> None:
    """These rules fail, whatever the filing says."""
    changed = [
        replace(rule, test=lambda _: (False, "Too long.")) if rule.id in ids else rule
        for rule in rules.RULES["BUYBACK"]
    ]
    monkeypatch.setitem(rules.RULES, "BUYBACK", changed)


async def read_with(api, groq_replies, *replies) -> dict:
    """The made-up letter. The first five AI calls are those before the auditor."""
    filing_id = (await upload(api)).json()["id"]
    groq_replies[:] = [*ANSWERED, *replies]
    await work()
    return await details(api, filing_id)


async def send(client, filing, rule=WINDOW):
    return await client.post(f"/api/filings/{filing['id']}/checks/{rule}/audit")


def said(filing: dict) -> list[str]:
    return [step["text"] for step in filing["agent_steps"] if step["agent"] == "auditor"]


async def longer(api, filing: dict, day="March 24, 2027") -> dict:
    """The closing date is corrected, so the window fails now."""
    now = await details(api, filing["id"])
    return (await correct(api, now, "close_date", day)).json()


# ---- While a filing is read ----


async def test_without_a_problem_it_asks_no_ai(filing, groq_replies):
    assert filing["audits"] == [] and groq_replies == []
    # The size needs a check first. That is for a person, not for the auditor.
    assert said(filing) == [
        "3 of 4 SEBI checks pass. Buyback no larger than 25% of capital and free reserves: "
        "The size of the buyback is missing."
    ]


async def test_a_merger_has_no_checks(api, groq_replies):
    found = await read(api, groq_replies, "MERGER")
    assert said(found) == ["CAACE has no SEBI checks for this type of filing."]


async def test_a_failed_check_is_explained_from_both_texts(api, db, groq_replies, monkeypatch):
    failing(monkeypatch, WINDOW)
    brain = Brain({"tool": "search", "words": "closing date"}, [IN_LETTER, OFFICIAL])
    found = await read_with(api, groq_replies, *[brain] * 5)
    assert found["status"] == "IN_REVIEW"
    [shown] = found["audits"]
    assert (shown["rule"], shown["left_out"], shown["error"]) == (WINDOW, 0, None)
    letter, rule = shown["points"]
    assert (letter["page"], letter["reference"], letter["url"]) == (2, None, None)
    assert letter["quote_boxes"]
    assert (rule["page"], rule["reference"], rule["quote_boxes"]) == (None, "9(vi)", [])
    assert rule["url"] == f"{rules.REGULATIONS}#page=16"
    assert said(found)[1:] == [
        "Offer open for 5 working days: found 1 statement in the filing about this."
    ]
    assert shown["steps"][0] == "Asked the filing: “How long is the buyback open, and why?”"
    # It gets the result, the facts with their pages, and SEBI's text.
    asked = brain.asked[0][1]
    assert "Result: Not met. Too long." in asked
    assert "Offer closes: 2027-03-19 (page 2)" in asked
    assert "The offer for buy-back shall remain open" in asked
    # Whatever it says, code decided.
    checks = {check["id"]: check["result"] for check in (await outcome(api, found))["checks"]}
    assert checks[WINDOW] == "fail"


async def test_it_audits_only_a_few_failures_first(api, groq_replies, monkeypatch):
    failing(monkeypatch, "BUYBACK-OPENING", WINDOW)
    monkeypatch.setattr(auditor, "MAX_AUDITS", 1)
    found = await read_with(api, groq_replies, *[Brain([OFFICIAL], [], [], [])] * 7)
    assert [one["rule"] for one in found["audits"]] == ["BUYBACK-OPENING"]
    assert "Offer open for 5 working days: Too long." in said(found)[0]  # not kept quiet


async def test_a_failure_of_the_ai_keeps_the_reading(api, groq_replies, monkeypatch):
    failing(monkeypatch, WINDOW)
    found = await read_with(api, groq_replies, AI_DOWN, AI_DOWN)
    assert found["status"] == "IN_REVIEW"
    [shown] = found["audits"]
    assert shown["points"] is None and "Groq" in shown["error"]
    assert "couldn't be explained" in said(found)[1]

    assert (await send(api, found)).status_code == 200  # a person tries again
    groq_replies[:] = [Brain([IN_LETTER])] * 5
    await work()
    [shown] = (await details(api, found["id"]))["audits"]
    assert shown["error"] is None and len(shown["points"]) == 1


# ---- When a person asks ----


async def test_a_person_sends_it_after_a_correction(api, filing, groq_replies):
    changed = await longer(api, filing)
    assert changed["audits"] == []
    [waiting] = (await send(api, changed)).json()["audits"]
    assert (waiting["points"], waiting["error"], waiting["steps"]) == (None, None, [])
    again = await send(api, changed)
    assert (again.status_code, "Wait until" in again.json()["detail"]) == (409, True)

    brain = Brain([OFFICIAL])
    groq_replies[:] = [brain] * 5
    await work()
    after = await details(api, filing["id"])
    [shown] = after["audits"]
    assert [point["reference"] for point in shown["points"]] == ["9(vi)"]
    assert "Offer closes: 2027-03-24\n" in brain.asked[0][1]  # no page: a person set it
    same = ("status", "version", "groups", "history", "agent_steps", "working")
    assert {key: after[key] for key in same} == {key: changed[key] for key in same}

    # What it found is about these dates only.
    assert (await longer(api, filing, "March 25, 2027"))["audits"] == []
    assert (await longer(api, filing))["audits"] == [shown]


async def test_what_is_not_proven_is_never_shown(api, filing, groq_replies):
    await send(api, await longer(api, filing))
    invented = OFFICIAL | {"text": "SEBI allowed 9 working days here."}
    groq_replies[:] = [Brain([invented], [invented], [invented], [invented])] * 6
    await work()
    [shown] = (await details(api, filing["id"]))["audits"]
    assert (shown["points"], shown["left_out"]) == ([], 1)
    assert "allowed" not in json.dumps(shown)


async def test_a_doubt_of_the_critic_is_shown(api, filing, groq_replies):
    await send(api, await longer(api, filing))
    groq_replies[:] = [Brain([OFFICIAL], doubts={"statement_1": "It says less."})] * 5
    await work()
    [shown] = (await details(api, filing["id"]))["audits"]
    assert shown["points"][0]["doubt"] == "It says less."


async def test_a_correction_before_it_starts(api, filing, groq_replies):
    await send(api, await longer(api, filing))
    await longer(api, filing, "March 19, 2027")  # it passes again
    groq_replies[:] = []  # an AI call would fail
    await work()
    assert (await details(api, filing["id"]))["audits"] == []


async def test_when_it_is_refused(api, as_role, filing):
    async def refusal(found, rule) -> tuple[int, str]:
        reply = await send(api, found, rule)
        return reply.status_code, reply.json()["detail"]

    status, why = await refusal(filing, WINDOW)
    assert status == 409 and why.startswith(
        "There is nothing for the auditor to explain. Open for 5"
    )
    status, why = await refusal(filing, "BUYBACK-SIZE")
    assert status == 409 and "missing" in why
    assert (await refusal(filing, "OPEN-OFFER-SIZE"))[0] == 404
    assert (await send(await as_role("VIEWER"), filing)).status_code == 403


async def test_an_open_term_comes_first(api, groq_replies, db):
    """Without the two prices the rule isn't settled. But one of them only needs a person."""
    found = await read(api, groq_replies, "OPEN_OFFER")
    price = "OPEN-OFFER-PRICE"
    db.execute("UPDATE terms SET status = 'NOT_FOUND' WHERE name = 'negotiated_price'")
    db.execute(
        "UPDATE terms SET status = 'NEEDS_CHECK', note = 'Unclear.' WHERE name = 'average_price'"
    )
    reply = await send(api, found, price)
    assert reply.status_code == 409
    assert reply.json()["detail"].startswith("Settle these terms first: ")
    db.execute("UPDATE terms SET status = 'NOT_FOUND', note = NULL WHERE name = 'average_price'")
    assert (await send(api, found, price)).status_code == 200


async def test_a_killed_worker_loses_nothing(api, db, filing, slow_groq, groq_replies):
    await send(api, await longer(api, filing))
    await asyncio.to_thread(kill_worker_during_ai_call, *slow_groq)
    await recover(db)
    groq_replies[:] = [good_answer] * 8
    await work()
    [shown] = (await details(api, filing["id"]))["audits"]
    # The fake AI's other quote isn't in this letter.
    assert ([point["page"] for point in shown["points"]], shown["left_out"]) == ([None], 1)


@pytest.mark.parametrize("rule", [rule for rules_ in rules.RULES.values() for rule in rules_])
def test_every_rule_names_terms_that_exist(rule):
    from caace.fields import EVENTS

    event = next(event for event, rules_ in rules.RULES.items() if rule in rules_)
    assert set(rule.facts) <= set(EVENTS[event].fields) and rule.question.endswith("?")
