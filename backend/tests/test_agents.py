"""The critic, the supervisor, the specialists' second look, and learning from corrections."""

import json
from dataclasses import replace

import httpx
import pytest

from caace import filings, memory, search, workflow
from caace.agents import MAX_MOVES
from caace.db import connect
from caace.fields import BUYBACK, EVENTS
from caace.memory import without_values
from tests import fake_groq
from tests.test_filings import AI_DOWN, details, good_answer, upload, work
from tests.test_review import approve, correct, filing, ready, terms_of

WRONG = {"value": "9.27%", "quote": "represents 9.27% of the capital"}
RIGHT = {
    "value": "9.72%",
    "quote": "represents 9.72% and 8.15% of the aggregate of the total paid-up share capital and free reserves",
}
LEAVE = {"instruction": "A person has to decide.", "look_again": False}
AGAIN = {"instruction": "Look near “represents”.", "look_again": True}


class Groq:
    """Answers like the fake AI, apart from what a test sets. Keeps every question by its kind."""

    def __init__(self) -> None:
        self.asked: dict[str, list[str]] = {}
        self.models: dict[str, set[str]] = {}
        self.terms: dict[str, dict] = {}  # of the first reading
        self.doubts: dict[str, str] = {}
        self.orders: dict[str, dict] = {}
        self.moves: list[dict] = []
        self.last: dict | None = None  # the answer when no moves are left

    def __call__(self, request: httpx.Request) -> httpx.Response:
        question = json.loads(request.content)
        asked = question["response_format"]["json_schema"]
        kind, names = asked["name"], list(asked["schema"]["properties"])
        user = question["messages"][1]["content"]
        if "This is your last move" in user:
            kind = "Last"
        self.asked.setdefault(kind, []).append(user)
        self.models.setdefault(kind, set()).add(question["model"])
        if kind == "Doubts":  # Groq's free plan refuses this model more than 1,000 a minute
            assert question["max_completion_tokens"] < 1000
        reply = fake_groq.answer(question) if kind != "Last" else None
        match kind:
            case "Terms":
                found = json.loads(reply["choices"][0]["message"]["content"])
                found |= {name: term for name, term in self.terms.items() if name in names}
            case "Doubts":
                found = {
                    name: fake_groq.doubt(self.doubts[name]) if name in self.doubts else None
                    for name in names
                }
            case "Orders":
                found = {name: self.orders.get(name, LEAVE) for name in names}
            case "Move":
                found = {"words": None, "page": None, "terms": None} | self.moves.pop(0)
            case "Last":
                found = self.last
            case _:
                return httpx.Response(200, json=reply)
        return httpx.Response(200, json=fake_groq.completion(json.dumps(found)))


@pytest.fixture
def groq(groq_replies) -> Groq:
    brain = Groq()
    groq_replies += [brain] * 40
    return brain


async def read(api) -> dict:
    filing_id = (await upload(api)).json()["id"]
    await work()
    found = await details(api, filing_id)
    assert found["status"] == "IN_REVIEW", found["failure_reason"]
    return found


def steps(filing: dict, agent: str) -> list[str]:
    return [step["text"] for step in filing["agent_steps"] if step["agent"] == agent]


# ---- Critic ----


async def test_a_doubt_of_the_critic_needs_a_person(api, db, groq):
    groq.doubts = {"record_date": "This is the date of the board meeting."}
    found = await read(api)
    term = terms_of(found)["record_date"]
    assert (term["status"], term["value"]) == ("NEEDS_CHECK", "2027-03-09")
    assert term["note"] == "The critic doubts this: This is the date of the board meeting."
    assert groq.models["Doubts"] == {"test/critic"}  # a second opinion, not the same one
    assert groq.models["Terms"] == groq.models["Orders"] == {"test/model"}
    # It is only asked about proven terms, and sees the text around them.
    [question] = groq.asked["Doubts"]
    assert "name=record_date" in question and "Last date for dispatch" in question
    assert "size_percent" not in question and "record_price" not in question
    # A person can agree with the AI after all.
    assert (await correct(api, found, "record_date", "2027-03-09")).status_code == 200


async def test_without_the_critic_a_filing_is_not_ready(api, db, groq_replies):
    filing_id = (await upload(api)).json()["id"]
    groq_replies += [*[good_answer] * 3, AI_DOWN]
    await work()
    assert (await details(api, filing_id))["status"] == "FAILED"
    assert (await api.post(f"/api/filings/{filing_id}/retry")).status_code == 202
    groq_replies += [good_answer] * 2  # the critic and the supervisor: nothing is read again
    await work()
    assert (await details(api, filing_id))["status"] == "IN_REVIEW"
    assert groq_replies == []


async def test_too_many_doubts_for_one_answer_are_asked_for_in_halves(api, db, groq, groq_replies):
    """Groq answers like this when the critic runs out of room."""
    groq.doubts = {"offer_price": "The face value.", "close_date": "The opening date."}
    body = {"error": {"message": "Failed to generate JSON.", "code": "json_validate_failed"}}
    groq_replies[3:3] = [httpx.Response(400, json=body)]  # after the three specialists
    found = await read(api)
    assert len(groq.asked["Doubts"]) == 2
    doubted = [n for n, t in terms_of(found).items() if (t["note"] or "").startswith("The critic")]
    assert sorted(doubted) == ["close_date", "offer_price"]


async def test_a_reason_that_agrees_is_no_doubt(api, db, groq, groq_replies):
    def agree(request: httpx.Request) -> httpx.Response:
        names = json.loads(request.content)["response_format"]["json_schema"]["schema"][
            "properties"
        ]
        agrees = fake_groq.doubt("The text gives this date, i.e. it is right.", contradicts=False)
        reply = dict.fromkeys(names) | {"record_date": agrees}
        return httpx.Response(200, json=fake_groq.completion(json.dumps(reply)))

    groq_replies[3:3] = [agree]  # after the three specialists
    found = await read(api)
    assert terms_of(found)["record_date"]["status"] == "VERIFIED"
    assert steps(found, "critic") == ["Agreed with 12 of 12 quotes."]


# ---- Supervisor and second look ----


NO_FORMAT = httpx.Response(400, json={"error": {"code": "json_validate_failed"}})


async def test_an_unusable_reply_costs_the_specialist_a_move(api, db, groq, groq_replies):
    groq.orders = {"size_percent": AGAIN}
    groq.moves = [{"tool": "answer", "terms": {"size_percent": RIGHT}}]
    groq_replies[5:5] = [NO_FORMAT]  # after the reading, the critic and the supervisor
    found = await read(api)
    assert terms_of(found)["size_percent"]["status"] == "VERIFIED"
    assert "Gave a reply that couldn't be used." in steps(found, "price")
    [move] = groq.asked["Move"]
    assert "It had no usable format." in move and "Moves left: 2" in move


async def test_the_first_reading_can_be_told_from_the_latest(api, db, groq):
    """accuracy/measure.py compares the two, to show what the agents are worth."""
    groq.terms = {"size_percent": WRONG}
    groq.orders = {"size_percent": AGAIN}
    groq.moves = [{"tool": "answer", "terms": {"size_percent": RIGHT}}]
    found = await read(api)
    async with await connect() as connection:
        first, latest = await workflow.first_and_latest(connection, found["id"])
    assert (first["claims"]["size_percent"], first["judged"]) == (WRONG, {})
    assert latest["claims"] == first["claims"] | {"size_percent": RIGHT}
    assert set(latest["judged"]) == {
        name for name, term in terms_of(found).items() if term["value"]
    }


async def test_only_unusable_replies_leave_the_first_reading(api, db, groq, groq_replies):
    groq.orders = {"size_percent": AGAIN}
    groq_replies[5:5] = [NO_FORMAT] * 4
    found = await read(api)
    assert found["status"] == "IN_REVIEW"
    assert terms_of(found)["size_percent"]["status"] == "NEEDS_CHECK"
    assert steps(found, "price")[-1].startswith("Couldn't finish the second look.")


async def test_no_supervisor_when_nothing_is_wrong(api, db, groq):
    groq.terms = {
        "size_percent": RIGHT,
        "record_price": {
            "value": "₹ 512.35",
            "quote": "closing price on NSE, the stock exchange having the highest trading volume, was ₹ 512.35",
        },
    }
    found = await read(api)
    assert {term["status"] for term in terms_of(found).values()} == {"VERIFIED"}
    assert "Orders" not in groq.asked and "Move" not in groq.asked


async def test_only_a_person_can_settle_a_contradiction(api, db, groq, monkeypatch):
    """No agent looks again, because both values are in the filing."""
    load_pages = filings.load_pages

    async def contradicting(*asked):
        row = "settlement of bids on the Stock Exchange | March "
        pages = await load_pages(*asked)
        return [replace(page, text=page.text.replace(f"{row}30", f"{row}26")) for page in pages]

    monkeypatch.setattr(filings, "load_pages", contradicting)
    groq.orders = {"payment_date": AGAIN}
    found = await read(api)
    term = terms_of(found)["payment_date"]
    assert (term["status"], term["value"]) == ("NEEDS_CHECK", "2027-03-30")
    assert "gives another value on page" in term["note"]
    assert "March 26, 2027" in term["conflict"]["quote"] and term["conflict"]["quote_boxes"]
    assert "The filing gives more than one value: Payment date." in steps(found, "check")[0]
    assert "name=payment_date" not in groq.asked["Orders"][0] and "Move" not in groq.asked

    changed = (await correct(api, found, "payment_date", "March 26, 2027")).json()
    term = terms_of(changed)["payment_date"]
    assert (term["status"], term["note"], term["conflict"]) == ("CORRECTED", None, None)


async def test_the_supervisor_sends_only_the_right_specialist(api, db, groq):
    groq.orders = {"size_percent": AGAIN}
    groq.moves = [
        {"tool": "search", "words": "free reserves (standalone) & 'x'"},
        {"tool": "open_page", "page": 1},
        {"tool": "answer", "terms": {"size_percent": RIGHT}},
    ]
    found = await read(api)
    term = terms_of(found)["size_percent"]
    assert (term["status"], term["value"], term["page"]) == ("VERIFIED", "9.72", 1)
    # The supervisor was told what is wrong, and its instruction reached the specialist.
    [orders] = groq.asked["Orders"]
    assert "isn't in the filing" in orders and "The reader found nothing." in orders
    assert "Look near “represents”." in groq.asked["Move"][0]
    assert "name=record_price" not in groq.asked["Move"][0]
    # What a move brought up is there for the next one.
    assert "SCHEDULE OF ACTIVITIES" not in groq.asked["Move"][0].split("<seen")[0]
    assert "LETTER OF OFFER" in groq.asked["Move"][2]
    # The new answer went through the critic too, and only that one.
    assert len(groq.asked["Doubts"]) == 2
    assert groq.asked["Doubts"][1].count("<term name=") == 1

    assert steps(found, "supervisor") == [
        "Share of capital and reserves. Look again: Look near “represents”.",
        "Price on the record date. Left to a person: A person has to decide.",
    ]
    looked = steps(found, "price")
    assert looked[0].startswith("Read ") and looked[1].startswith("Searched for “free reserves")
    assert looked[2:] == ["Opened page 1.", "Share of capital and reserves: proven on page 1."]
    assert len(steps(found, "dates")) == len(steps(found, "entitlement")) == 1
    assert steps(found, "check") == [
        "12 of 14 terms are proven by their quotes. Not proven: Share of capital and reserves. "
        "Not found: Price on the record date.",
        "13 of 14 terms are proven by their quotes. Not found: Price on the record date.",
    ]


async def test_a_specialist_hears_that_its_quote_is_wrong(api, db, groq):
    groq.orders = {"size_percent": AGAIN}
    groq.moves = [
        {"tool": "answer", "terms": {"size_percent": WRONG}},
        {"tool": "answer", "terms": {"size_percent": RIGHT}},
    ]
    found = await read(api)
    assert terms_of(found)["size_percent"]["value"] == "9.72"
    assert "not proven. The AI's quote isn't in the filing." in groq.asked["Move"][1]


async def test_the_second_look_ends_by_itself(api, db, groq):
    """Bad moves are explained, the last move has to be the answer, and there is one round."""
    groq.orders = {"size_percent": AGAIN}
    groq.moves = [
        {"tool": "open_page", "page": 99},
        {"tool": "search", "words": " "},
        {"tool": "answer"},
    ]
    groq.last = {"size_percent": WRONG}
    found = await read(api)
    assert terms_of(found)["size_percent"]["status"] == "NEEDS_CHECK"
    assert "There is no such page." in groq.asked["Move"][1]
    assert len(groq.asked["Move"]) == MAX_MOVES - 1
    assert len(groq.asked["Last"]) == len(groq.asked["Orders"]) == 1


async def test_a_worse_answer_never_replaces_a_better_one(api, db, groq):
    groq.doubts = {"record_date": "This is another date."}
    groq.orders = {"record_date": AGAIN}
    groq.moves = [{"tool": "answer", "terms": {"record_date": {"value": None, "quote": None}}}]
    found = await read(api)
    term = terms_of(found)["record_date"]
    assert (term["status"], term["value"]) == ("NEEDS_CHECK", "2027-03-09")
    assert len(groq.asked["Doubts"]) == 1  # the same answer isn't judged twice


async def test_values_that_do_not_fit_together_are_looked_at_again(api, db, groq):
    groq.terms = {
        "offer_price": {
            "value": "₹ 10/-",
            "quote": "EQUITY SHARES OF FACE VALUE OF ₹ 10/- EACH, REPRESENTING 3.10% OF THE TOTAL NUMBER OF EQUITY SHARES, THROUGH THE “TENDER OFFER” ROUTE AT A PRICE",
        }
    }
    groq.orders = {"offer_price": AGAIN}
    groq.moves = [
        {
            "tool": "answer",
            "terms": {"offer_price": {"value": "₹ 640/-", "quote": "AT A PRICE OF ₹ 640/-"}},
        }
    ]
    found = await read(api)
    assert "Price times shares isn't the total amount" in groq.asked["Orders"][0]
    terms = terms_of(found)
    assert [terms[n]["status"] for n in ("offer_price", "max_shares", "offer_size")] == [
        "VERIFIED"
    ] * 3
    assert terms["offer_price"]["value"] == "640"


@pytest.mark.parametrize("answers", [4, 5])  # the supervisor fails, or the specialist
async def test_a_failed_second_look_keeps_the_first_reading(api, db, groq_replies, answers):
    brain = Groq()
    brain.orders = {"size_percent": AGAIN}
    filing_id = (await upload(api)).json()["id"]
    groq_replies += [*[brain] * answers, httpx.Response(429)]
    await work()
    found = await details(api, filing_id)
    assert found["status"] == "IN_REVIEW"
    assert terms_of(found)["size_percent"]["status"] == "NEEDS_CHECK"
    assert "usage limit" in steps(found, "supervisor" if answers == 4 else "price")[-1]


# ---- Report writer ----


async def test_the_writer_gets_one_more_try(api, filing, groq_replies):
    await approve(api, await ready(api, filing))
    asked = []

    def bad_first(request):
        asked.append(json.loads(request.content)["messages"][1]["content"])
        text = "It pays 641." if len(asked) == 1 else fake_groq.SUMMARY
        return httpx.Response(200, json=fake_groq.completion(json.dumps({"text": text})))

    groq_replies += [bad_first] * 3
    await work()
    report = (await details(api, filing["id"]))["report"]
    assert (report["summary"], report["summary_note"]) == (fake_groq.SUMMARY, None)
    assert len(asked) == 2
    assert "“It pays 641.”" in asked[1] and "a number that isn't an approved value" in asked[1]


# ---- Correction memory ----


@pytest.mark.parametrize(
    ("text", "names", "expected"),
    [
        ("Page 4 says ₹ 1,800.50, not 640/-", (), "Page # says ₹ #, not #/-"),
        ("Record Date | March 9, 2027", (), "Record Date | # #, #"),
        ("09-Sep-2027 or 9th Sept. 2027", (), "#-#-# or #th #. #"),
        ("You may see the wrong one there", (), "You may see the wrong one there"),
        ("₹ 640/- (RUPEES SIX HUNDRED AND FORTY ONLY)", (), "₹ #/- (RUPEES # ONLY)"),
        ("twelve lakh fifty thousand, twenty-one or one crore", (), "#, # or #"),
        ("4 (four) for every thirty three, not often", (), "# (#) for every #, not often"),
        (
            "It is Banyan Mills, not BANYAN LOOMS",
            ("Banyan Mills", "Banyan Looms"),
            "It is …, not …",
        ),
    ],
)
def test_lessons_hold_no_values(text, names, expected):
    assert without_values(text, *names) == expected


async def approved(api, filing, groq_replies):
    """Three corrections: a value not found, one that wasn't proven, one that looked right."""
    now = (
        await correct(api, filing, "record_price", "512.35", "Closing price of 512.35 on page 3")
    ).json()
    now = (
        await correct(api, now, "size_percent", "9.72", "The standalone figure comes first")
    ).json()
    now = (await correct(api, now, "letter_date", None, "It was postponed")).json()
    assert (await approve(api, now)).status_code == 200
    groq_replies += [good_answer]
    await work()
    done = await details(api, filing["id"])
    assert done["status"] == "COMPLETED"
    return done


async def test_an_approval_teaches_and_the_next_filing_learns(
    api, as_role, db, filing, groq_replies
):
    assert (await api.get("/api/lessons")).json() == []  # not before the approval
    done = await approved(api, filing, groq_replies)
    assert steps(done, "memory") == ["Remembered 3 corrections for later filings."]
    lessons = {lesson["label"]: lesson for lesson in (await api.get("/api/lessons")).json()}
    price = lessons["Price on the record date"]
    assert price["problem"] == "The AI found nothing."
    assert price["reason"] == "Closing price of # on page #"
    assert (
        price["wording"].endswith("per Equity Share. Accordingly, all")
        and "was ₹ # per" in price["wording"]
    )
    assert lessons["Share of capital and reserves"]["problem"].startswith("The AI couldn't prove")
    assert lessons["Letter of offer sent"]["problem"].endswith("the filing doesn't state one.")
    assert lessons["Letter of offer sent"]["wording"] is None
    # Without the times: now and then one of them has these digits.
    said = json.dumps([lesson | {"created_at": None} for lesson in lessons.values()])
    assert "512" not in said and "9.72" not in said

    # The next filing: the same letter again, as if it were another one.
    db.execute("UPDATE filings SET sha256 = repeat('0', 64)")
    brain = Groq()
    groq_replies += [brain] * 10
    again = await read(api)
    first = next(q for q in brain.asked["Terms"] if "- record_price:" in q)
    assert "Lesson from another filing" in first and "Closing price of # on page #" in first
    assert (
        "Lesson"
        not in next(q for q in brain.asked["Terms"] if "- open_date:" in q).split("- open_date:")[1]
    )
    assert "Closing price of # on page #" in brain.asked["Orders"][0]
    assert any(
        "Used lessons about Price on the record date" in s for s in steps(again, "entitlement")
    )

    # An approver can remove a lesson.
    url = f"/api/lessons/{price['id']}"
    assert (await (await as_role("ANALYST")).delete(url)).status_code == 403
    assert len((await api.delete(url)).json()) == 2
    assert (await api.delete(url)).status_code == 404


async def test_an_undone_correction_teaches_nothing(api, filing, groq_replies):
    now = (await correct(api, filing, "offer_price", "700")).json()
    now = (await correct(api, now, "offer_price", "640")).json()
    now = (await correct(api, now, "size_percent", "9.72", "Banyan Looms Limited says so")).json()
    assert (await approve(api, now)).status_code == 200
    groq_replies += [good_answer]
    await work()
    [lesson] = (await api.get("/api/lessons")).json()
    assert (lesson["label"], lesson["reason"]) == ("Share of capital and reserves", "… says so")


async def test_agreeing_with_a_doubted_value_is_a_lesson_too(api, db, groq):
    groq.doubts = {"record_date": "This is the date of dispatch."}
    now = (await correct(api, await read(api), "record_date", "2027-03-09")).json()
    now = (await correct(api, now, "size_percent", "9.72")).json()
    assert (await approve(api, now)).status_code == 200
    await work()
    lessons = {lesson["label"]: lesson for lesson in (await api.get("/api/lessons")).json()}
    assert lessons["Record date"]["problem"] == (
        "The AI's value was right, but it was questioned. "
        "The critic doubts this: This is the date of dispatch."
    )


async def test_a_rejected_filing_teaches_nothing(api, db, filing):
    now = (await correct(api, filing, "record_price", "512.35")).json()
    await api.post(
        f"/api/filings/{now['id']}/reject", json={"version": now["version"], "reason": "x"}
    )
    await work()
    assert (await api.get("/api/lessons")).json() == []


async def test_only_a_few_lessons_reach_a_question(api, db, connection, filing, groq_replies):
    await approved(api, filing, groq_replies)
    for number in range(4):
        db.execute(
            """INSERT INTO filings (filename, sha256, event_type, page_count)
               VALUES ('x.pdf', repeat(%s, 64), 'BUYBACK', 1)""",
            [str(number)],
        )
    [other] = await search.embed(["The board met in the morning"])
    db.execute(
        """INSERT INTO lessons (filing_id, event_type, term, problem, reason, meaning)
           SELECT id, 'BUYBACK', 'record_price', 'p', 'Other lesson', %s
           FROM filings WHERE filename = 'x.pdf'""",
        [other],
    )
    field = BUYBACK.fields["record_price"]
    lessons = await memory.recall(
        connection, BUYBACK, {"record_price": memory.situation(field, "Found nothing.")}
    )
    assert len(lessons["record_price"]) == memory.PER_TERM
    # Another type of filing words things differently, so it gets none of these.
    assert await memory.recall(connection, EVENTS["OPEN_OFFER"], {"record_price": "x"}) == {}
    assert "Closing price of #" in lessons["record_price"][0]  # the most similar one first
