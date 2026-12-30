"""Questions about a filing and explanations of SEBI's rules: what is shown is always proven."""

import asyncio
import json

import httpx
import pytest

from caace import search
from caace.agents import Doubt, doubt_in
from caace.regulations import PROVISIONS
from caace.rules import RULES
from caace.verify import Proof, prove
from tests import fake_groq
from tests.test_filings import AI_DOWN, details, good_answer, upload, work
from tests.test_review import filing, kill_worker_during_ai_call, recover, slow_groq
from tests.test_verify import page

QUESTION = "Will the promoters take part?"
NOT_THERE = fake_groq.PROMOTERS | {"quote": "the Promoters hold most of the shares"}


class Brain:
    """Gives these moves in order: a tool with its input, or a list of points as the answer."""

    def __init__(self, *moves, doubts: dict[str, str] | None = None) -> None:
        self.moves, self.doubts, self.asked = list(moves), doubts or {}, []
        self.wordings: list[str] = ["Intention to participate"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        question = json.loads(request.content)
        asked = question["response_format"]["json_schema"]
        if asked["name"] == "Searches":
            found = {"searches": self.wordings}
            return httpx.Response(200, json=fake_groq.completion(json.dumps(found)))
        self.asked.append((asked["name"], question["messages"][1]["content"]))
        if asked["name"] == "Doubts":
            found = {
                name: fake_groq.doubt(self.doubts[name]) if name in self.doubts else None
                for name in asked["schema"]["properties"]
            }
        else:
            move = self.moves.pop(0)
            found = {"points": move} if isinstance(move, list) else move
            if asked["name"] == "NextMove":
                empty = {"tool": "answer", "words": None, "page": None, "points": None}
                found = empty | found
        return httpx.Response(200, json=fake_groq.completion(json.dumps(found)))


async def put(client, filing, question=QUESTION) -> httpx.Response:
    return await client.post(f"/api/filings/{filing['id']}/questions", json={"question": question})


async def answered(api, filing, groq_replies, brain, question=QUESTION) -> dict:
    reply = await put(api, filing, question)
    assert reply.status_code == 200, reply.text
    groq_replies[:] = [brain] * 20
    await work()
    return (await details(api, filing["id"]))["questions"][0]


async def test_an_answer_with_its_source(api, filing, groq_replies):
    waiting = (await put(api, filing, f"  {QUESTION} ")).json()["questions"][0]
    assert (waiting["question"], waiting["by"]) == (QUESTION, "Asha Approver")
    assert (waiting["points"], waiting["error"], waiting["steps"]) == (None, None, [])

    brain = Brain({"tool": "search", "words": "intention of promoters"}, [fake_groq.PROMOTERS])
    groq_replies += [brain] * 20
    await work()
    after = await details(api, filing["id"])
    [found] = after["questions"]
    [point] = found["points"]
    assert point["text"] == fake_groq.PROMOTERS["text"]
    assert (point["page"], point["doubt"]) == (3, None)
    assert "intention to not participate" in point["quote"] and point["quote_boxes"]
    assert (found["left_out"], found["error"]) == (0, None)
    assert found["steps"] == [
        "Put the question in the filing's words: “Intention to participate”.",
        "Searched for the question. Best passages, sorted by Cohere: page 1, 2, 3.",
        "Searched for “intention of promoters”. It brought nothing new.",
        "Proven statements: 1 of 1.",
        "The critic agreed with 1 of 1.",
    ]
    assert [kind for kind, _ in brain.asked] == ["NextMove", "NextMove", "Doubts"]
    assert QUESTION in brain.asked[0][1] and "Text around it: " in brain.asked[2][1]
    # A question changes nothing about the filing itself.
    same = ("status", "version", "groups", "history", "agent_steps", "working")
    assert {key: after[key] for key in same} == {key: filing[key] for key in same}


async def test_the_agent_learns_what_was_not_proven(api, filing, groq_replies):
    brain = Brain([NOT_THERE], [fake_groq.PROMOTERS])
    found = await answered(api, filing, groq_replies, brain)
    assert "The quote isn't in the text." in brain.asked[1][1]
    assert (len(found["points"]), found["left_out"]) == (1, 0)


async def test_what_stays_unproven_is_not_shown(api, filing, groq_replies):
    invented = fake_groq.PROMOTERS | {"text": "They hold 61% of the shares."}
    brain = Brain([fake_groq.PROMOTERS, invented], [NOT_THERE], [invented], [invented])
    found = await answered(api, filing, groq_replies, brain)
    # The proven statement of the first try stays, though the later tries were worse.
    assert [point["text"] for point in found["points"]] == [fake_groq.PROMOTERS["text"]]
    assert found["left_out"] == 1
    assert "61%" not in json.dumps(found["points"] + found["steps"])
    assert "This is your last move" in brain.asked[3][1]
    assert [kind for kind, _ in brain.asked] == ["NextMove"] * 3 + ["Explained", "Doubts"]


async def test_a_question_the_filing_does_not_answer(api, filing, groq_replies):
    brain = Brain([], {"tool": "search", "words": "fractions"}, [])
    found = await answered(api, filing, groq_replies, brain, "What about fractions?")
    assert "You gave up at once" in brain.asked[1][1]
    assert (found["points"], found["left_out"], found["error"]) == ([], 0, None)
    assert found["steps"].count("Found no answer.") == 2
    assert len(brain.asked) == 3  # nothing for the critic to judge


NO_FORMAT = httpx.Response(
    400, json={"error": {"code": "json_validate_failed", "failed_generation": ""}}
)


async def test_an_unusable_reply_costs_a_move(api, filing, groq_replies):
    brain = Brain([fake_groq.PROMOTERS])
    await put(api, filing)
    groq_replies += [brain, NO_FORMAT, brain, brain]
    await work()
    [found] = (await details(api, filing["id"]))["questions"]
    assert len(found["points"]) == 1
    assert "It had no usable format" in brain.asked[0][1] and "Moves left: 2" in brain.asked[0][1]

    await put(api, filing, "And only unusable replies?")
    groq_replies[:] = [NO_FORMAT] * 6  # the wordings, four moves, and the last one again
    await work()
    found = (await details(api, filing["id"]))["questions"][0]
    assert not groq_replies and found["error"] == "The AI's answer didn't have the expected format."
    assert found["steps"][0].startswith("Couldn't put the question in the filing's words: The AI's")
    assert found["steps"][1].startswith("Searched for the question. Best passages")


async def test_the_last_move_gets_a_second_try(api, filing, groq_replies):
    brain = Brain([fake_groq.PROMOTERS])
    await put(api, filing)
    groq_replies += [brain, NO_FORMAT, NO_FORMAT, NO_FORMAT, NO_FORMAT, brain, brain]
    await work()
    [found] = (await details(api, filing["id"]))["questions"]
    assert (len(found["points"]), found["error"]) == (1, None)
    kind, asked = brain.asked[0]
    assert kind == "Explained" and 'reply {"points": []}' in asked


async def test_an_unusable_critic_never_costs_the_answer(api, filing, groq_replies):
    other = fake_groq.PROMOTERS | {"text": "They don't intend to take part."}
    brain = Brain([fake_groq.PROMOTERS, other])
    await put(api, filing)
    # Both together, and then one by one: only the first one is judged.
    groq_replies += [brain, brain, NO_FORMAT, brain, NO_FORMAT]
    await work()
    [found] = (await details(api, filing["id"]))["questions"]
    first, second = found["points"]
    assert (first["doubt"], found["error"]) == (None, None)
    assert second["doubt"].startswith("The critic gave no usable answer.")

    await put(api, filing, "And a lone one?")
    brain.moves = [[fake_groq.PROMOTERS]]
    groq_replies[:] = [brain, brain, NO_FORMAT, brain]
    await work()
    assert (await details(api, filing["id"]))["questions"][0]["points"][0]["doubt"] is None


async def test_a_proven_statement_survives_an_unusable_last_reply(api, filing, groq_replies):
    brain = Brain([fake_groq.PROMOTERS, NOT_THERE], [NOT_THERE], [NOT_THERE])
    await put(api, filing)
    groq_replies += [brain, brain, brain, brain, NO_FORMAT, brain]
    await work()
    [found] = (await details(api, filing["id"]))["questions"]
    assert (len(found["points"]), found["left_out"]) == (1, 1)


async def test_a_passage_is_shown_only_once(api, filing, groq_replies):
    brain = Brain({"tool": "search", "words": "promoters"}, [fake_groq.PROMOTERS])
    await answered(api, filing, groq_replies, brain)
    for _, asked in brain.asked[:2]:
        assert " ".join(asked.split()).count("their intention to not participate") == 1


async def test_a_question_is_answered_without_cohere(api, filing, groq_replies, cohere_replies):
    cohere_replies.append(httpx.Response(429))
    found = await answered(api, filing, groq_replies, Brain([fake_groq.PROMOTERS]))
    assert (len(found["points"]), found["error"]) == (1, None)
    assert found["steps"][1] == (
        "Searched for the question. Best passages: page 1, 2, 3. "
        "Cohere didn't sort them: The Cohere usage limit is reached."
    )


async def test_the_other_words_are_searched_for_too(api, filing, groq_replies, monkeypatch):
    searched, find = [], search.find

    async def watched(connection, filing_id, searches, limit):
        searched.append(searches)
        return await find(connection, filing_id, searches, limit)

    monkeypatch.setattr(search, "find", watched)
    brain = Brain({"tool": "search", "words": "promoters"}, [fake_groq.PROMOTERS])
    await answered(api, filing, groq_replies, brain)
    assert searched == [[QUESTION, "Intention to participate"], ["promoters"]]


async def test_other_words_for_the_question_are_tidied(api, filing, groq_replies):
    brain = Brain([fake_groq.PROMOTERS])
    brain.wordings = ["Section 115 tax", "Record  Date", " ", "Record Date", "a" * 400]
    brain.wordings += ["Promoters", "Too many"]
    found = await answered(api, filing, groq_replies, brain)
    long = f"{'a' * 299}…"
    assert found["steps"][0].endswith(f"words: “Record Date”, “{long}”, “Promoters”.")
    brain = Brain([fake_groq.PROMOTERS])
    brain.wordings = ["Limit of 200 shares", "Limit of 300 shares"]
    found = await answered(api, filing, groq_replies, brain, "May I offer 200 shares?")
    assert found["steps"][0].endswith("words: “Limit of 200 shares”.")
    brain = Brain([fake_groq.PROMOTERS])
    brain.wordings = []
    found = await answered(api, filing, groq_replies, brain, "And without any?")
    assert found["steps"][0].startswith("Searched for the question.")


async def test_the_critic_can_only_doubt(api, filing, groq_replies):
    second = fake_groq.PROMOTERS | {"text": "They sent letters."}
    brain = Brain([fake_groq.PROMOTERS, second], doubts={"statement_2": "Who are they?"})
    found = await answered(api, filing, groq_replies, brain)
    assert [point["doubt"] for point in found["points"]] == [None, "Who are they?"]
    assert found["steps"][-1] == "The critic agreed with 1 of 2."


@pytest.mark.parametrize("why", ["null", " Null. ", "none"])
def test_no_doubt_is_no_doubt_however_the_critic_writes_it(why):
    assert doubt_in(None) is None
    assert doubt_in(Doubt(why=why, contradicts=True)) is None
    assert doubt_in(Doubt(why="It says so, i.e. yes.", contradicts=False)) is None
    real = "None of this is in the quote."
    assert doubt_in(Doubt(why=real, contradicts=True)) == real


async def test_who_may_ask_and_what(api, as_role, filing, groq_replies):
    assert (await put(await as_role("VIEWER"), filing)).status_code == 403
    assert (await put(api, filing, "  ")).status_code == 422
    assert (await put(api, filing, "x" * 301)).status_code == 422
    assert (await put(api, {"id": "00000000-0000-0000-0000-000000000000"})).status_code == 404
    assert (await put(api, filing)).status_code == 200
    second = await put(api, filing, "Another one?")
    assert second.status_code == 409 and "Wait until the last question" in second.json()["detail"]
    groq_replies += [Brain([fake_groq.PROMOTERS])] * 20
    await work()
    assert (await put(api, filing, "Another one?")).status_code == 200


async def test_a_filing_that_was_not_read_cannot_be_asked(api):
    refused = await put(api, {"id": (await upload(api)).json()["id"]})
    assert refused.status_code == 409 and "hasn't been read yet" in refused.json()["detail"]


async def test_a_failure_is_shown_and_the_next_question_works(api, filing, groq_replies):
    found = await answered(api, filing, groq_replies, AI_DOWN)
    assert found["points"] is None and found["error"].startswith("Groq")
    assert (await details(api, filing["id"]))["status"] == "IN_REVIEW"
    found = await answered(api, filing, groq_replies, Brain([fake_groq.PROMOTERS]))
    assert len(found["points"]) == 1


async def test_killing_the_worker_during_a_question(api, db, filing, slow_groq, groq_replies):
    await put(api, filing)
    await asyncio.to_thread(kill_worker_during_ai_call, *slow_groq)
    groq_replies += [good_answer] * 5
    await recover(db)
    await work()
    [found] = (await details(api, filing["id"]))["questions"]
    assert len(found["points"]) == 1
    assert len([step for step in found["steps"] if "for the question" in step]) == 1


async def test_a_question_that_keeps_killing_the_worker_is_given_up(api, db, filing):
    await put(api, filing)
    for _ in range(3):
        db.execute("UPDATE procrastinate_jobs SET status = 'doing' WHERE status = 'todo'")
        await recover(db)
    [found] = (await details(api, filing["id"]))["questions"]
    assert found["error"] == "CAACE stopped 3 times while doing this."


# ---- What counts as proven ----

LAW = page("The offer shall remain open for a period of five working days.")
OFFER = page(
    "UP TO 12,50,000 (TWELVE LAKH FIFTY THOUSAND) SHARES AT ₹ 640/- FOR ₹ 80 CRORE\n"
    "Buyback Window Opening Date | March 15, 2027 | Monday\n"
    "one of the promoters owns twenty-five per cent on the tenth working day",
    2,
)


@pytest.mark.parametrize(
    ("statement", "quote"),
    [
        ("It is open for 5 working days.", "open for a period of five working days"),
        ("It is open for five working days.", "open for a period of five working days"),
        ("One of them holds twenty\u2011five per cent.", "owns twenty-five per cent"),
        ("Up to 1,250,000 shares.", "TWELVE LAKH FIFTY THOUSAND) SHARES"),
        ("Up to 12.5 lakh shares.", "UP TO 12,50,000 (TWELVE"),
        ("₹80,00,00,000 in total.", "AT ₹ 640/- FOR ₹ 80 CRORE"),
        ("It opens on 15 March 2027.", "Opening Date | March 15, 2027"),
        ("It opens in March 2027.", "Opening Date | March 15, 2027"),
        ("It is the 10th working day.", "on the tenth working day"),
        ("One of them holds 25%.", "one of the promoters owns twenty-five per cent"),
    ],
)
def test_the_same_number_written_differently_is_proven(statement, quote):
    assert isinstance(prove(statement, quote, [LAW, OFFER]), Proof)


@pytest.mark.parametrize(
    ("statement", "quote", "problem"),
    [
        ("It is open for 6 working days.", "open for a period of five working days", "date: 6."),
        ("It is open for one working day.", "open for a period of five working days", "date: 1."),
        ("It costs ₹80.", "AT ₹ 640/- FOR ₹ 80 CRORE", "date: 80."),
        ("It opens on 16 March 2027.", "Opening Date | March 15, 2027", "date: 2027-03-16."),
        ("It is the 9th working day.", "on the tenth working day", "date: 9."),
        ("It opens in April.", "Opening Date | March 15, 2027", "date: apr."),
        ("That is half of it.", "AT ₹ 640/- FOR ₹ 80 CRORE", "date: half."),
        ("It opens in March 2027.", "Opening Date", "too short"),
        ("It is open.", "The offer shall stay open for a while", "isn't in the text"),
        ("", "open for a period of five working days", "is empty"),
    ],
)
def test_what_proves_nothing(statement, quote, problem):
    found = prove(statement, quote, [LAW, OFFER])
    assert isinstance(found, str) and problem in found


# ---- SEBI's rules ----


async def rule(client, name: str) -> dict:
    reply = await client.get(f"/api/rules/{name}")
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.mark.parametrize("name", [rule.id for rules in RULES.values() for rule in rules])
async def test_every_rule_is_explained_from_its_text(as_role, groq_replies, name):
    viewer = await as_role("VIEWER")
    groq_replies += [good_answer] * 2
    found = await rule(viewer, name)
    [point] = found["points"]
    assert found["problem"] is None and point["doubt"] is None
    source = next(one for one in found["sources"] if one["reference"] == point["reference"])
    assert point["quote"] in source["text"]
    assert source["url"].split("#")[0].startswith("https://www.sebi.gov.in/")
    assert source["url"].endswith(f"#page={PROVISIONS[name][0].page}")
    assert await rule(viewer, name) == found  # without asking the AI again
    assert groq_replies == []


async def test_the_text_of_a_rule_is_shown_even_if_the_ai_fails(api, groq_replies):
    groq_replies += [AI_DOWN]
    found = await rule(api, "BUYBACK-WINDOW")
    assert found["points"] == [] and found["problem"].startswith("Groq")
    assert "five working days" in found["sources"][0]["text"]


async def test_an_unproven_explanation_is_not_shown(api, groq_replies):
    wrong = {"quote": "shall remain open for a period of five working days", "text": "10 days."}
    right = fake_groq.RULE_POINTS["remain open"]
    brain = Brain([wrong], [wrong])
    groq_replies += [brain] * 2
    found = await rule(api, "BUYBACK-WINDOW")
    assert found["points"] == [] and "couldn't be proven" in found["problem"]
    assert "date: 10." in brain.asked[1][1]

    groq_replies[:] = [Brain([right, right], [right, wrong])] * 3
    found = await rule(api, "BUYBACK-OPENING")  # another text, so nothing of it is proven
    assert found["points"] == []


async def test_a_partly_proven_explanation_says_so(api, groq_replies):
    wrong = {"quote": "shall remain open for a period of five working days", "text": "10 days."}
    right = fake_groq.RULE_POINTS["remain open"]
    groq_replies += [Brain([right, wrong], [wrong])] * 3
    found = await rule(api, "BUYBACK-WINDOW")
    assert [point["text"] for point in found["points"]] == [right["text"]]
    assert "was left out" in found["problem"]


async def test_there_is_no_text_for_an_unknown_rule(api):
    assert (await api.get("/api/rules/NONE")).status_code == 404
